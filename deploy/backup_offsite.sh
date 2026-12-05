#!/usr/bin/env bash
# =============================================================================
# 备份异地化（第 474 批，第 476 批修了路径探测）
# -----------------------------------------------------------------------------
# 现状（`docs/安全加固清单.md` A3）：每晚 `backend_backup` 把 db/media/摘要写进
# `backups/<时间戳>-<标签>/`，**但和站点在同一台机器上** —— 机器挂了、磁盘坏了、
# 或者误删 `backups/`，备份和站点一起没。
#
# 本脚本把"最近一份备份"推到**站外**去，两种目标：
#
#   1. `rclone`（推荐，腾讯云 COS / 阿里云 OSS / S3 都行）——配一次 `rclone config`；
#   2. `rsync` 到另一台机器 / NAS。
#
# 用法：
#   sudo bash deploy/backup_offsite.sh --check  --remote cos:bucket   # 只看会传什么
#   sudo bash deploy/backup_offsite.sh --apply  --remote cos:bucket   # 真正上传
#   sudo bash deploy/backup_offsite.sh --apply  --rsync user@host:/data/bk
#
# ⚠️ 第 483 批：**必须显式 --apply 才会上传**。
# 起因：第 476 批重写参数解析时漏了"真跑"开关，脚本永远停在预演
# （用户以为在备份，其实每天只打印一行"预演"）。默认 dry-run 是安全设计，
# 但不能只有 dry-run —— 现在的约定是：不带 --apply = 只看，带 = 真传。
#   sudo bash deploy/backup_offsite.sh --root /home/ubuntu/app/backups ...  # 指定备份根
#
# 装 cron（04:10，本地备份 03:40 之后）：
#   10 4 * * * root /home/ubuntu/app/deploy/backup_offsite.sh --remote cos:crop-backup >> /var/log/backup-offsite.log 2>&1
#
# ## 为什么只传"最近一份"
#
# 本地 `backups/` 已经做了轮转（保留 N 份）。异地只需要"最近一份完整备份"——
# 传全部会把对象存储的流量费和空间都翻几倍，而历史版本的价值远低于"有一份可用的"。
# 真要保留历史，请在**对象存储侧**配生命周期规则（例如 30 天后转低频）。
#
# ## 第 476 批：备份根目录到底在哪
#
# **宿主机上备份在项目目录的 `backups/`，不是 `/backups`。** 容器里才挂成 `/backups`
# （docker-compose 的 `./backups:/backups`）。第一版默认 `/backups`，于是宿主机上跑
# 直接报"没找到任何备份目录" —— 而人家明明有。现在按优先级探测：
#   1. `--root` / 环境变量 `BACKUP_ROOT`
#   2. `$PWD/backups`（在项目根执行时）
#   3. `/home/ubuntu/app/backups`
#   4. `/backups`
# =============================================================================
set -euo pipefail

MODE="check"
REMOTE=""
RSYNC_TARGET=""
KEEP_REMOTE_DAYS="${KEEP_REMOTE_DAYS:-0}"
BACKUP_ROOT="${BACKUP_ROOT:-}"

say()  { printf '%s\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
bad()  { printf '  \033[31m✗\033[0m %s\n' "$*"; }

# ---------------------------------------------------------------------------
# 参数解析（支持 `--opt value` 与 `--opt=value` 两种写法）
# ---------------------------------------------------------------------------
NEED_VALUE=""
for arg in "$@"; do
  if [ -n "$NEED_VALUE" ]; then
    case "$NEED_VALUE" in
      root)   BACKUP_ROOT="$arg" ;;
      remote) REMOTE="$arg" ;;
      rsync)  RSYNC_TARGET="$arg" ;;
    esac
    NEED_VALUE=""
    continue
  fi
  case "$arg" in
    --check) MODE="check" ;;
    --apply) MODE="run" ;;
    --root=*) BACKUP_ROOT="${arg#*=}" ;;
    --remote=*) REMOTE="${arg#*=}" ;;
    --rsync=*) RSYNC_TARGET="${arg#*=}" ;;
    --root) NEED_VALUE="root" ;;
    --remote) NEED_VALUE="remote" ;;
    --rsync) NEED_VALUE="rsync" ;;
    --help|-h) sed -n '2,45p' "$0"; exit 0 ;;
    *) echo "未知参数：$arg（可用：--check / --apply / --remote <dest> / --rsync <dest> / --root <dir>）" >&2; exit 2 ;;
  esac
done
if [ -n "$NEED_VALUE" ]; then
  bad "--${NEED_VALUE} 后面没跟值"
  exit 2
fi

# ---------------------------------------------------------------------------
# rclone 配置定位（第 484 批）
#
# rclone 按 **$HOME** 找配置。用 `sudo` 跑脚本时 `HOME=/root`，于是它去读
# `/root/.config/rclone/rclone.conf` —— 而我们当初是以 ubuntu 身份 `rclone config` 的，
# 配置在 `/home/ubuntu/.config/rclone/`。结果是：
#   CRITICAL: Failed to create file system for "cos:…": didn't find section in config file
#
# 这个脚本**不需要 root**（只读备份 + 调 rclone），所以首选"别用 sudo"。
# 但既然 crontab 里很容易写成 sudo，这里加一条兜底：以 root 运行且有 SUDO_USER 时，
# 自动指向那个用户的配置。
# ---------------------------------------------------------------------------
if [ -z "${RCLONE_CONFIG:-}" ] && [ "$(id -u)" = "0" ] && [ -n "${SUDO_USER:-}" ]; then
  CAND="/home/${SUDO_USER}/.config/rclone/rclone.conf"
  if [ -f "$CAND" ]; then
    export RCLONE_CONFIG="$CAND"
    warn "以 root 运行，改用 ${SUDO_USER} 的 rclone 配置：$CAND"
    warn "（本脚本不需要 root，建议直接以普通用户运行，或把 crontab 装在用户级）"
  fi
fi

# ---------------------------------------------------------------------------
# 找备份根目录
# ---------------------------------------------------------------------------
detect_backup_root() {
  local cand
  for cand in "$PWD/backups" /home/ubuntu/app/backups /backups; do
    if [ -d "$cand" ] && [ -n "$(find "$cand" -mindepth 1 -maxdepth 1 -type d -print -quit 2>/dev/null)" ]; then
      printf '%s' "$cand"
      return 0
    fi
  done
  return 1
}

if [ -z "$BACKUP_ROOT" ]; then
  if BACKUP_ROOT="$(detect_backup_root)"; then
    :
  else
    BACKUP_ROOT="$PWD/backups"
  fi
fi

say "备份根目录：$BACKUP_ROOT"

LATEST=""
if [ -d "$BACKUP_ROOT" ]; then
  LATEST=$(find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' 2>/dev/null \
           | sort -nr | head -1 | cut -d' ' -f2-)
fi

if [ -z "$LATEST" ]; then
  bad "在 $BACKUP_ROOT 下没找到任何备份目录。"
  bad "若备份其实在别处，用 --root 指定，例如：--root /home/ubuntu/app/backups"
  bad "确认备份任务在不在跑：sudo crontab -l | grep backend_backup"
  bad "手动跑一次：cd /home/ubuntu/app/backend && python manage.py backend_backup --label offsite-test"
  exit 1
fi

SIZE=$(du -sh "$LATEST" 2>/dev/null | cut -f1)
ok "最近一份：$(basename "$LATEST")（$SIZE）"
say "  内容：$(ls -1 "$LATEST" 2>/dev/null | tr '\n' ' ')"

# 完整性自检：备份目录里必须有数据库文件，否则传上去也是废的
if ! ls "$LATEST" | grep -qE '\.(sqlite3|sql|zip|tar\.gz)$'; then
  warn "备份里没看到 db.sqlite3 / 压缩包 —— 确认 backend_backup 的布局是否变了"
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
  CHANNEL="rclone"
elif [ -n "$RSYNC_TARGET" ]; then
  command -v rsync >/dev/null 2>&1 || { bad "没装 rsync"; exit 1; }
  CHANNEL="rsync"
else
  bad "没指定目标。二选一："
  bad "  --remote cos:crop-backup        （rclone，推荐）"
  bad "  --rsync user@host:/data/backup  （rsync）"
  exit 1
fi

DEST_NAME=$(basename "$LATEST")
if [ "$CHANNEL" = "rclone" ]; then
  say "  通道：rclone → $REMOTE/$DEST_NAME"
else
  say "  通道：rsync → $RSYNC_TARGET/$DEST_NAME"
fi

# ---------------------------------------------------------------------------
# 预演 / 上传
# ---------------------------------------------------------------------------
if [ "$MODE" = "check" ]; then
  say ""
  say "预演：会上传 $LATEST（$SIZE）"
  if [ "$CHANNEL" = "rclone" ]; then
    say "  自查远端可达：rclone lsd ${REMOTE%%:*}:"
  else
    say "  自查远端可达：ssh ${RSYNC_TARGET%%:*} 'ls -ld ${RSYNC_TARGET##*:}'"
  fi
  say "确认无误后加 --apply 真正上传（不带 --apply 永远是预演）。"
  exit 0
fi

if [ "$CHANNEL" = "rclone" ]; then
  TARGET="${REMOTE}/${DEST_NAME}"
  say "上传中：$LATEST → $TARGET"
  rclone copy "$LATEST" "$TARGET" --transfers 4 --checkers 8
  ok "rclone copy 完成"
  say "远端核对："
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
  rsync -az --partial "$LATEST/" "$HOST:$DIR/$DEST_NAME/"
  ok "rsync 完成"
  ssh "$HOST" "du -sh '$DIR/$DEST_NAME'"
fi

say ""
say "[$(date '+%F %T')] ✅ 已异地保存：$DEST_NAME（$SIZE）"
say "  每季度做一次恢复演练 —— 没演练过的备份不算备份。"
