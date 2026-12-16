/**
 * 识别质量指标 API（第 562 批）
 *
 * 后端 `/api/admin/quality-metrics/?weeks=N` 早就存在（第 452/455 批，
 * `api/quality.py` 计算），但**一直没有前端页面** —— 于是"模型效果有没有变好"
 * 这件事只能在命令行里看。这个文件是补上的那一环。
 */
import http from './http';

/**
 * 取周维度的识别质量指标。
 *
 * @param {number} weeks 回看多少周（后端默认 8，最大由后端裁剪）
 * @returns {Promise<object>} `{weeks: [...], totals: {...}, notes: [...]}`
 */
export function fetchQualityMetrics(weeks = 8) {
  return http
    .get('/admin/quality-metrics/', { params: { weeks } })
    .then((res) => res.data);
}
