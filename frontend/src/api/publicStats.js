/**
 * 公开统计（第 580 批）
 *
 * `GET /api/public/stats/` → 病害词条数 / 覆盖作物数 / 检测类别数 / 分类类别数。
 *
 * 这些数字以前是**手写在文案里**的（"38 种常见作物病害"），词条增删后不会跟着变；
 * 现在统一从这里取，页面上写的每一个数字都能在接口里核对。
 */
import http from './http';

export function fetchPublicStats() {
  return http.get('/public/stats/').then((res) => res.data);
}
