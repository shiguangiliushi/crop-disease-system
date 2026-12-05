#!/usr/bin/env bash
# =============================================================================
# SSH 加固：密钥登录 + 关闭密码认证 + fail2ban（第 474 批）
# -----------------------------------------------------------------------------
# 目标（`docs/安全加固清单.md` 的 A1）：
#
#   1. 装 fail2ban，sshd 连续失败 5 次封 1 小时；
#   2. 关闭 `PasswordAuthentication` / `PermitRootLogin`；
#   3. **全程保留 22 端口**（用了手机热点/换网络，不按 IP 限源）。
#
# ⚠️ **这个脚本最危险的一步是第 2 步。** 顺序错了会把自己锁在门外：
#
#   错误顺序：先关密码认证 → 发现没装公钥 → 进不去。
#   正确顺序：确认 `authorized_keys` 里**已有一把能用的公钥**（并且你刚用它登录成功）
#             → 再关密码。
#
# 所以本脚本分两段：
#
#   --keys-only   只装 fail2ban + 打印现状（安全，随时可跑）
#   --apply       关闭密码认证（**先确认你能用密钥登录**，脚本会拦一次）
#
# 用法：
#   sudo bash deploy/harden-ssh.sh --check       # 只预演
#   sudo bash deploy/harden-ssh.sh --keys-only   # 装 fail2ban、打印现状
#   sudo bash deploy/harden-ssh.sh --apply       # 关密码认证（最后一步）
#
# 事后确认（**另开一个终端**，不要关掉当前这个）：
#   ssh -o PreferredAuthentications=publickey ubuntu@${SERVER_IP}
# 能进去，再关掉旧会话。
# =============================================================================
set -euo pipefail

MODE="--check"
ASSUME_YES=0
for arg in "$@"; do
  case "$arg" in
    --check|--keys-only|--apply) MODE="$arg" ;;
    --ip=*) IP_OVERRIDE="${arg#*=}" ;;
    --yes|-y) ASSUME_YES=1 ;;
    --ip) shift_next_ip=1 ;;
    -h|--help) sed -n '2,40p' "$0"; exit 0 ;;
    *)
      if [ "${shift_next_ip:-0}" = "1" ]; then IP_OVERRIDE="$arg"; shift_next_ip=0
      else echo "未知参数：$arg（可用：--check / --keys-only / --apply / --yes / --ip <公网IP>）" >&2; exit 2
      fi
      ;;
  esac
done

SSHD_CONFIG="/etc/ssh/sshd_config"
SSHD_DIR="/etc/ssh/sshd_config.d"
#: 第 479 批：**必须排第一**。
#: sshd 对同一个关键字是"**先读到的生效**"（不是后者覆盖前者），
#: 而云镜像里常有 `50-cloud-init.conf` 写着 PasswordAuthentication yes ——
#: 叫 99-* 的文件排在它后面，写了也白写（实测 `sshd -T` 仍是 yes）。
HARDEN_CONF="${SSHD_DIR}/00-hardening.conf"
OLD_CONF="${SSHD_DIR}/99-hardening.conf"
FAIL2BAN_JAIL="/etc/fail2ban/jail.d/sshd.local"
TARGET_USER="${SUDO_USER:-${USER}}"

say()  { printf '%s\n' "$*"; }
head2() { printf '\n\033[1m%s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
bad()  { printf '  \033[31m✗\033[0m %s\n' "$*"; }

# ---------------------------------------------------------------------------
# 0. 现状
# ---------------------------------------------------------------------------
head2 "〇、现状"
#: 第 475 批：把占位符 `<IP>` 换成**探测到的真实地址** —— 之前用户直接复制
#: `ssh ubuntu@<你的IP>` 到 bash 里，`<` `>` 被当成重定向，报 `syntax error`。
#: 探测顺序：公网（curl）→ 本机内网（hostname -I）→ 提示手填。
#: 第 476 批修正：**内网地址不能冒充公网**。
#: 腾讯云 CVM 走 NAT 出网，`hostname -I` 拿到的是 10.x 内网地址，
#: 拿它去 ssh 永远连不上。所以：
#:   · 依次试几个公网探测端点（有的会被出口策略挡）；
#:   · 全都失败就**明确说"没探到"**，并提示去控制台看，而不是拿内网地址凑数；
#:   · 允许 `--ip 1.2.3.4` 手动指定。
PUBLIC_IP_ENDPOINTS="https://api.ipify.org https://ifconfig.me/ip https://ipinfo.io/ip https://api.ip.sb/ip"
detect_public_ip() {
  local ep ip
  for ep in $PUBLIC_IP_ENDPOINTS; do
    ip=$(curl -fsS --max-time 3 "$ep" 2>/dev/null | tr -d '[:space:]' || true)
    #: 只认 IPv4 形状，防止某些端点回一段 HTML 也当 IP
    case "$ip" in
      [0-9]*.[0-9]*.[0-9]*.[0-9]*) printf '%s' "$ip"; return 0 ;;
    esac
  done
  return 1
}
if [ -n "${IP_OVERRIDE:-}" ]; then
  SERVER_IP="$IP_OVERRIDE"; IP_SOURCE="你指定（--ip）"
elif SERVER_IP="$(detect_public_ip)"; then
  IP_SOURCE="自动探测"
else
  SERVER_IP=""; IP_SOURCE="探测失败"
fi

say "  目标用户：${TARGET_USER}"
  if [ -n "$SERVER_IP" ]; then
    say "  公网地址：${SERVER_IP}（${IP_SOURCE}；从你自己电脑上用它）"
  else
    say "  公网地址：**没探到**（出口可能挡了 HTTP 探测）"
    say "    去腾讯云控制台 → 云服务器 → 实例 →「公网 IP」抄下来，或用 --ip <公网IP> 再跑"
    INNER=$(hostname -I 2>/dev/null | awk '{print $1}')
    [ -n "$INNER" ] && say "    注意 ${INNER} 是**内网**地址，从外网连不上"
  fi
say "  模式：${MODE}"

AUTH_KEYS="/home/${TARGET_USER}/.ssh/authorized_keys"
KEY_COUNT=0
if sudo test -f "$AUTH_KEYS"; then
  KEY_COUNT=$(sudo grep -cE '^(ssh-|ecdsa-|sk-)' "$AUTH_KEYS" 2>/dev/null || echo 0)
fi
if [ "$KEY_COUNT" -gt 0 ]; then
  ok "authorized_keys 里有 ${KEY_COUNT} 把公钥"
else
  bad "authorized_keys 里没有公钥 —— **现在关密码认证会把自己锁在外面**"
  warn "先在本机执行：ssh-keygen -t ed25519，再用 ssh-copy-id 把公钥传上来"
fi

PASSWORD_AUTH=$(sudo sshd -T 2>/dev/null | awk '/^passwordauthentication/{print $2}')
PERMIT_ROOT=$(sudo sshd -T 2>/dev/null | awk '/^permitrootlogin/{print $2}')
say "  当前 PasswordAuthentication = ${PASSWORD_AUTH:-未知}"
say "  当前 PermitRootLogin        = ${PERMIT_ROOT:-未知}"

#: 第 476 批：别用 `systemctl list-unit-files | grep` 判安装 ——
#: 腾讯云镜像上 fail2ban 是 SysV 脚本包出来的 unit，`list-unit-files` 里有时列不出
#: （或列出的名字带后缀），于是明明在跑却报"未安装"。改成两步：
#: "客户端命令在不在" + "服务活没活"，这两条才是真正在乎的事。
if command -v fail2ban-client >/dev/null 2>&1; then
  if systemctl is-active --quiet fail2ban 2>/dev/null; then
    BANNED=$(sudo fail2ban-client status sshd 2>/dev/null | awk -F: '/Currently banned/{gsub(/ /,"",$2);print $2}')
    ok "fail2ban 已安装并运行${BANNED:+（sshd jail 当前封禁 ${BANNED} 个 IP）}"
  else
    warn "fail2ban 已安装但**没在运行**：sudo systemctl restart fail2ban"
  fi
else
  warn "fail2ban 未安装（--keys-only 会装）"
fi

if [ "$MODE" = "--check" ]; then
  head2 "预演结束（没有修改任何文件）"
  say "  确认上面 authorized_keys 有公钥后，再跑：sudo bash deploy/harden-ssh.sh --keys-only"
  exit 0
fi

# ---------------------------------------------------------------------------
# 1. fail2ban（两个模式都做）
# ---------------------------------------------------------------------------
head2 "一、fail2ban（sshd 爆破防护）"
if ! command -v fail2ban-client >/dev/null 2>&1; then
  say "  安装 fail2ban…"
  sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq fail2ban
fi

sudo mkdir -p "$(dirname "$FAIL2BAN_JAIL")"
sudo tee "$FAIL2BAN_JAIL" >/dev/null <<'JAIL'
# 第 474 批：sshd 爆破防护；第 478 批改用 systemd 后端
#   · 只封 SSH（别把 HTTP 也封了 —— fail2ban 默认就不碰 HTTP，这里显式说明）
#   · **不用 logpath**：Ubuntu 22.04+ 上有 rsyslog 才有 /var/log/auth.log，
#     而云镜像常没有 rsyslog（只有 journal）。第一版写死 logpath，结果 jail 起不来：
#     fail2ban 找不到日志就静默禁用该 jail，`fail2ban-client status sshd` 直接报错。
#   · backend=systemd 读 journal，两种情况都能用
[sshd]
enabled  = true
port     = ssh
filter   = sshd
backend  = systemd
maxretry = 5
findtime = 10m
bantime  = 1h
JAIL
ok "写入 $FAIL2BAN_JAIL"

sudo systemctl enable --now fail2ban >/dev/null 2>&1 || true
sudo systemctl restart fail2ban
#: 重启是**异步**的：立刻 `fail2ban-client status` 会撞上还没建好的 socket
#: （第 474 批第一次跑就遇到过，报 "Failed to access socket path"）。等两秒再查。
sleep 2
# 注意：sshd 的日志路径因发行版而异（Ubuntu 有 auth.log，部分系统只有 journal）。
# 启起来后必须看状态，否则会出现"装了但一个也没封"的假象。
if sudo fail2ban-client status sshd >/dev/null 2>&1; then
  ok "jail sshd 已启用：$(sudo fail2ban-client status sshd | awk -F: '/Currently banned/{gsub(/ /,"",$2);print $2}') 个 IP 在封禁中"
else
  warn "jail sshd 没起来（可能日志路径不对）：sudo fail2ban-client status"
  warn "Ubuntu 24.04 可把 logpath 换成 backend = systemd 再 reload"
fi

if [ "$MODE" = "--keys-only" ]; then
  head2 "完成（只装了 fail2ban，未改 SSH 认证方式）"
  say "  下一步：另开一个终端确认密钥登录可用"
  say "    ssh -o PreferredAuthentications=publickey -o PasswordAuthentication=no ${TARGET_USER}@${SERVER_IP}"
  say "  成功后再执行：sudo bash deploy/harden-ssh.sh --apply"
  exit 0
fi

# ---------------------------------------------------------------------------
# 2. 关密码认证（--apply）—— 先硬拦一道
# ---------------------------------------------------------------------------
head2 "二、关闭密码认证"
if [ "${KEY_COUNT:-0}" -eq 0 ]; then
  bad "拒绝执行：authorized_keys 里没有公钥。"
  bad "先做这一步，否则关掉密码认证后你将无法登录（只能走云控制台 VNC 救场）。"
  exit 1
fi

#: 第 478 批：确认改成"可跳过"。
#: 起因：在 Web 终端/非交互环境下 `read` 读到空值，脚本把"没读到"当成"用户拒绝"，
#: 于是显示"已取消，未做修改" —— 人会以为是自己按错了。
#: 现在：`--yes` 直接跳过；否则读不到输入时**明确报错**（而不是假装用户取消）。
if [ "$ASSUME_YES" != "1" ]; then
  say "  即将写入：PasswordAuthentication no / PermitRootLogin prohibit-password / KbdInteractiveAuthentication no"
  printf '  确认你**已经能用密钥登录**？输入 yes 继续（或加 --yes 跳过）：'
  CONFIRM=""
  read -r CONFIRM || CONFIRM=""
  if [ -z "$CONFIRM" ]; then
    bad "没有读到确认输入（终端不支持交互）。确认密钥可登录后，改用：sudo bash deploy/harden-ssh.sh --apply --yes"
    exit 1
  fi
  [ "$CONFIRM" = "yes" ] || { bad "已取消，未做修改"; exit 1; }
fi

sudo install -d -m 0755 "$SSHD_DIR"
#: 老版本留下的 99-* 先删掉：留着会让人以为"配置在 99 里"，排查时看错文件
sudo rm -f "$OLD_CONF"

sudo tee "$HARDEN_CONF" >/dev/null <<'CONF'
# 第 474 批：SSH 加固；第 479 批改名 00-*（sshd 先读到者生效）
# 放在 sshd_config.d 里、不改主配置，回滚 = 删掉本文件 + reload ssh
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
PubkeyAuthentication yes
MaxAuthTries 3
CONF
ok "写入 $HARDEN_CONF（回滚 = 删掉这个文件 + systemctl reload ssh）"

# 先 -t 校验语法：写坏了 sshd 不重启，等于把新会话也挡了
if ! sudo sshd -t; then
  bad "sshd 配置语法检查不通过，已停在 reload 之前。"
  bad "删掉 $SSHD_DIR/99-hardening.conf 后重试。"
  exit 1
fi
sudo systemctl reload ssh 2>/dev/null || sudo systemctl reload sshd
ok "sshd 已 reload"

AFTER=$(sudo sshd -T 2>/dev/null | awk '/^passwordauthentication/{print $2}')
if [ "$AFTER" = "no" ]; then
  ok "PasswordAuthentication 现在是 no"
else
  bad "PasswordAuthentication 仍是 ${AFTER} —— 被别的配置抢先了。实际生效的声明："
  sudo grep -rn '^[[:space:]]*PasswordAuthentication' /etc/ssh/sshd_config /etc/ssh/sshd_config.d/ 2>/dev/null | sed 's/^/     /'
  bad "sshd 对同一关键字是**先读到的生效**：请把本脚本写的 ${HARDEN_CONF} 改成编号更小的文件名（如 00-）"
  exit 1
fi

head2 "⚠️ 收尾（务必照做）"
say "  1. **不要关当前这个会话**，另开一个终端试："
say "       ssh -o PreferredAuthentications=password -o PubkeyAuthentication=no ${TARGET_USER}@${SERVER_IP}"
say "     期望：Permission denied (publickey).  ← 说明密码确实关掉了"
say "  2. 再用密钥登录一次确认正常："
say "       ssh ${TARGET_USER}@${SERVER_IP}"
say "  3. 两条都对，才关掉旧会话。"
say "  4. 回滚（万一自己被挡）：云控制台 VNC 登录后删除 $HARDEN_CONF 并 reload ssh"
