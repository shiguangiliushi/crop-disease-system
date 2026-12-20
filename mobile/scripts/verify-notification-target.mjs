/**
 * 第 637 批：通知点击落点回归（纯函数，无依赖）。
 * 重点：反馈回复通知（后端 url=/feedback）在移动端要落到 /feedback/mine，不能落到提交反馈表单；
 * 已关闭的论坛/新闻/咨询通知不跳错页；外链不跳。
 */
import assert from 'node:assert/strict';
import { notificationTarget } from '../src/utils/notificationTarget.js';

assert.equal(notificationTarget({ type: 'feedback', url: '/feedback' }), '/feedback/mine');
assert.equal(notificationTarget({ type: 'system', url: '/feedback' }), '/feedback/mine');
assert.equal(notificationTarget({ type: 'system', url: '/forum/post/12' }), '');
assert.equal(notificationTarget({ type: 'system', url: '/news/3' }), '');
assert.equal(notificationTarget({ type: 'system', url: '/consult' }), '');
assert.equal(notificationTarget({ type: 'system', url: 'https://evil.example/x' }), '');
assert.equal(notificationTarget({ type: 'system', url: '//evil.example/x' }), '');
assert.equal(notificationTarget({ type: 'system', url: '/notifications' }), '/notifications');
assert.equal(notificationTarget(null), '');

console.log('✅ notificationTarget: feedback -> /feedback/mine; hidden sections/external links ignored');
