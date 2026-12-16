/**
 * 管理端全局搜索（第 576 批）
 *
 * `GET /api/admin/search/?q=` → `{q, groups:[{key,label,items,more_url}], total}`
 *
 * ⚠️ 结果已由后端按调用者权限裁剪（没 USER_ADMIN 就搜不到用户）。
 * 前端不要再"多拿一点再过滤" —— 那等于把数据发给了没权限的人。
 */
import http from './http';

export function searchAdmin(keyword) {
  return http
    .get('/admin/search/', { params: { q: keyword } })
    .then((res) => res.data);
}
