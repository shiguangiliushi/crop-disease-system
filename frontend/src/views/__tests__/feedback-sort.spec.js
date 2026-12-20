/**
 * 第 636 批：反馈列表「最久优先」排序（清旧账）。
 *
 * 防的是：按钮/下拉画了但没接进请求或 URL，或后端参数没进 buildParams。
 * 静态扫描（与 ops-assistant-render.spec.js 同一种做法）：
 *   · `ordering` 是独立 ref，进 `useQueryState`（?ordering=timestamp 可分享/刷新保留）；
 *   · `buildParams` 在 ordering === 'timestamp' 时传 `ordering: 'timestamp'`；
 *   · 模板有排序下拉（最新优先 / 最久优先）；中英文案成对。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const HERE = dirname(fileURLToPath(import.meta.url));
const SOURCE = readFileSync(resolve(HERE, '../AdminFeedbackView.vue'), 'utf8');
const MESSAGES = readFileSync(resolve(HERE, '../../i18n/messages.js'), 'utf8');

describe('反馈列表：最久优先排序（第 636 批）', () => {
  it('ordering 进 useQueryState，并可随 URL 恢复', () => {
    expect(SOURCE).toContain("const ordering = ref('-timestamp')");
    expect(SOURCE).toContain("ordering: { ref: ordering, type: 'string', default: '-timestamp' }");
    expect(SOURCE).toContain("ordering.value === 'timestamp' ? { ordering: 'timestamp' } : {}");
  });

  it('模板有排序下拉（最新/最久）；清筛选会回到最新优先', () => {
    expect(SOURCE).toContain('v-model="ordering"');
    expect(SOURCE).toContain("feedbackAdmin.sortNewest");
    expect(SOURCE).toContain("feedbackAdmin.sortOldest");
    expect(SOURCE).toContain("value=\"timestamp\"");
    expect(SOURCE).toContain("ordering.value = '-timestamp'");
  });

  it('中英文案成对', () => {
    expect(MESSAGES).toContain("sortOldest: '最久优先'");
    expect(MESSAGES).toContain("sortOldest: 'Oldest first'");
    expect(MESSAGES).toContain("sortNewest: '最新优先'");
    expect(MESSAGES).toContain("sortNewest: 'Newest first'");
  });
});
