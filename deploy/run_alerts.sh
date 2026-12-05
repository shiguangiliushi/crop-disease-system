#!/usr/bin/env bash
# ============================================================================
# 告警检查（宿主机侧）—— 把 nginx 日志搬进 backend 容器能读到的地方，再跑 check_alerts
# ============================================================================
#
# 为什么需要它：check_alerts 跑在 backend 容器里，但 nginx 访问日志在宿主机
# `logs/nginx/access.log`，容器没挂载那个目录（也不该为此改 compose）。
# 于是：先拷日志尾部到 backend/logs/（已挂载），再进容器执行。
#
# 用法：
#   ./deploy/run_alerts.sh              # 正式检查（超阈值发邮件，退出码 1）
#   ./deploy/run_alerts.sh --dry-run    # 只看会不会触发
#
# cron：
#   */10 * * * * /bin/bash /home/ubuntu/app/deploy/run_alerts.sh
#
# 退出码：0 正常 / 1 触发告警 / 2 环境问题（找不到日志、容器未起）
# 日志由脚本自己写（logs/alerts.log，超 5MB 轮转），**不要**在 cron 里加重定向。
# ============================================================================

set -uo pipefail

# 脚本在 deploy/ 下，应用根目录是它的上一级
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR" || exit 2

SOURCE_LOG="$APP_DIR/logs/nginx/access.log"
COPY_DIR="$APP_DIR/backend/logs"
COPY_LOG="$COPY_DIR/nginx-access.log"
CONTAINER_LOG="/app/logs/nginx-access.log"
# 第 559 批：异地备份日志也在宿主机（/home/ubuntu/backup-offsite.log），
# 同样搬进容器可读目录，再交给 check_alerts 判断"最后一次成功"距今多久。
OFFSITE_SRC="${OFFSITE_LOG:-/home/ubuntu/backup-offsite.log}"
OFFSITE_COPY="$COPY_DIR/backup-offsite.log"
CONTAINER_OFFSITE="/app/logs/backup-offsite.log"

stamp() { date '+%Y-%m-%d %H:%M:%S'; }

# ── 日志（自带，不靠 cron 的重定向）────────────────────────────────────────
# 第 531 批：以前靠 crontab 里的 `>> alerts.log`，于是脚本自己没法轮转
# （重定向的 fd 指向旧 inode，mv 之后写入会落到"已删除"的文件里）。
# 现在由脚本自己写日志并在超过 5MB 时轮转，cron 里不需要再写 `>>`。
ALERT_LOG="${ALERT_LOG:-$APP_DIR/logs/alerts.log}"
mkdir -p "$(dirname "$ALERT_LOG")" 2>/dev/null || true
if [ -f "$ALERT_LOG" ]; then
    size=$(stat -c%s "$ALERT_LOG" 2>/dev/null || echo 0)
    if [ "$size" -gt 5242880 ]; then
        mv -f "$ALERT_LOG" "$ALERT_LOG.1"
    fi
fi
log() { printf '%s\n' "$*" | tee -a "$ALERT_LOG"; }

if [ ! -f "$SOURCE_LOG" ]; then
    log "[$(stamp)] 跳过：找不到 nginx 日志 $SOURCE_LOG"
    # 日志还没有（刚部署/还没流量）不算故障，但要让 cron 日志里留痕
    exit 0
fi

mkdir -p "$COPY_DIR" || { log "[$(stamp)] 无法创建 $COPY_DIR"; exit 2; }

# 只拷尾部 8MB：告警只关心"最近发生了什么"，整份拷贝在日志变大后是浪费
if ! tail -c 8388608 "$SOURCE_LOG" > "$COPY_LOG"; then
    log "[$(stamp)] 复制日志失败：$SOURCE_LOG → $COPY_LOG"
    exit 2
fi

# ── docker 权限：自动判断要不要 sudo ────────────────────────────────────────
# 第 530 批修正：第一版写死 `docker compose`，而本机 ubuntu 用户不在 docker 组，
# `docker` 直接报 permission denied —— 又被 2>/dev/null 吞掉，看起来像"容器没运行"。
# 现在：能直连就直连，否则走 sudo；都失败就把**真实报错**打出来（别静默）。
DOCKER_CMD="${DOCKER_CMD:-}"
if [ -z "$DOCKER_CMD" ]; then
    if docker info >/dev/null 2>&1; then
        DOCKER_CMD="docker"
    elif sudo -n docker info >/dev/null 2>&1; then
        DOCKER_CMD="sudo -n docker"
    else
        echo "[$(stamp)] 无法访问 Docker（当前用户不在 docker 组，且 sudo 需要密码）" >&2
        echo "  修法一：sudo usermod -aG docker \$USER && newgrp docker" >&2
        echo "  修法二：给 cron 配 NOPASSWD，或用 DOCKER_CMD='sudo docker' 覆盖" >&2
        exit 2
    fi
fi

# `-T` 是 cron 里必须的（没有 TTY）
ps_output="$($DOCKER_CMD compose ps --status running --services 2>&1)"
if ! printf '%s\n' "$ps_output" | grep -qx 'backend'; then
    log "[$(stamp)] 跳过：backend 容器没有运行"
    log "  docker compose ps 输出：$ps_output"
    exit 2
fi

log "[$(stamp)] 开始检查（日志 $(wc -l < "$COPY_LOG" 2>/dev/null || echo '?') 行，docker=$DOCKER_CMD）"

# ── 证书到期（第 531 批）──────────────────────────────────────────────────
# backend 容器里没有证书文件，所以在宿主机用 openssl 读 notAfter 再传进去。
CERT_ARGS=""
CERT_FILE="${TLS_CERT_PATH:-}"
if [ -z "$CERT_FILE" ]; then
    # 常见位置：deploy/certs/<域名>_nginx/fullchain.pem（宝塔导出的命名）
    CERT_FILE="$(find "$APP_DIR/deploy/certs" -maxdepth 2 -name 'fullchain.pem' -o -maxdepth 2 -name '*.pem' 2>/dev/null | head -1)"
fi
if [ -n "$CERT_FILE" ] && [ -f "$CERT_FILE" ] && command -v openssl >/dev/null 2>&1; then
    raw_end="$(openssl x509 -enddate -noout -in "$CERT_FILE" 2>/dev/null | cut -d= -f2)"
    if [ -n "$raw_end" ]; then
        iso_end="$(date -d "$raw_end" '+%Y-%m-%dT%H:%M:%S%z' 2>/dev/null || true)"
        if [ -n "$iso_end" ]; then
            CERT_ARGS="--cert-not-after $iso_end"
            log "[$(stamp)] 证书：$(basename "$CERT_FILE") 到期 $(date -d "$raw_end" '+%Y-%m-%d')"
        fi
    fi
else
    log "[$(stamp)] 证书：未找到证书文件或 openssl，跳过到期检查"
fi

if [ -f "$OFFSITE_SRC" ]; then
    tail -c 262144 "$OFFSITE_SRC" > "$OFFSITE_COPY" 2>/dev/null || true
fi
STAMP_LOCAL="$COPY_DIR/backup-newest.epoch"
CONTAINER_STAMP="/app/logs/backup-newest.epoch"
if [ -d "$APP_DIR/backups" ]; then
    newest=$(ls -1dt "$APP_DIR"/backups/*/ 2>/dev/null | head -n 1)
    if [ -n "$newest" ]; then
        stat -c %Y "$newest" > "$STAMP_LOCAL" 2>/dev/null || true
    fi
fi
BACKUP_ARGS="--backup-stamp $CONTAINER_STAMP --offsite-log $CONTAINER_OFFSITE"

$DOCKER_CMD compose exec -T backend python manage.py check_alerts \
    --access-log "$CONTAINER_LOG" $BACKUP_ARGS $CERT_ARGS "$@"
code=$?

log "[$(stamp)] 退出码 $code"
exit $code
