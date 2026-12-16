/**
 * 无配图占位图（第 603 批）
 *
 * 27 条词条暂时没有实拍图。原来统一显示灰底叶子剪影 + 「暂无图片」，
 * 在 65 条列表里一眼就能看出"这条没做完"。改成**按作物显示 emoji**，
 * 观感与有图卡片同构，同时仍然说明"这里本该有张图"。
 */
import { describe, it, expect } from 'vitest'
import { cropEmoji, placeholderImage } from '@/utils/cropPlaceholder'

describe('cropEmoji：作物 → emoji', () => {
  it('常见作物有对应 emoji', () => {
    expect(cropEmoji('番茄')).toBe('🍅')
    expect(cropEmoji('黄瓜')).toBe('🥒')
    expect(cropEmoji('白菜')).toBe('🥬')
    expect(cropEmoji('苹果')).toBe('🍎')
  })

  it('带后缀的写法也能认出来', () => {
    expect(cropEmoji('番茄（大果型）')).toBe('🍅')
  })

  it('认不出的作物退回通用标记', () => {
    expect(cropEmoji('多作物')).toBe('🌿')
    expect(cropEmoji('')).toBe('🌿')
    expect(cropEmoji(null)).toBe('🌿')
  })
})

describe('placeholderImage：SVG data URI', () => {
  it('是可直接用于 img src 的 data URI', () => {
    const uri = placeholderImage({ cropType: '黄瓜', label: '暂无配图' })
    expect(uri.startsWith('data:image/svg+xml;charset=utf-8,')).toBe(true)
    expect(uri).toContain('%3Csvg')   // encodeURIComponent 之后的 <svg
  })

  it('包含作物 emoji 与传入的文案', () => {
    const uri = placeholderImage({ cropType: '番茄', label: '暂无配图' })
    const decoded = decodeURIComponent(uri.split(',')[1])
    expect(decoded).toContain('🍅')
    expect(decoded).toContain('暂无配图')
  })

  it('文案里的尖括号会被转义（不破坏 SVG）', () => {
    const uri = placeholderImage({ cropType: '番茄', label: '</svg><script>' })
    const decoded = decodeURIComponent(uri.split(',')[1])
    expect(decoded).not.toContain('</svg><script>')
    expect(decoded).toContain('&lt;/svg&gt;')
  })

  it('不传作物也能生成（通用标记）', () => {
    const decoded = decodeURIComponent(placeholderImage().split(',')[1])
    expect(decoded).toContain('🌿')
  })
})
