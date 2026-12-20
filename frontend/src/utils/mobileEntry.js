/**
 * 第 638 批：手机 UA 入口分流 + "访问电脑版"逃生口。
 *
 * 背景（第 637 批上线后的 nginx 实测）：桌面首页/Footer/登录页的 `/m/` 入口已铺，
 * 但 18 天 `/m/` 非 curl 访问是 0，而移动 UA 仍在访问桌面 `/`（大多数是爬虫/旧 UA，
 * 但也说明"从首页来的人"没有在手机上进到手机版）。本文件只做**首页**的分流判断，
 * 不动其它路由（`/login`、`/detect`、`/admin` 等仍可直达桌面版），并给手机用户留
 * "访问电脑版"的持久偏好（`localStorage.crop_prefer_desktop = '1'`）。
 *
 * 不重定向：桌面 UA、爬虫/无头浏览器、已经选择过电脑版的用户、带 `?desktop=1` 的链接。
 */

export const MOBILE_PREFER_KEY = 'crop_prefer_desktop';

const MOBILE_UA = /(Android|iPhone|iPod|Windows Phone|HarmonyOS|Mobile)/i;
// 移动 UA 里也有很多爬虫/旧设备 UA；这些不要被送到手机版，否则会丢桌面收录/被误判
const BOT_UA = /(bot|crawler|spider|slurp|bingpreview|yandex|baiduspider|bytespider|petalbot|applebot|facebookexternalhit|headlesschrome|lighthouse)/i;

/** 是否是"真人手机浏览器"（仅看 UA，不依赖屏幕宽度，平板/窄窗口桌面不误跳） */
export function isMobilePhoneUserAgent(ua = '') {
  const text = String(ua || '');
  if (!text) return false;
  return MOBILE_UA.test(text) && !BOT_UA.test(text);
}

/** 读取"用户选择过电脑版"的偏好（storage 可注入，便于测试；异常时按未选择处理） */
export function readDesktopPreference(storage) {
  try {
    const target = storage || globalThis.localStorage;
    return Boolean(target && target.getItem(MOBILE_PREFER_KEY) === '1');
  } catch {
    return false;
  }
}

/** 记住"这次用户选的是电脑版"，后续再访问 `/` 不自动跳手机版 */
export function markDesktopPreference(storage) {
  try {
    const target = storage || globalThis.localStorage;
    if (target) target.setItem(MOBILE_PREFER_KEY, '1');
  } catch {
    /* 隐私模式/禁用存储：本次不记住，链接仍可通过 ?desktop=1 进电脑版 */
  }
}

/** 把 `from` 带进手机版入口，方便 nginx 按来源统计（home_cta / footer / login / ua_redirect / qr） */
export function mobileEntryUrl(from = '') {
  return from ? `/m/?from=${encodeURIComponent(from)}` : '/m/';
}

/**
 * 首页是否要自动送手机版。
 * @param {{ua?: string, path?: string, search?: string, preferDesktop?: boolean}} input
 */
export function shouldRedirectHomeToMobile({ ua = '', path = '/', search = '', preferDesktop = false } = {}) {
  if (path !== '/') return false;
  if (preferDesktop) return false;
  if (/[?&]desktop=1(?:&|$)/.test(String(search || ''))) return false;
  return isMobilePhoneUserAgent(ua);
}
