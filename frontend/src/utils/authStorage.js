/**
 * 登录身份的存储适配器
 *
 * ── 要解决的问题（第 589 批重写）──
 * 浏览器里 **localStorage 按「源」共享**：同一站点所有标签页共用一份数据。
 * 第 500 批曾把 token 同时写进 localStorage 当"最近登录账号"的镜像，
 * 于是又冒出新的坑 —— **新标签页会"继承"上一个账号的凭证**：
 *
 *   标签页 A 登录管理员 → localStorage = 管理员 token
 *   新开标签页 B（sessionStorage 是空的）→ 从 localStorage 恢复 → B 也是管理员
 *   用户想登另一个账号，只能在 B 里点「退出登录」→ 后端按 token 删除
 *   → **删掉的正是 A 正在用的那张** → A 立刻掉线、下一次请求 401。
 *
 * 这正是用户反馈的现象（"同一个浏览器里登录 admin，再开一个网页登 123456，
 * admin 就被退出来了"，Edge / 联想浏览器都一样）。
 *
 * ── 现在的规则 ──
 *   1. **身份（token + user）只放 sessionStorage**：每标签页各一份、互不影响；
 *   2. localStorage 只留"上次登录的账号名"（`last_username`），用于登录框预填，
 *      **不存任何凭证** —— 没有凭证就不会被别的标签页继承或删除；
 *   3. 兼容迁移：老的 localStorage 里有 token 时，**只迁移一次**到当前标签页
 *      （用 `auth_migrated` 标记），迁移后立刻从 localStorage 删掉凭证；
 *   4. 退出登录只清当前标签页的 sessionStorage（服务端只吊销这张 token）。
 *
 * 代价：新开标签页需要重新登录一次。这是"同一浏览器两个账号"必须付的代价 ——
 * 凭证若能跨标签页共享，就一定会被共享着删掉。账号名预填把这一步的摩擦降到最低。
 */

export const TOKEN_KEY = 'auth_token';   // 与旧版本一致，勿随意改名
export const USER_KEY = 'user';
export const LEGACY_TOKEN_KEY = 'token'; // 历史遗留键，仅做只读兼容
export const LAST_USERNAME_KEY = 'last_username';   // 只存账号名，供登录框预填
export const MIGRATED_KEY = 'auth_migrated';        // 老 localStorage 凭证是否已迁移
export const TAB_ID_KEY = 'auth_tab_id';            // 本标签页的随机 id（sessionStorage）

/** 取存储对象；隐私模式/被禁用时访问本身就会抛错，这里统一兜住 */
function sessionStore() {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

function localStore() {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function read(store, key) {
  if (!store) return null;
  try {
    return store.getItem(key);
  } catch {
    return null;
  }
}

function write(store, key, value) {
  if (!store) return;
  try {
    if (value === null || value === undefined) {
      store.removeItem(key);
    } else {
      store.setItem(key, value);
    }
  } catch {
    /* 存储满/被禁用时忽略，内存态仍然可用 */
  }
}

function parseUser(raw) {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch {
    return null;
  }
}

/**
 * 读取当前身份
 * @returns {{token: string|null, user: object|null, source: 'session'|'local'|null}}
 *          source 表示这份身份是从哪个存储读到的（便于排查问题）
 */
export function getIdentity() {
  const session = sessionStore();
  const local = localStore();
  if (!session) return { token: null, user: null, source: null };

  migrateLegacyIdentity(session, local);

  const token = read(session, TOKEN_KEY) || read(session, LEGACY_TOKEN_KEY);
  if (!token) return { token: null, user: null, source: null };

  const user = parseUser(read(session, USER_KEY));
  return { token, user, source: 'session' };
}

/**
 * 一次性迁移（第 589 批）
 *
 * 旧版本把 token 写进 localStorage。升级后**只在第一个打开的标签页**迁移，
 * 并立刻从 localStorage 删除凭证 —— 否则后面每个新标签页都会"继承"这份身份，
 * 又回到"退出一个全掉线"的老问题。
 */
function migrateLegacyIdentity(session, local) {
  if (!local) return;
  if (read(local, MIGRATED_KEY) === '1') return;

  const legacyToken = read(local, TOKEN_KEY) || read(local, LEGACY_TOKEN_KEY);
  if (legacyToken && !read(session, TOKEN_KEY)) {
    write(session, TOKEN_KEY, legacyToken);
    const legacyUser = read(local, USER_KEY);
    if (legacyUser) write(session, USER_KEY, legacyUser);
    // 账号名留作登录框预填
    const parsed = parseUser(legacyUser);
    if (parsed && parsed.username) write(local, LAST_USERNAME_KEY, parsed.username);
  }

  write(local, TOKEN_KEY, null);
  write(local, USER_KEY, null);
  write(local, LEGACY_TOKEN_KEY, null);
  write(local, MIGRATED_KEY, '1');
}

/** 只取 token（多数调用点只需要它） */
export function getToken() {
  return getIdentity().token;
}

/** 只取 user 对象 */
export function getStoredUser() {
  return getIdentity().user;
}

/**
 * 保存身份：sessionStorage 为主，localStorage 作为"最近登录账号"的镜像
 * @param {{token: string|null, user: object|null}} identity
 */
export function saveIdentity({ token = null, user = null } = {}) {
  const session = sessionStore();
  write(session, TOKEN_KEY, token);
  write(session, USER_KEY, user ? JSON.stringify(user) : null);

  // localStorage 只留"上次登录的账号名"——无凭证，所以不会被别的标签页继承或删除
  const local = localStore();
  if (user && user.username) write(local, LAST_USERNAME_KEY, user.username);
  write(local, TOKEN_KEY, null);
  write(local, USER_KEY, null);
  write(local, MIGRATED_KEY, '1');
}

/** 上次登录的账号名（登录框预填用；不是凭证） */
export function getLastUsername() {
  return read(localStore(), LAST_USERNAME_KEY) || '';
}

/**
 * 本标签页的设备标识（第 589 批）
 *
 * 后端按 `(用户, 设备)` 轮换凭证。若所有标签页都报 `web`，同一账号在两个标签页
 * 各自登录会互相作废旧凭证；带上标签页 id 后互不影响。
 * 形如 `web#a1b2c3d4`（后端 `normalize_device` 认这个格式，≤20 字符）。
 */
export function getDeviceId() {
  const session = sessionStore();
  if (!session) return 'web';
  let tabId = read(session, TAB_ID_KEY);
  if (!tabId) {
    tabId = Math.random().toString(36).slice(2, 10).padEnd(8, '0');
    write(session, TAB_ID_KEY, tabId);
  }
  return `web#${tabId}`;
}

/** 清除身份（两个存储都清） */
export function clearIdentity() {
  const session = sessionStore();
  [TOKEN_KEY, USER_KEY, LEGACY_TOKEN_KEY].forEach((key) => write(session, key, null));

  // 保留 last_username（下次登录预填），但绝不能留下任何凭证
  const local = localStore();
  write(local, TOKEN_KEY, null);
  write(local, USER_KEY, null);
  write(local, LEGACY_TOKEN_KEY, null);
}

/**
 * 局部更新已保存的 user（例如用户改了昵称/邮箱）
 * 两个存储都更新，避免刷新或新标签页读到旧资料。
 * @returns {object|null} 合并后的 user；未登录时返回 null
 */
export function patchStoredUser(partial = {}) {
  const { token, user } = getIdentity();
  if (!token) return null;

  const merged = { ...user, ...partial };
  write(sessionStore(), USER_KEY, JSON.stringify(merged));
  return merged;
}
