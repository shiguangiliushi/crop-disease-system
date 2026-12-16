/**
 * 管理端用户列表的「真实 / 游客口径」（第 447 批首版，第 553 批改口径）
 *
 * 背景：管理端「用户总数」显示 13、系统健康页显示 11 —— 因为健康/看板走
 * `real_users()`（排除游客试用账号），而用户列表把 `guest_*` 一起算了。
 * 两个数字都不错，但界面上没交代口径，演示时看着像"统计坏了"。
 * 第 447 批的修法：后端支持 `?include_guests=false`，「用户总数」按真实用户计。
 *
 * 但那一版的游客数是**推算**出来的：`全部 − 真实`。差值里还夹着**已注销账号**
 * （`soft_delete()` 之后 `is_deleted=True`：既不在"真实用户"里，也不该算游客），
 * 线上因此出现"游客 5 位"而真实游客只有 2 位。
 *
 * 第 553 批改成分别查三个口径：
 *   · `全部`   —— 默认口径（未注销），与列表条数一致；
 *   · `真实`   —— `include_guests=false`；
 *   · `游客`   —— `guest=true`（后端本批新增的筛选参数）。
 * 小字写"真实 X · 试用 Y"，且 X + Y 恒等于总数。
 *
 * 这是静态扫描用例（与 `admin-system-tabs.spec.js` 同一套路）：组件是纯 UI，
 * 用 jsdom 挂载成本高、收益低，而这里要钉的恰好是"有没有把这三个参数发出去"。
 */
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

import { describe, expect, it } from 'vitest';

import { en as enMessages, zhCN } from '@/i18n/messages';

const here = dirname(fileURLToPath(import.meta.url));
const viewSource = readFileSync(resolve(here, '../../views/AdminUsersView.vue'), 'utf-8');

describe('管理端用户列表：真实 / 游客口径', () => {
  it('三个口径分别查：全部、真实、游客', () => {
    // 真实用户仍然靠 include_guests=false
    expect(viewSource).toMatch(/include_guests:\s*'false'/);
    // 第 553 批：游客改为单独查，不再从差值推算
    expect(viewSource).toMatch(/guest:\s*'true'/);
    expect(viewSource).toMatch(/total:\s*all\?\.count/);
    expect(viewSource).toMatch(/real:\s*real\?\.count/);
    expect(viewSource).toMatch(/guests:\s*guests\?\.count/);
  });

  it('游客数不再用「全部 − 真实」推算', () => {
    // 差值里会混进已注销账号：线上出现过"游客 5 位"而真实游客只有 2 位
    expect(viewSource).not.toMatch(/Math\.max\(\s*totalAll\s*-\s*totalReal/);
    // 旧版把"用户总数"写成真实用户数，导致卡片数字与列表条数（含游客）对不上
    expect(viewSource).not.toMatch(/total:\s*totalReal/);
  });

  it('「账号范围」下拉有「仅真实用户」，并且会转成 include_guests=false', () => {
    expect(viewSource).toContain('value="real_only"');
    expect(viewSource).toMatch(/scope === 'real_only'\)\s*params\.include_guests = 'false'/);
  });

  it('中英文都补齐了文案', () => {
    const zhKeys = zhCN.adminUsers;
    const enKeys = enMessages.adminUsers;
    for (const key of ['scopeRealOnly', 'statGuests', 'statBreakdown']) {
      expect(zhKeys[key], `zh.${key}`).toBeTruthy();
      expect(enKeys[key], `en.${key}`).toBeTruthy();
    }
  });
});
