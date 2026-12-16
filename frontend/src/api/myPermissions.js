/**
 * 我的权限自查接口（第 575 批）
 *
 * `GET /api/admin/my-permissions/` → 当前账号的能力、内容模块、
 * 以及每个管理页"能不能进 + 为什么不能"。
 */
import http from './http';

export function fetchMyPermissions() {
  return http.get('/admin/my-permissions/').then((res) => res.data);
}
