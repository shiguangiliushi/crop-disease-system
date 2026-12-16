/**
 * 回归测试：登录身份的存储适配器（第 589 批重写）
 *
 * ## 真实故障（用户反馈）
 * 同一个浏览器里，A 标签页登录 admin，再开一个标签页登录 123456，**admin 掉线**。
 * Edge、联想浏览器都一样 —— 说明不是浏览器兼容问题，是凭证存储策略的问题。
 *
 * 根因链条：
 *   1. 旧实现把 token 也写进 localStorage 当"最近登录账号"镜像；
 *   2. 新标签页 sessionStorage 为空 → 从 localStorage 恢复 → **继承了 admin 的凭证**；
 *   3. 用户在那个标签页点「退出登录」→ 后端按 token 删除 → 删的是 **A 正在用的那张**；
 *   4. A 下一次请求 401 → 被踢回登录页。
 *
 * ## 现在的约定（本文件即契约）
 *   · 凭证（token/user）**只放 sessionStorage**，每标签页一份；
 *   · localStorage 只留"上次登录的账号名"，供登录框预填，**不含任何凭证**；
 *   · 老数据一次性迁移到第一个打开的标签页，迁移后 localStorage 里不再有凭证；
 *   · 退出登录只清当前标签页（服务端也只吊销这一张 token）。
 */
import { describe, it, expect, beforeEach } from 'vitest';
import {
  getIdentity,
  getToken,
  getStoredUser,
  saveIdentity,
  clearIdentity,
  patchStoredUser,
  getLastUsername,
  getDeviceId,
} from '@/utils/authStorage';

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe('身份存储：标签页之间不能互相顶掉（第 589 批契约）', () => {
  it('本标签页（sessionStorage）优先，不受 localStorage 残留污染', () => {
    // 另一个标签页可能留了足迹；本标签页登录的是普通用户
    localStorage.setItem('auth_token', 'ADMIN-TOKEN');
    localStorage.setItem('user', JSON.stringify({ username: 'admin' }));

    saveIdentity({ token: 'USER-TOKEN', user: { username: '123456' } });

    const identity = getIdentity();
    expect(identity.token).toBe('USER-TOKEN');
    expect(identity.user.username).toBe('123456');
    expect(identity.source).toBe('session');
  });

  it('新标签页不继承凭证（这正是 admin 被顶下线的根因）', () => {
    saveIdentity({ token: 'ADMIN-TOKEN', user: { username: 'admin' } });
    sessionStorage.clear(); // 模拟另开一个标签页

    const identity = getIdentity();
    expect(identity.token).toBeNull();
    expect(identity.user).toBeNull();
    // localStorage 里也不能残留凭证
    expect(localStorage.getItem('auth_token')).toBeNull();
    expect(localStorage.getItem('user')).toBeNull();
  });

  it('新标签页仍能拿到"上次登录的账号名"用于预填（不是凭证）', () => {
    saveIdentity({ token: 'ADMIN-TOKEN', user: { username: 'admin' } });
    sessionStorage.clear();

    expect(getLastUsername()).toBe('admin');
  });

  it('两个标签页各自登录不同账号，互不影响', () => {
    // 标签页 A：管理员
    saveIdentity({ token: 'TOKEN-A', user: { username: 'admin' } });
    const tabA = { token: getToken(), user: getStoredUser() };

    // 标签页 B：另开一个（sessionStorage 独立），登录 123456
    sessionStorage.clear();
    saveIdentity({ token: 'TOKEN-B', user: { username: '123456' } });
    expect(getToken()).toBe('TOKEN-B');

    // 回到 A：它的身份仍然是管理员
    sessionStorage.setItem('auth_token', tabA.token);
    sessionStorage.setItem('user', JSON.stringify(tabA.user));
    expect(getToken()).toBe('TOKEN-A');
    expect(getStoredUser().username).toBe('admin');
  });

  it('退出登录只清本标签页，另一个标签页仍保持登录', () => {
    saveIdentity({ token: 'TOKEN-A', user: { username: 'admin' } });
    clearIdentity();
    expect(getToken()).toBeNull();
    // 账号名保留（下次登录预填），但没有任何凭证
    expect(localStorage.getItem('auth_token')).toBeNull();
    expect(localStorage.getItem('auth_migrated')).toBe('1');
  });

  it('同一标签页内先登录 A 再登录 B，刷新后是 B', () => {
    saveIdentity({ token: 'TOK-A', user: { username: 'a' } });
    saveIdentity({ token: 'TOK-B', user: { username: 'b' } });
    expect(getToken()).toBe('TOK-B');
    expect(getStoredUser().username).toBe('b');
  });

  it('老版本遗留的 localStorage.token 只迁移一次，之后不再被新标签页继承', () => {
    localStorage.setItem('token', 'LEGACY-TOKEN');
    expect(getToken()).toBe('LEGACY-TOKEN');
    // 迁移后 localStorage 里不能还留着凭证
    expect(localStorage.getItem('token')).toBeNull();
    expect(localStorage.getItem('auth_migrated')).toBe('1');

    // 再开一个标签页：不应该再迁移一次
    sessionStorage.clear();
    expect(getToken()).toBeNull();
  });

  it('user 内容损坏时不应抛错（只当作用户资料缺失）', () => {
    saveIdentity({ token: 'TOK-1', user: { username: 'someone' } });
    sessionStorage.setItem('user', '{不是合法 JSON');
    const identity = getIdentity();
    expect(identity.token).toBe('TOK-1');
    expect(identity.user).toBeNull();
  });

  it('设备标识按标签页区分且稳定（后端据此轮换凭证）', () => {
    const first = getDeviceId();
    expect(first).toMatch(/^web#[a-z0-9]{4,12}$/);
    expect(getDeviceId()).toBe(first); // 同标签页内保持稳定

    // 新标签页拿到不同的 id → 后端不会把两个标签页当成同一台设备
    sessionStorage.clear();
    expect(getDeviceId()).not.toBe(first);
  });
});

describe('patchStoredUser：只更新本标签页的资料', () => {
  it('更新昵称/邮箱后，本标签页读到新值', () => {
    saveIdentity({ token: 'TOK-1', user: { id: 1, username: 'a', email: 'old@x.com' } });

    const merged = patchStoredUser({ email: 'new@x.com' });

    expect(merged.email).toBe('new@x.com');
    expect(getStoredUser().email).toBe('new@x.com');
  });

  it('未登录时不做任何写入', () => {
    expect(patchStoredUser({ email: 'x@y.com' })).toBeNull();
    expect(sessionStorage.getItem('user')).toBeNull();
  });
});
