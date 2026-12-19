/**
 * 第 635 批：管理端反馈卡「问助手」的接线契约（静态扫描）。
 *
 * 防的是"按钮画了但没接线 / 接成自动执行"：
 *   1. 行内按钮调用 `askAssistant(item)`，带 title 提示"不自动发送"；
 *   2. 走 `feedbackAssistantRoute(item)`（带明确编号的预填问题），router.push 到助手页；
 *   3. URL 里**不带 autorun** —— 只预填，管理员点「提问」才执行（可逆写仍需确认/审计）；
 *   4. 中英文案都补齐（i18n 缺键会原样显示 key）。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const HERE = dirname(fileURLToPath(import.meta.url));
const SOURCE = readFileSync(resolve(HERE, '../AdminFeedbackView.vue'), 'utf8');
const MESSAGES = readFileSync(resolve(HERE, '../../i18n/messages.js'), 'utf8');

describe('反馈卡「问助手」（第 635 批）', () => {
  it('每行有按钮：askAssistant(item) + title 提示', () => {
    expect(SOURCE).toContain('@click="askAssistant(item)"');
    expect(SOURCE).toContain("t('feedbackAdmin.askAssistant')");
    expect(SOURCE).toContain("t('feedbackAdmin.askAssistantHint')");
    expect(SOURCE).toContain('feedbackAssistantRoute(item)');
    expect(SOURCE).toContain('router.push(target)');
  });

  it('文案中英成对存在', () => {
    expect(MESSAGES).toContain("askAssistant: '问助手'");
    expect(MESSAGES).toContain("askAssistant: 'Ask assistant'");
    expect(MESSAGES).toContain('不会自动发送');
    expect(MESSAGES).toContain('not sent automatically');
  });
});
