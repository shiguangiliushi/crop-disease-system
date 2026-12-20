/**
 * 第 636 批：全局「问助手」入口（顶栏，仅全权管理员）。
 *
 * 之前助手只在「系统 → 系统助手」二级页签里；634/635 上线后 21h 仍 0 新增使用。
 * 这里钉住：
 *   · 顶栏入口对全权管理员可见（`authStore.isAdmin`，与后端 is_full_admin 同口径）；
 *   · 跳到 `/admin/health?tab=assistant&source=global_entry`（source 用于入口归因）；
 *   · 样式/文案中英成对（顶栏按钮不是裸文字）。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const HERE = dirname(fileURLToPath(import.meta.url));
const SOURCE = readFileSync(resolve(HERE, '../AdminLayout.vue'), 'utf8');
const MESSAGES = readFileSync(resolve(HERE, '../../i18n/messages.js'), 'utf8');

describe('全局「问助手」入口（第 636 批）', () => {
  it('顶栏入口仅全权管理员可见，跳助手页并带 source=global_entry', () => {
    expect(SOURCE).toContain('class="admin-ask-assistant"');
    expect(SOURCE).toContain('v-if="authStore.isAdmin"');
    expect(SOURCE).toContain("path: '/admin/health'");
    expect(SOURCE).toContain("tab: 'assistant'");
    expect(SOURCE).toContain("source: 'global_entry'");
    expect(SOURCE).toContain("t('adminLayout.askAssistant')");
    expect(SOURCE).toContain("t('adminLayout.askAssistantHint')");
    expect(SOURCE).toContain('.admin-ask-assistant');
  });

  it('中英文案成对', () => {
    expect(MESSAGES).toContain("askAssistant: '问助手'");
    expect(MESSAGES).toContain("askAssistant: 'Ask assistant'");
    expect(MESSAGES).toContain('有问题直接问系统助手');
    expect(MESSAGES).toContain('Ask the assistant about system status');
  });
});
