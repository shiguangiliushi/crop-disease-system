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
