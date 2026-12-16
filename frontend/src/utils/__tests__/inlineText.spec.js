/**
 * 内联加粗渲染（第 608 批）
 *
 * 用户协议/隐私政策里同时出现过两种写法，渲染路径还不一样：
 * 段落走 `{{ }}`（HTML 被转义，`<strong>` 原样漏出）、列表项走 `v-html`（`**` 漏出）。
 * 现在内容统一写 `**加粗**`，由 renderInline 先转义、再放行 <strong>。
 */
import { describe, it, expect } from 'vitest'
import { renderInline, escapeHtml } from '@/utils/inlineText'

describe('escapeHtml', () => {
  it('转义五个 HTML 元字符', () => {
    expect(escapeHtml('<b>&"\'')).toBe('&lt;b&gt;&amp;&quot;&#39;')
  })

  it('null/undefined 当空串', () => {
    expect(escapeHtml(null)).toBe('')
    expect(escapeHtml(undefined)).toBe('')
  })
})

describe('renderInline', () => {
  it('**加粗** 变成 <strong>', () => {
    expect(renderInline('**15 天冷静期**：期间数据保留'))
      .toBe('<strong>15 天冷静期</strong>：期间数据保留')
  })

  it('一段里多处加粗都能处理', () => {
    expect(renderInline('**账号信息**与**识别记录**'))
      .toBe('<strong>账号信息</strong>与<strong>识别记录</strong>')
  })

  it('落单的 ** 原样保留，不被吞掉', () => {
    expect(renderInline('这里只有一个 ** 号')).toBe('这里只有一个 ** 号')
  })

  it('源码里的 HTML 被转义，不会执行', () => {
    expect(renderInline('<script>alert(1)</script>'))
      .toBe('&lt;script&gt;alert(1)&lt;/script&gt;')
  })

  it('用户输入的 <strong> 也不会被当成标签（只认 ** ）', () => {
    expect(renderInline('<strong>假加粗</strong>'))
      .toBe('&lt;strong&gt;假加粗&lt;/strong&gt;')
  })

  it('换行变 <br>', () => {
    expect(renderInline('第一行\n第二行')).toBe('第一行<br>第二行')
  })

  it('加粗内容里的引号也已转义（不会破坏属性）', () => {
    expect(renderInline('**a"b**')).toBe('<strong>a&quot;b</strong>')
  })
})
