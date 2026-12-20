/**
 * 第 635 批：管理端反馈卡「问助手」的预填问题（只预填，不自动发送）。
 *
 * 为什么要把 ID 写进问题里：系统助手的写操作有一条不能破的安全约束 ——
 * **目标必须来自管理员本轮的原话**（不能让模型从历史/页面状态里自己挑一条）。
 * 所以不做"把这条标为已处理"这种指代，而是由反馈卡把 `#34` 明确带进问题；
 * 管理员在输入框里能看到并修改，点「提问」后才真正执行（仍是可逆写 + 撤销 + 审计）。
 *
 * 语气与动作：
 *   · 待处理 / 处理中 → `把反馈 #34 标为已处理`（最常见的下一条动作）；
 *   · 已处理 → `回复 #34：`（让管理员补回复内容，而不是重复标记）。
 */

/**
 * @param {{id?: number, status?: string}} item 反馈行
 * @returns {string} 预填问题；没有合法 id 时返回空串（不硬造 #undefined）
 */
export function feedbackAssistantQuestion(item) {
  const id = Number(item && item.id);
  if (!Number.isInteger(id) || id <= 0) return '';
  if (item.status === 'resolved') return `回复 #${id}：`;
  return `把反馈 #${id} 标为已处理`;
}

/**
 * @param {{id?: number, status?: string}} item 反馈行
 * @returns {{path: string, query: {tab: string, q: string, source: string}}|null}
 *   跳到系统助手页的地址；不带 `autorun`，所以只预填、等管理员确认后再提问；
 *   `source=feedback_row` 用于入口来源观测（第 636 批）。
 */
export function feedbackAssistantRoute(item) {
  const q = feedbackAssistantQuestion(item);
  if (!q) return null;
  return { path: '/admin/health', query: { tab: 'assistant', q, source: 'feedback_row' } };
}
