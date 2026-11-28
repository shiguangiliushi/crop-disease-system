/**
 * 管理端「助手质量看板」（第 228 批）
 *
 * 后端把一个时间窗内的落库记录聚合成一页 JSON（见 `api/views_assistant_admin.py`）。
 * 这里只做展示 —— 不在前端算任何比率，口径只留一份在后端。
 */
import http from './http';

/**
 * 取助手质量统计
 *
 * @param {number} days 时间窗（1~90；后端会夹紧）
 * @returns {Promise<object>} `{range, totals, languages, trend, gaps, top_sources}`
 */
export function fetchAssistantStats(days = 14) {
  return http.get('/admin/assistant/stats/', { params: { days } }).then((res) => res.data);
}

export default { fetchAssistantStats, fetchAssistantTurns, fetchAssistantTurn, submitTurnFeedback };
/**
 * 最近问答列表（第 458 批）
 *
 * 数据来自 `OpsAssistantTurn`（一直在落库，只是此前没有界面读）。
 * 列表只给摘要；要看"这轮调了哪些工具、成不成、多久"用 `fetchAssistantTurn`。
 *
 * @param {{days?: number, degraded?: number|string, failed?: number|string,
 *          page?: number, page_size?: number}} params
 */
export function fetchAssistantTurns(params = {}) {
  return http.get('/admin/assistant/turns/', { params }).then((res) => res.data);
}

/** 单轮明细：含 `tool_calls` 全量与 `usage`（第 458 批） */
export function fetchAssistantTurn(turnId) {
  return http.get(`/admin/assistant/turns/${turnId}/`).then((res) => res.data);
}
/**
 * 给一轮问答打"有用 / 没用"（第 460 批）
 *
 * 农户侧助手早就有 verdict，运维助手没有 —— 于是"哪类问题答得不好"只能靠降级率猜。
 * @param {number} turnId
 * @param {'helpful'|'useless'} verdict
 * @param {string} [note]
 */
export function submitTurnFeedback(turnId, verdict, note = '') {
  return http.post(`/admin/assistant/turns/${turnId}/feedback/`, { verdict, note })
    .then((res) => res.data);
}
