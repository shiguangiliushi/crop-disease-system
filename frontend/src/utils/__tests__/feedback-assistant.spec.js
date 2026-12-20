/**
 * 第 635 批：反馈卡「问助手」预填问题。
 * 关键是"带明确 ID 的完整问句"——写操作仍要求目标来自原话；且不能自动提交。
 */
import { describe, expect, it } from 'vitest';
import { feedbackAssistantQuestion, feedbackAssistantRoute } from '../feedbackAssistant';

describe('feedbackAssistantTest（反馈行「问助手」预填）', () => {
  it('待处理 / 处理中：预填"把反馈 #ID 标为已处理"', () => {
    expect(feedbackAssistantQuestion({ id: 34, status: 'pending' })).toBe('把反馈 #34 标为已处理');
    expect(feedbackAssistantQuestion({ id: 7, status: 'processing' })).toBe('把反馈 #7 标为已处理');
  });

  it('已处理：预填"回复 #ID："，不重复标记', () => {
    expect(feedbackAssistantQuestion({ id: 34, status: 'resolved' })).toBe('回复 #34：');
  });

  it('没有合法 id 时不造 #undefined', () => {
    expect(feedbackAssistantQuestion({})).toBe('');
    expect(feedbackAssistantQuestion({ id: 0, status: 'pending' })).toBe('');
    expect(feedbackAssistantQuestion({ id: 'abc', status: 'pending' })).toBe('');
    expect(feedbackAssistantQuestion(null)).toBe('');
    expect(feedbackAssistantRoute({ id: null })).toBeNull();
  });

  it('路由带 tab=assistant + q + source=feedback_row；不带 autorun（只预填，等管理员点提问）', () => {
    const route = feedbackAssistantRoute({ id: 34, status: 'pending' });
    expect(route).toEqual({
      path: '/admin/health',
      query: { tab: 'assistant', q: '把反馈 #34 标为已处理', source: 'feedback_row' },
    });
    expect(route.query.autorun).toBeUndefined();
  });
});
