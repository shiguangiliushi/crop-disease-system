/**
 * 第 640 批：农技资讯栏目定位回归。
 *
 * 背景：ICP 备案通过后，决定把原「行业动态」改造成只发自有内容的「农技资讯」：
 * - 外部来源的 7 篇旧资讯已下架（保留后台草稿，见执行记录，不在代码里）；
 * - 首页/导航/页头/帮助改为「农技资讯」；页头明示不转载外部新闻；
 * - 公开分类只保留「农技科普 / 平台公告」；
 * - `/news` 与 `/news/:id` 改为匿名可读（与 `PUBLIC_NEWS_ENABLED=true` 一致）；
 * - 前端开 `VITE_FEATURE_NEWS=true`，论坛/咨询仍关闭。
 * 数据侧「只有自有内容」由上线验证与后台审核流程保证，这里钉住代码/文案/开关口径。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const HERE = dirname(fileURLToPath(import.meta.url));
const read = (rel) => readFileSync(resolve(HERE, rel), 'utf8');
const ENV = read('../../../.env.production');
const MESSAGES = read('../../i18n/messages.js');
const NEWS_VIEW = read('../NewsView.vue');
const ROUTER = read('../../router/index.js');
const NEWS_API = read('../../api/news.js');

describe('农技资讯栏目定位（第 640 批）', () => {
  it('开关：资讯开，论坛/咨询仍关', () => {
    expect(ENV).toContain('VITE_FEATURE_NEWS=true');
    expect(ENV).toContain('VITE_FEATURE_FORUM=false');
    expect(ENV).toContain('VITE_FEATURE_CONSULT=false');
  });

  it('文案与定位：农技资讯 + 自有内容说明（中英成对）', () => {
    expect(MESSAGES).toContain("title: '农技资讯'");
    expect(MESSAGES).toContain("title: 'Agri Info'");
    expect(MESSAGES).toContain("ownContentNote: '本栏目只发布本站编辑整理、复核的自有农技与平台内容，不转载外部新闻。'");
    expect(MESSAGES).toContain("ownContentNote: 'Only in-house agronomy and platform content, edited and reviewed by this site — no external news reposts.'");
    expect(MESSAGES).toContain("catTech: '农技科普'");
    expect(MESSAGES).toContain("catNotice: '平台公告'");
    expect(NEWS_VIEW).toContain('class="own-content-note"');
    expect(NEWS_VIEW).toContain("t('news.ownContentNote')");
  });

  it('公开分类只保留 农技科普 / 平台公告；旧分类仅作显示兼容', () => {
    // 筛选数组只含 tech / notice
    expect(NEWS_VIEW).toContain("const categories = computed(() => [\n  { label: t('news.catTech'), value: 'tech' },\n  { label: t('news.catNotice'), value: 'notice' },\n]);");
    expect(NEWS_VIEW).not.toContain("{ label: t('news.catMarket'), value: 'market' }");
    expect(NEWS_VIEW).toContain('const categoryLabels = computed');
    expect(NEWS_API).toContain("label: '农技科普', labelKey: 'news.catTech'");
    expect(NEWS_API).toContain("label: '平台公告', labelKey: 'news.catNotice'");
  });

  it('资讯列表/详情公开可读（不再 requiresAuth）；管理路由仍需管理员', () => {
    expect(ROUTER).not.toMatch(/path: '\/news',\s+name: 'news',[\s\S]{0,160}requiresAuth: true/);
    expect(ROUTER).not.toMatch(/path: '\/news\/:id',[\s\S]{0,220}requiresAuth: true/);
    expect(ROUTER).toContain("title: '农技资讯'");
    expect(ROUTER).toContain("title: '资讯详情'");
    // /news/create 与 /news/:id/edit 仍要求管理员（历史深链重定向）
    expect(ROUTER).toMatch(/path: '\/news\/create',[\s\S]{0,220}requiresAdmin: true/);
    expect(ROUTER).toMatch(/path: '\/news\/:id\/edit',[\s\S]{0,220}requiresAdmin: true/);
  });
});

describe('农技资讯空列表口径（第 643 批：C 暂时保留入口）', () => {
  it('暂无已发布内容：有明确说明与下一步提示（中英成对），不再只写“暂无资讯”', () => {
    expect(MESSAGES).not.toContain("noNews: '暂无资讯'");
    expect(MESSAGES).toContain("noNews: '当前暂无已发布内容'");
    expect(MESSAGES).toContain("noNews: 'No info published yet'");
    expect(MESSAGES).toContain("noNewsHint: '本栏目只发布本站编辑整理的农技科普与平台公告，有新内容会在这里更新。'");
    expect(MESSAGES).toContain("noNewsHint: 'This section only publishes in-house agronomy guides and platform notices. New items will appear here.'");
    expect(NEWS_VIEW).toContain("t('news.noNewsHint')");
    expect(NEWS_VIEW).toContain('class="news-empty-hint"');
  });

  it('筛选无匹配与整栏为空区分；空列表时隐藏“怎么用好农技资讯”指南', () => {
    expect(MESSAGES).toContain("noMatch: '没有找到符合条件的资讯'");
    expect(MESSAGES).toContain("noMatchHint: '可以试试更换关键词、分类或时间范围。'");
    expect(NEWS_VIEW).toContain("hasActiveFilter ? t('news.noMatch') : t('news.noNews')");
    expect(NEWS_VIEW).toContain('const hasActiveFilter = computed');
    expect(NEWS_VIEW).toMatch(/<PageExtras\s+v-if="newsList\.length > 0"/);
  });
});
