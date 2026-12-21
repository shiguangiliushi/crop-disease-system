/**
 * 第 644 批：管理员备注在后台列表/详情头部可见。
 *
 * 背景：用户给账号 123456 备注了「小刘」并保存成功（DB/接口里 admin_note=小刘），
 * 但备注此前只在详情弹窗的文本框里出现，后台列表/详情头部仍只显示 username；
 * 用户以为没保存。备注不等于用户名/姓名（不改用户身份展示），但应让管理员一眼看到。
 *
 * 这里钉住：
 *  - 用户列表用户列：admin_note 非空时显示「备注：小刘」徽标（长文省略、悬浮看全文）；
 *  - 详情头部：显示当前 admin_note；保存后 `detail.value = data.user` 且 `reload()` 会刷新列表；
 *  - 中英文案成对；公开用户接口不返回 admin_note 的边界由后端 test_note_is_not_exposed_to_the_user 守卫。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const HERE = dirname(fileURLToPath(import.meta.url));
const read = (rel) => readFileSync(resolve(HERE, rel), 'utf8');
const VIEW = read('../AdminUsersView.vue');
const MESSAGES = read('../../i18n/messages.js');

describe('管理端用户备注展示（第 644 批）', () => {
  it('列表用户列展示备注徽标；保存备注后重新加载列表', () => {
    expect(VIEW).toContain('v-if="row.admin_note"');
    expect(VIEW).toContain('class="user-admin-note"');
    expect(VIEW).toContain("t('adminUsers.adminNoteShow', { note: row.admin_note })");
    expect(VIEW).toMatch(/const saveNote = async[\s\S]{0,900}await reload\(\);/);
    expect(VIEW).toContain('备注≠用户名/姓名');
  });

  it('详情头部展示当前备注，中英文案成对', () => {
    expect(VIEW).toContain('v-if="detail.admin_note"');
    expect(VIEW).toContain('class="detail-admin-note"');
    expect(VIEW).toContain("t('adminUsers.adminNoteShow', { note: detail.admin_note })");
    expect(MESSAGES).toContain("adminNoteShow: '备注：{note}'");
    expect(MESSAGES).toContain("adminNoteShow: 'Note: {note}'");
  });
});
