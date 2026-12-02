/**
 * 认证事件（注册 / 登录 / 锁定）查询接口（第 511 批）
 *
 * 对应后端 `GET /api/admin/auth-events/`（USER_ADMIN 能力，**只读**）。
 * 之所以只读、且前端也不做任何"清空"按钮：审计日志能改就失去证明力，
 * 备案安全评估要的正是"不可篡改的留存"。
 */
import http from './http';

/**
 * 查询认证事件
 * @param {object} params
 *   `event`      事件类型（register / login_ok / login_fail / login_locked /
 *                password_change / password_reset）
 *   `search`     账号名包含
 *   `date_from`  `YYYY-MM-DD`
 *   `date_to`    `YYYY-MM-DD`
 *   `page`       页码（1 起）
 *   `page_size`  每页条数（后端上限 200）
 * @returns {Promise<{count:number,total_pages:number,current_page:number,results:Array}>}
 */
export function fetchAuthEvents(params = {}) {
  return http.get('/admin/auth-events/', { params }).then((res) => res.data);
}

/**
 * 导出认证事件 CSV（与列表**同口径**的筛选参数）
 *
 * 为什么不用 `<a href>` 直接下载：接口要 `Authorization: Token` 头，
 * 浏览器直接打开链接带不上 token，会 401。所以走 axios 取 blob 再触发下载。
 *
 * @param {object} params 同 `fetchAuthEvents`（event / search / date_from / date_to）
 * @returns {Promise<Blob>}
 */
export function exportAuthEvents(params = {}) {
  return http
    .get('/admin/auth-events/export/', { params, responseType: 'blob' })
    .then((res) => res.data);
}
