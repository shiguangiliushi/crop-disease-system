/**
 * 运维待办聚合接口（第 574 批）
 *
 * `GET /api/admin/todo/` → `{total, items:[{key,label,count,severity,url,hint}]}`
 *
 * 后端按**模块授权**过滤条目：编辑员只看到自己模块里的待办，运维类只给全权管理员。
 * 所以前端不需要再判权限 —— 拿到的就是能点的。
 */
import http from './http';

export function fetchAdminTodo() {
  return http.get('/admin/todo/').then((res) => res.data);
}
