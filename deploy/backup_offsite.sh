#!/usr/bin/env bash
# =============================================================================
# 备份异地化（第 474 批）
# -----------------------------------------------------------------------------
# 现状（`docs/安全加固清单.md` A3）：每晚 `backend_backup` 把 db/media/导出摘要
# 写进 `/backups/<时间戳>-<标签>/`，**但和站点在同一台机器上** —— 机器挂了、
# 磁盘坏了、或者误执行 `rm -rf /backups`，备份和站点一起没。
#
# 本脚本把"最近一份备份"推到**站外**去，支持两种目标：
#
#   1. `rclone`（推荐，腾讯云 COS / 阿里云 OSS / S3 都行）——
#      配一次 `rclone config`，之后 `rclone copy` 即可；
#   2. `rsync` 到另一台机器（有第二台服务器或 NAS 时）。
#
# 用法：
#   sudo bash deploy/backup_offsite.sh --check         # 只看会传什么，不传
#   sudo bash deploy/backup_offsite.sh                 # 传最近一份
#   sudo bash deploy/backup_offsite.sh --remote cos:crop-backup      # 指定 rclone 目标
#   sudo bash deploy/backup_offsite.sh --rsync user@host:/data/backup # 走 rsync
#
# 装 cron（每天 04:10，本地备份 03:40 之后）：
#   10 4 * * * root /home/ubuntu/app/deploy/backup_offsite.sh --remote cos:crop-backup >> /var/log/backup-offsite.log 2>&1
#
# ## 为什么脚本只传"最近一份"
#
# 本地 `/backups` 已经做了轮转（保留 N 份）。异地只需要"最近一份完整备份"——
# 传全部会把对象存储的流量费和空间都翻几倍，而历史版本的价值远低于"有一份可用的"。
# 真要保留历史，请在**对象存储侧**配生命周期规则（例如 30 天后转低频）。
# =============================================================================
set -euo pipefail

BACKUP_ROOT="${BACKUP_ROOT:-/backups}"
MODE="check"
REMOTE=""
RSYNC_TARGET=""
KEEP_REMOTE_DAYS="${KEEP_REMOTE_DAYS:-0}"

for arg in "$@"; do
  case "$arg" in
    --check) MODE="check" ;;
    --remote=*) REMOTE="${arg#*=}" ;;
    --remote) shift_next_remote=1 ;;
    --rsync=*) RSYNC_TARGET="${arg#*=}" ;;
    --help|-h) sed -n '2,40p' "$0"; exit 0 ;;
    --*) echo "未知参数：$arg" >&2; exit 2 ;;
    *)
      if [ "${shift_next_remote:-0}" = "1" ]; then REMOTE="$arg"; shift_next_remote=0
      else echo "未知参数：$arg" >&2; exit 2; fi
      ;;
  esac
done
# 兼容 `--remote cos:bucket` 这种空格写法
if [ -z "$REMOTE" ] && [ $# -ge 2 ]; then
  case "$1" in --remote) REMOTE="$2" ;; esac
fi

say()  { printf '%s\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
bad()  { printf '  \033[31m✗\033[0m %s\n' "$*"; }

# ---------------------------------------------------------------------------
# 0. 找最近一份备份
# ---------------------------------------------------------------------------
LATEST=""
if [ -d "$BACKUP_ROOT" ]; then
  LATEST=$(find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' 2>/dev/null \
           | sort -nr | head -1 | cut -d' ' -f2-)
fi

say "备份根目录：$BACKUP_ROOT"
if [ -z "$LATEST" ]; then
  bad "没找到任何备份目录 —— 先跑一次：python manage.py backend_backup --label offsite-test"
  exit 1
fi
SIZE=$(du -sh "$LATEST" 2>/dev/null | cut -f1)
ok "最近一份：$(basename "$LATEST")（$SIZE）"
LIST=$(ls -1 "$LATEST" 2>/dev/null | tr '\n' ' ')
say "  内容：$LIST"

# 完整性自检：备份目录里必须有 db 与摘要，否则传上去也是废的
if [ ! -e "$LATEST/db.sqlite3" ] && [ ! -e "$LATEST/database.sqlite3" ]; then
  warn "备份里没看到 db.sqlite3 —— 确认 backend_backup 的布局是否变了"
fi

# ---------------------------------------------------------------------------
# 选择通道
# ---------------------------------------------------------------------------
if [ -n "$REMOTE" ]; then
  if ! command -v rclone >/dev/null 2>&1; then
    bad "没装 rclone。安装：curl https://rclone.org/install.sh | sudo bash"
    bad "然后配一次：rclone config（选 S3/COS，填 Endpoint/AccessKey/SecretKey）"
    exit 1
  fi
  CHANNEL="rclone:$REMOTE"
elif [ -n "$RSYNC_TARGET" ]; then
  command -v rsync >/dev/null 2>&1 || { bad "没装 rsync"; exit 1; }
  CHANNEL="rsync:$RSYNC_TARGET"
else
  bad "没指定目标。二选一："
  bad "  --remote cos:crop-backup        （rclone，推荐）"
  bad "  --rsync user@host:/data/backup  （rsync）"
  exit 1
fi
say "  通道：$CHANNEL"

# ---------------------------------------------------------------------------
# 传输
# ---------------------------------------------------------------------------
DEST_NAME=$(basename "$LATEST")

if [ "$MODE" = "check" ]; then
  say ""
  say "预演：会上传 $LATEST → $CHANNEL/$DEST_NAME（$SIZE）"
  say "确认目标可达后，去掉 --check 再跑一次。"
  if [[ "$CHANNEL" == rclone:* ]]; then
    say "  自查：rclone lsd ${REMOTE%%:*}:" 
  else
    say "  自查：ssh ${RSYNC_TARGET%%:*} 'ls -ld ${RSYNC_TARGET##*:}'"
  fi
  exit 0
fi

if [[ "$CHANNEL" == rclone:* ]]; then
  TARGET="${REMOTE}/${DEST_NAME}"
  say "上传中：$LATEST → $TARGET"
  rclone copy "$LATEST" "$TARGET" --transfers 4 --checkers 8 --stats-one-line --stats 10s
  ok "rclone copy 完成"
  say "核对远端："
  rclone size "$TARGET"
  if [ "$KEEP_REMOTE_DAYS" -gt 0 ]; then
    say "清理远端 ${KEEP_REMOTE_DAYS} 天前的旧备份…"
    rclone delete "$REMOTE" --min-age "${KEEP_REMOTE_DAYS}d" || warn "清理失败（不影响本次备份）"
  fi
else
  HOST="${RSYNC_TARGET%%:*}"
  DIR="${RSYNC_TARGET#*:}"
  say "上传中：$LATEST → $HOST:$DIR/$DEST_NAME"
  ssh "$HOST" "mkdir -p '$DIR/$DEST_NAME'"
  rsync -az --partial --info=progress2 "$LATEST/" "$HOST:$DIR/$DEST_NAME/"
  ok "rsync 完成"
  ssh "$HOST" "du -sh '$DIR/$DEST_NAME'"
fi

say ""
say "✅ 已异地保存：$DEST_NAME（$SIZE）"
say "  恢复演练（**建议每季度做一次**，没演练过的备份不算备份）："
say "    mkdir -p /tmp/restore && tar? 或直接 cp 回 /backups/ 后恢复"
