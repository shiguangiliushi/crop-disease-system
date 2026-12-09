/**
 * 词条无配图时的占位图（第 603 批）
 *
 * ## 为什么不用"暂无图片"四个字了
 *
 * 27 条新词条暂时没有实拍图，原来统一显示一张灰底叶子剪影 + 「暂无图片」。
 * 在 65 条的列表里，这种灰块一眼就能看出"这条没做完"，比空白更扎眼。
 * 改成**按作物显示 emoji + 浅色品牌底**，观感上与有图卡片同构，
 * 同时仍能一眼看出"这里放的是图，只是还没有实拍"。
 *
 * ## 为什么生成 SVG data URI 而不是引入图片资源
 *
 *   · 不增加构建产物、不发额外请求（离线/PWA 也能显示）；
 *   · 颜色取主题令牌，深浅色与整站一致；
 *   · 文本随语言切换（`t('news.noImage')`），英文界面不会露中文。
 *
 * emoji 由**系统字体**渲染 —— 不依赖任何图标库加载成功。
 */

/** 作物 → emoji（与首页/关于页那套一致；库里的 `crop_type` 是中文） */
const CROP_EMOJI = {
  苹果: '🍎',
  番茄: '🍅',
  马铃薯: '🥔',
  玉米: '🌽',
  葡萄: '🍇',
  草莓: '🍓',
  柑橘: '🍊',
  柠檬: '🍋',
  桃子: '🍑',
  樱桃: '🍒',
  西瓜: '🍉',
  甜瓜: '🍈',
  黄瓜: '🥒',
  茄子: '🍆',
  甜椒: '🫑',
  辣椒: '🌶️',
  南瓜: '🎃',
  白菜: '🥬',
  甘蓝: '🥬',
  生菜: '🥬',
  菜豆: '🫘',
  豇豆: '🫘',
  大豆: '🫘',
  树莓: '🍇',
  蓝莓: '🫐',
  桃: '🍑',
  梨: '🍐',
  猕猴桃: '🥝',
  香蕉: '🍌',
}

/** 多作物/虫害/生理性条目：没有具体作物时用的通用标记 */
const GENERIC_EMOJI = '🌿'

/** 取作物对应的 emoji；认不出时退回通用标记 */
export function cropEmoji(cropType) {
  const key = String(cropType || '').trim()
  if (!key) return GENERIC_EMOJI
  if (CROP_EMOJI[key]) return CROP_EMOJI[key]
  // 兼容"番茄（大果型）""多作物"这类带后缀的写法
  for (const name of Object.keys(CROP_EMOJI)) {
    if (key.includes(name)) return CROP_EMOJI[name]
  }
  return GENERIC_EMOJI
}

/**
 * 生成占位图（SVG data URI）。
 *
 * @param {{ cropType?: string, label?: string }} options
 *        `label` 是图下方小字（调用方传 `t('news.noImage')`，保证随语言切换）
 */
export function placeholderImage({ cropType = '', label = '' } = {}) {
  const emoji = cropEmoji(cropType)
  const safeLabel = String(label || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300" viewBox="0 0 400 300">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#f4faf6"/>
      <stop offset="1" stop-color="#e6f2ea"/>
    </linearGradient>
  </defs>
  <rect width="400" height="300" fill="url(#g)"/>
  <circle cx="200" cy="128" r="66" fill="#ffffff" opacity="0.75"/>
  <text x="200" y="158" font-size="76" text-anchor="middle">${emoji}</text>
  <text x="200" y="228" font-family="PingFang SC,Microsoft YaHei,sans-serif" font-size="15"
        fill="#7c9a8a" text-anchor="middle">${safeLabel}</text>
</svg>`

  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`
}
