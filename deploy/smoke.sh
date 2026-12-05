#!/usr/bin/env bash
# ============================================================================
# 部署后冒烟检查（第 562 批）
# ============================================================================
#
# 为什么需要：这个项目多次出现"仓库修好了、线上还是旧构建"（静态资源 301 死循环、
# i18n 裸 key、逐叶结果空数组）。人工点几下页面覆盖不到这些，而一次 curl 全都能看。
#
# 用法：
#   ./deploy/smoke.sh                          # 只查状态码
#   ./deploy/smoke.sh --bundle index-abc123.js # 同时核对线上加载的 bundle 名
#   ./deploy/smoke.sh --base https://example.com
#
# 退出码：0 全通过；1 有失败项（逐项打印）。
# 只读：不改任何文件、不重启任何服务。
# ============================================================================
set -uo pipefail

BASE="${BASE:-https://www.shiguangiliushi.com}"
EXPECT_BUNDLE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --base) BASE="$2"; shift 2 ;;
    --bundle) EXPECT_BUNDLE="$2"; shift 2 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "未知参数：$1"; exit 2 ;;
  esac
done

fail=0
pass=0

# check <描述> <期望码> <url>
check() {
  local label="$1" want="$2" url="$3"
  local code
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$url" 2>/dev/null)
  if [[ "$code" == "$want" ]]; then
    printf '  ✓ %-28s %s\n' "$label" "$code"
    pass=$((pass + 1))
  else
    printf '  ✗ %-28s %s（期望 %s）\n' "$label" "$code" "$want"
    fail=$((fail + 1))
  fi
}

echo "冒烟检查：$BASE"

# ① 存活与健康
check "首页" 200 "$BASE/"
check "健康检查" 200 "$BASE/api/health/"
check "管理端登录页" 200 "$BASE/admin/login/"
check "robots.txt" 200 "$BASE/robots.txt"
check "sitemap.xml" 200 "$BASE/sitemap.xml"

# ② 静态资源（这条专治"强制 https 把 /static/ 301 回自己"那次事故）
check "静态资源" 200 "$BASE/static/admin/css/base.css"

# ③ 健康检查内容：models 段必须存在且检测器已配置时已加载
health=$(curl -s --max-time 15 "$BASE/api/health/" 2>/dev/null)
if printf '%s' "$health" | grep -q '"models"'; then
  printf '  ✓ %-28s %s\n' "健康检查含 models" "ok"
  pass=$((pass + 1))
else
  printf '  ✗ %-28s %s\n' "健康检查含 models" "缺失（可能是旧后端）"
  fail=$((fail + 1))
fi

# ④ 前端 bundle 名（可选）：线上 index.html 引用的必须是刚部署的那个
if [[ -n "$EXPECT_BUNDLE" ]]; then
  actual=$(curl -s --max-time 15 "$BASE/" 2>/dev/null | grep -o 'assets/index-[A-Za-z0-9_-]*\.js' | head -n 1)
  if [[ "$actual" == "assets/$EXPECT_BUNDLE" || "$actual" == "$EXPECT_BUNDLE" ]]; then
    printf '  ✓ %-28s %s\n' "前端 bundle" "$actual"
    pass=$((pass + 1))
  else
    printf '  ✗ %-28s %s（期望 %s）\n' "前端 bundle" "${actual:-未取到}" "$EXPECT_BUNDLE"
    fail=$((fail + 1))
  fi
fi

echo
if [[ $fail -gt 0 ]]; then
  echo "✗ $pass 项通过，$fail 项失败 —— 先查容器日志再回滚"
  exit 1
fi
echo "✅ 全部通过（$pass 项）"
