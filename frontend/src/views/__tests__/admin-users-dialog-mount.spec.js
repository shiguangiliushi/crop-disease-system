/**
 * 「用户管理」抽屉/弹窗的挂载测试 —— 空数据与 null 状态回归（第 573 批）
 *
 * ## 为什么补这一层
 *
 * 2026-12-06 线上事故：点「详情」直接白屏，报
 *
 * ```
 * TypeError: Cannot read properties of null (reading 'active_device_count')
 * ```
 *
 * 原因是 `#footer` 里直接读了 `detail.xxx`，而抽屉打开时 `detail` 还是 `null`。
 * 那次是靠**源码扫描**（`footer-null-safety.spec.js`）兜住的 —— 那只是止血：
 * 它只认"footer 里有没有 `?.`"，认不出"模板在某个状态下会不会炸"。
 *
 * 这里补真正的挂载测试：用 Element Plus 真实组件 + mock 掉接口，走一遍
 * 「点详情 → 加载中 → 加载完成」「打开各个弹窗」，断言全过程没有 Vue 报错。
 *
 * ## mock 的边界
 *
 * 只 mock 网络层（`@/api/*`）与全局提示（`ElMessage`/`ElMessageBox`），
 * **不 mock 组件本身** —— 否则测的是替身，不是真页面。
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { createPinia, setActivePinia } from 'pinia';
import { createRouter, createWebHistory } from 'vue-router';

import { i18n } from '@/i18n';

// ---- 网络层替身 -----------------------------------------------------------
const api = vi.hoisted(() => ({
  fetchAdminUsers: vi.fn(),
  fetchAdminUser: vi.fn(),
  fetchUserActivity: vi.fn(),
  updateUserStatus: vi.fn(),
  updateUserRole: vi.fn(),
  deleteAdminUser: vi.fn(),
  bulkDeleteAdminUsers: vi.fn(),
  createAdminResetLink: vi.fn(),
  createEditorAccount: vi.fn(),
  exportUsers: vi.fn(),
  exportUserActivity: vi.fn(),
  revokeUserTokens: vi.fn(),
  cancelUserDeletion: vi.fn(),
  purgeUserDeletion: vi.fn(),
  saveAdminNote: vi.fn(),
  adjustUserPoints: vi.fn(),
  notifyUser: vi.fn(),
  grantExpert: vi.fn(),
  revokeExpert: vi.fn(),
}));

vi.mock('@/api/adminUser', () => api);
vi.mock('@/api/consult', () => ({ grantExpert: api.grantExpert, revokeExpert: api.revokeExpert }));

// ElMessage / ElMessageBox 是全局单例：用 spy 换掉方法，**不 mock 整个模块**
// （整模块 mock 会牵连 @popperjs 的 CJS/ESM 互操作，实测报 "Named export 'placements' not found"）
import { ElMessage, ElMessageBox } from 'element-plus';

const messageSpies = {
  success: () => vi.spyOn(ElMessage, 'success').mockImplementation(() => {}),
  error: () => vi.spyOn(ElMessage, 'error').mockImplementation(() => {}),
  warning: () => vi.spyOn(ElMessage, 'warning').mockImplementation(() => {}),
  confirm: () => vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm'),
};

import AdminUsersView from '@/views/AdminUsersView.vue';

// ---- 测试数据 -------------------------------------------------------------
const rowBase = {
  id: 7,
  username: 'farmer_li',
  email: 'li@example.com',
  first_name: '李',
  last_name: '',
  role: 'USER',
  role_display: '普通用户',
  is_active: true,
  is_staff: false,
  is_superuser: false,
  is_expert: false,
  is_locked: false,
  is_guest: false,
  is_deleted: false,
  has_pending_deletion: false,
  deletion_days_left: 0,
  suspend_reason: '',
  suspended_until: null,
  failed_login_attempts: 0,
  locked_until: null,
  active_device_count: 2,
  admin_note: '',
  admin_tags: [],
  points: 12,
  post_count: 1,
  comment_count: 2,
  detection_count: 3,
  date_joined: '2026-01-01T00:00:00Z',
  last_login: '2026-12-01T00:00:00Z',
};

const EMPTY_ACTIVITY = {
  counts: {
    detections_total: 0, detections_7d: 0, detections_30d: 0,
    login_fail_7d: 0, login_locked_total: 0, feedback_pending: 0,
    posts: 0, comments: 0, reports_made: 0, reports_against: 0,
  },
  recent_events: [], recent_detections: [], recent_feedback: [], top_pests: [],
};

function mountView() {
  const router = createRouter({
    history: createWebHistory(),
    routes: [
      { path: '/admin/users', name: 'admin-users', component: { template: '<div />' } },
      { path: '/:pathMatch(.*)*', component: { template: '<div />' } },
    ],
  });
  const pinia = createPinia();
  setActivePinia(pinia);
  return mount(AdminUsersView, {
    global: { plugins: [ElementPlus, i18n, pinia, router] },
    attachTo: document.body,
  });
}

/** 收集 Vue 的运行时错误（这是本文件真正要断言的东西） */
function spyConsoleError() {
  return vi.spyOn(console, 'error').mockImplementation(() => {});
}

describe('用户管理：详情抽屉与弹窗的空状态', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.fetchAdminUsers.mockResolvedValue({ count: 1, results: [rowBase] });
    api.fetchAdminUser.mockResolvedValue({ ...rowBase });
    api.fetchUserActivity.mockResolvedValue(EMPTY_ACTIVITY);
    messageSpies.success();
    messageSpies.error();
    messageSpies.warning();
    messageSpies.confirm();
  });

  it('点「详情」时 detail 还是 null 也不应当抛错（线上事故回归）', async () => {
    const errorSpy = spyConsoleError();

    // 让详情接口一直不 resolve：这段时间 detail === null，正是出事的窗口
    let resolveDetail;
    api.fetchAdminUser.mockImplementation(() => new Promise((res) => { resolveDetail = res; }));

    const wrapper = mountView();
    await flushPromises();

    const detailButton = wrapper.findAll('button').find((btn) => btn.text().includes('详情'));
    expect(detailButton, '列表里应当有「详情」按钮').toBeTruthy();
    await detailButton.trigger('click');
    await flushPromises();

    // 加载中：footer 已经渲染，但 detail 仍为 null
    expect(wrapper.vm.$data?.detail ?? null).toBeNull();
    const runtimeErrors = errorSpy.mock.calls.filter(
      (args) => args.some((arg) => String(arg).includes('Cannot read properties of null')),
    );
    expect(runtimeErrors, `加载中不应有 null 引用错误：${JSON.stringify(runtimeErrors)}`).toEqual([]);

    // 加载完成：抽屉显示用户名，吊销按钮出现（该用户有 2 个设备）
    resolveDetail({ ...rowBase });
    await flushPromises();
    expect(wrapper.text()).toContain('farmer_li');

    errorSpy.mockRestore();
    wrapper.unmount();
  });

  it('设备数为 0 时不显示「吊销全部凭证」', async () => {
    api.fetchAdminUser.mockResolvedValue({ ...rowBase, active_device_count: 0 });
    const wrapper = mountView();
    await flushPromises();

    const detailButton = wrapper.findAll('button').find((btn) => btn.text().includes('详情'));
    await detailButton.trigger('click');
    await flushPromises();

    expect(wrapper.text()).not.toContain('吊销全部凭证');
    wrapper.unmount();
  });

  it('全部活动为 0 时抽屉折叠成"无活动"而不是 8 个 0', async () => {
    const wrapper = mountView();
    await flushPromises();
    const detailButton = wrapper.findAll('button').find((btn) => btn.text().includes('详情'));
    await detailButton.trigger('click');
    await flushPromises();

    expect(wrapper.text()).toMatch(/近期没有活动|No recent activity/);
    wrapper.unmount();
  });

  it('打开「更多」里的各弹窗不抛错', async () => {
    const errorSpy = spyConsoleError();
    const wrapper = mountView();
    await flushPromises();

    // 通过组件方法直接打开（菜单项是 teleport 到 body 的，点击定位不稳定）
    const vm = wrapper.vm;
    vm.openPoints(rowBase);
    await flushPromises();
    vm.openNotify(rowBase);
    await flushPromises();
    vm.$nextTick();

    const nullErrors = errorSpy.mock.calls.filter(
      (args) => args.some((arg) => String(arg).includes('Cannot read properties')),
    );
    expect(nullErrors).toEqual([]);

    errorSpy.mockRestore();
    wrapper.unmount();
  });
});
