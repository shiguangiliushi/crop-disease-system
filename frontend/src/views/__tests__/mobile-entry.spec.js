/**
 * 第 637 批：移动 H5 入口（/m/）在桌面端要有可见入口。
 *
 * 背景：生产 `/m/` 已上线且功能完整，但 18 天 nginx 日志里非 curl 访问为 0，
 * 桌面首页/Footer/登录页都没有 `/m/` 链接。这里钉住三处入口与来源参数（便于 nginx 统计），
 * 以及中英文案成对（缺键会原样显示 key）。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import {
  isMobilePhoneUserAgent,
  markDesktopPreference,
  mobileEntryUrl,
  readDesktopPreference,
  shouldRedirectHomeToMobile,
} from '../../utils/mobileEntry.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const HOME = readFileSync(resolve(HERE, '../HomeView.vue'), 'utf8');
const AUTH = readFileSync(resolve(HERE, '../../components/AuthShell.vue'), 'utf8');
const APP = readFileSync(resolve(HERE, '../../App.vue'), 'utf8');
const MESSAGES = readFileSync(resolve(HERE, '../../i18n/messages.js'), 'utf8');

describe('桌面端 → 移动 H5（/m/）入口（第 637 批）', () => {
  it('首页有手机版 CTA，带 from=home_cta', () => {
    expect(HOME).toContain('class="mobile-entry"');
    expect(HOME).toContain('href="/m/?from=home_cta"');
    expect(HOME).toContain("t('home.mobileEntryTitle')");
    expect(HOME).toContain("t('home.mobileEntryCta')");
  });

  it('全局 Footer 与登录页也有入口（from=footer / login）', () => {
    expect(APP).toContain('href="/m/?from=footer"');
    expect(APP).toContain("$t('footer.mobileEntry')");
    expect(AUTH).toContain('href="/m/?from=login"');
    expect(AUTH).toContain("t('auth.mobileEntry')");
  });

  it('中英文案成对', () => {
    expect(MESSAGES).toContain("mobileEntryTitle: '在田里，用手机拍一张就够了'");
    expect(MESSAGES).toContain("mobileEntryTitle: 'In the field, one phone photo is enough'");
    expect(MESSAGES).toContain("mobileEntry: '手机拍照识别'");
    expect(MESSAGES).toContain("mobileEntry: 'Phone camera version'");
  });
});

describe('手机 UA 首页分流 + 访问电脑版逃生口（第 638 批）', () => {
  const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_3 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.3 Mobile/15E148 Safari/604.1';
  const ANDROID = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36';
  const DESKTOP = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36';

  it('真人手机 UA 访问首页 → 跳 /m/；桌面、爬虫、非首页不跳', () => {
    expect(shouldRedirectHomeToMobile({ ua: IPHONE, path: '/' })).toBe(true);
    expect(shouldRedirectHomeToMobile({ ua: ANDROID, path: '/' })).toBe(true);
    expect(shouldRedirectHomeToMobile({ ua: DESKTOP, path: '/' })).toBe(false);
    expect(shouldRedirectHomeToMobile({ ua: IPHONE, path: '/detect' })).toBe(false);
    expect(shouldRedirectHomeToMobile({ ua: 'Mozilla/5.0 (iPhone) ... Googlebot/2.1 +http://www.google.com/bot.html', path: '/' })).toBe(false);
    expect(isMobilePhoneUserAgent('Mozilla/5.0 (Linux; Android 10) HeadlessChrome/158.0 Safari/537.36')).toBe(false);
  });

  it('选过电脑版 / ?desktop=1 → 不自动跳；偏好可持久化且异常不崩', () => {
    expect(shouldRedirectHomeToMobile({ ua: IPHONE, path: '/', preferDesktop: true })).toBe(false);
    expect(shouldRedirectHomeToMobile({ ua: IPHONE, path: '/', search: '?desktop=1' })).toBe(false);
    expect(shouldRedirectHomeToMobile({ ua: IPHONE, path: '/', search: '?foo=1&desktop=1&bar=2' })).toBe(false);
    expect(shouldRedirectHomeToMobile({ ua: IPHONE, path: '/', search: '?desktop=0' })).toBe(true);

    const store = new Map();
    const storage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v) };
    expect(readDesktopPreference(storage)).toBe(false);
    markDesktopPreference(storage);
    expect(readDesktopPreference(storage)).toBe(true);
    // storage 抛错（隐私模式）：读 false、写不抛
    const broken = { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); } };
    expect(readDesktopPreference(broken)).toBe(false);
    expect(() => markDesktopPreference(broken)).not.toThrow();
  });

  it('入口来源参数统一编码，便于 nginx 统计', () => {
    expect(mobileEntryUrl('qr')).toBe('/m/?from=qr');
    expect(mobileEntryUrl('ua_redirect')).toBe('/m/?from=ua_redirect');
    expect(mobileEntryUrl('')).toBe('/m/');
  });
});
