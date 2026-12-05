/**
 * 系统健康页：定时任务断档横幅（第 554 批）
 *
 * 背景：备份 / 健康快照都是"安静的故障"——停了不会有人来报错。
 * 第 448 批已经把任务状态搬上了页面，但要点进面板、还要自己数日期；
 * 第 554 批把结论顶到页首：只要「能从数据验证」的两项过期（健康快照断档、
 * 最近备份超过 36 小时），页首就挂红条，并在任务行上标「已过期」。
 *
 * 这是静态扫描用例（与 `admin-system-tabs.spec.js` / `admin-users-guest-scope.spec.js`
 * 同一套路）：组件是纯 UI，挂载成本高，而这里要钉的是"横幅的触发条件有没有接对"。
 */
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

import { describe, expect, it } from 'vitest';

import { en as enMessages, zhCN } from '@/i18n/messages';

const here = dirname(fileURLToPath(import.meta.url));
const viewSource = readFileSync(resolve(here, '../../views/AdminHealthView.vue'), 'utf-8');

describe('系统健康页：定时任务断档', () => {
  it('横幅只在后端 summary 报过期时出现', () => {
    expect(viewSource).toMatch(/v-if="taskStaleBanner"/);
    expect(viewSource).toMatch(/summary\?\.stale_count/);
    // 过期的是哪两项由后端给，前端不能自己猜
    expect(viewSource).toMatch(/summary\.stale_keys/);
  });

  it('备份要显示"多久之前"，任务行要能标出过期', () => {
    expect(viewSource).toMatch(/taskStatus\.backup\.age_hours/);
    expect(viewSource).toMatch(/task\.stale/);
    expect(viewSource).toMatch(/taskStaleTag/);
  });

  it('中英文都补齐了文案', () => {
    const keys = ['taskStaleTitle', 'taskStaleBody', 'taskStaleHint', 'taskBackupAge', 'taskStaleTag'];
    for (const key of keys) {
      expect(zhCN.health[key], `zh.${key}`).toBeTruthy();
      expect(enMessages.health[key], `en.${key}`).toBeTruthy();
    }
  });
});
