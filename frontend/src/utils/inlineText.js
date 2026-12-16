/**
 * 单行内联格式（第 608 批）
 *
 * ## 解决什么问题
 *
 * 用户协议/隐私政策/帮助中心的正文里，原本混着两种写法：
 *
 *   · 列表项用 `v-html` 渲染，写的是 `<strong>…</strong>`（能生效）；
 *   · 段落用 `{{ }}` 渲染，写的是 `**…**`（Markdown，**没人解析**）。
 *
 * 于是页面上直接漏出 `**15 天冷静期**` 和 `<strong>仅供参考…</strong>`
 * —— 用户看到的是源码，不是强调。
 *
 * ## 现在的约定
 *
 * **内容统一写 Markdown 加粗 `**…**`**（已把 86 行里的 188 个 HTML 标签批量换掉），
 * 由本函数在渲染前统一转换：先转义 HTML，再把 `**x**` 变成 `<strong>x</strong>`。
 *
 * 为什么先转义：这些内容目前是静态文案，但一旦有人从接口/后台拿到文案再渲染，
 * 直接 `v-html` 就等于开了一个 XSS 口子。先转义再只放行 `<strong>`，风险面最小。
 *
 * 支持范围刻意很小：只有加粗与换行。不做列表/标题/链接 ——
 * 那些交给组件结构表达，正文里再嵌 Markdown 会让版式失控。
 */

const ESCAPES = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}

/** 转义 HTML 元字符（`'` 也转，避免属性注入） */
export function escapeHtml(text) {
  return String(text ?? '').replace(/[&<>"']/g, (ch) => ESCAPES[ch])
}

/**
 * 把一段纯文本渲染成安全的 HTML 片段。
 *
 * - `**加粗**` → `<strong>加粗</strong>`
 * - 换行 → `<br>`
 * - 其余 HTML 一律转义（不会被当成标签执行）
 * - 落单的 `**`（没有配对）原样保留为文本，不会被吞掉
 */
export function renderInline(text) {
  const escaped = escapeHtml(text)
  const bolded = escaped.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
  return bolded.replace(/\r?\n/g, '<br>')
}
