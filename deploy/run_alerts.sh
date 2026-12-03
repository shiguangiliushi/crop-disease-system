#!/usr/bin/env bash
# ============================================================================
# 告警检查（第 530 批）—— 宿主机侧的一层"搬运"，让容器能读到 nginx 日志
# ============================================================================
#
# ## 为什么需要这个脚本，而不是直接把命令写进 crontab
#
# `check_alerts` 跑在 backend 容器里，但 nginx 的访问日志在**宿主机**的
# `logs/nginx/access.log`，backend 容器没挂载那个目录（也不该为此改 compose ——
# 那是 skip-worktree 的机器特定文件，改错一次就是 502/443 事故）。
#
# 所以这个脚本做两件事：
#   1. 把 nginx 日志**拷一份**到 backend 已挂载的 `backend/logs/` 下；
#   2. 在容器里跑 `check_alerts` 指向那份拷贝。
#
# 代价是告警最多滞后"一个 cron 间隔"（10 分钟）—— 对"5xx 比例突然变高"这类
# 信号完全够用；换来的是**零停机、不改配置、不动 nginx**。
#
# ## 用法
#
#   ./deploy/run_alerts.sh                 # 正式检查（超阈值会发邮件，退出码 1）
#   ./deploy/run_alerts.sh --dry-run       # 只看会不会触发，不发邮件
#   ./deploy/run_alerts.sh --error-rate 0.02   # 临时调阈值（参数透传给 check_alerts）
#
# ## cron（每 10 分钟）
#
#   */10 * * * * /home/ubuntu/app/deploy/run_alerts.sh >> /home/ubuntu/app/logs/alerts.log 2>&1
#
# ## 退出码
#
#   0 = 指标正常；1 = 触发告警；2 = 环境/依赖有问题（找不到 compose、容器没起等）
# ============================================================================

set -uo pipefail

# 脚本在 deploy/ 下，应用根目录是它的上一级
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR" || exit 2

SOURCE_LOG="$APP_DIR/logs/nginx/access.log"
COPY_DIR="$APP_DIR/backend/logs"
COPY_LOG="$COPY_DIR/nginx-access.log"
CONTAINER_LOG="/app/logs/nginx-access.log"

stamp() { date '+%Y-%m-%d %H:%M:%S'; }

if [ ! -f "$SOURCE_LOG" ]; then
    echo "[$(stamp)] 跳过：找不到 nginx 日志 $SOURCE_LOG" >&2
    # 日志还没有（刚部署/还没流量）不算故障，但要让 cron 日志里留痕
    exit 0
fi

mkdir -p "$COPY_DIR" || { echo "[$(stamp)] 无法创建 $COPY_DIR" >&2; exit 2; }

# 只拷尾部 8MB：告警只关心"最近发生了什么"，整份拷贝在日志变大后是浪费
if ! tail -c 8388608 "$SOURCE_LOG" > "$COPY_LOG"; then
    echo "[$(stamp)] 复制日志失败：$SOURCE_LOG → $COPY_LOG" >&2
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
    echo "[$(stamp)] 跳过：backend 容器没有运行" >&2
    echo "  docker compose ps 输出：$ps_output" >&2
    exit 2
fi

echo "[$(stamp)] 开始检查（日志 $(wc -l < "$COPY_LOG" 2>/dev/null || echo '?') 行，docker=$DOCKER_CMD）"
$DOCKER_CMD compose exec -T backend python manage.py check_alerts \
    --access-log "$CONTAINER_LOG" "$@"
code=$?

echo "[$(stamp)] 退出码 $code"
exit $code
