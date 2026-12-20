/**
 * 第 637 批：通知点击在移动端应该落到哪里。
 *
 * 后端反馈回复通知沿用桌面路由：`url = '/feedback'`（见 `services_feedback.notify_replied`）。
 * 桌面 `/feedback` 是「意见反馈中心」，但移动端 `/feedback` 是**提交反馈**，「我的反馈」是
 * `/feedback/mine` —— 之前直接 `router.push(item.url)` 会跳到错误页面，通知里的
 * "管理员回复了你" 看不到回复。
 *
 * 这里按通知类型/URL 映射到移动端页面，不改后端（桌面路由保持不变）：
 *   · feedback → /feedback/mine；url === '/feedback' 也映射过去；
 *   · 论坛 / 新闻 / 咨询在备案期关闭（FEATURE_*=false），移动端没有对应页面 → 返回空，不跳错页；
 *   · 其它站内 URL 原样返回；外链/协议相对 URL 不跳（避免开放重定向）。
 */

const HIDDEN_SECTIONS = ['/forum', '/news', '/consult', '/messages'];

/** @param {{type?: string, url?: string}} item @returns {string} 移动端路由；无合适落点返回 '' */
export function notificationTarget(item) {
  if (!item) return '';
  if (item.type === 'feedback') return '/feedback/mine';
  const url = String(item.url || '').trim();
  if (!url) return '';
  if (url === '/feedback') return '/feedback/mine';
  if (!url.startsWith('/') || url.startsWith('//')) return '';
  if (HIDDEN_SECTIONS.some((prefix) => url === prefix || url.startsWith(`${prefix}/`)
    || url.startsWith(`${prefix}?`))) {
    return '';
  }
  return url;
}
