/**
 * 系统助手页签的**回答渲染**契约（回归）
 *
 * ## 这条测试防的是什么
 *
 * 用户反馈"回答里为什么会有 `**`" —— 根因不是模型乱输出，而是这个页签把回答按
 * **纯文本**直接插值了（`<pre>{{ answer }}</pre>`），而模型写的是 Markdown。
 * 农户侧第 210 批就解决过：`utils/assistantText.js` 只解析加粗一种标记，
 * 片段走文本插值、标签写死在模板里，**不用 `v-html`**。
 *
 * 这条用例不渲染组件（组件依赖 Element Plus / i18n / fetch，挂载成本远大于收益），
 * 而是**直接读源码**钉住三件事：
 *
 *   1. 用的是共用解析器，而不是把 `answer` 直出；
 *   2. 模板里确实渲染了 `<strong>`（否则解析了也没用）；
 *   3. 没有 `v-html=` —— 模型输出是不可信输入，这条边界不能被"图省事"破掉。
 *
 * 与 `api/tests.py:AuditActionDeclaredTests` 同一种思路：**静态扫描**抓那种
 * "不报错、不崩、只是显示不对"的回归。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const HERE = dirname(fileURLToPath(import.meta.url));
const SOURCE = readFileSync(resolve(HERE, '../AdminOpsAssistantView.vue'), 'utf8');
const STORE = readFileSync(resolve(HERE, '../../stores/opsAssistant.js'), 'utf8');
const MESSAGES = readFileSync(resolve(HERE, '../../i18n/messages.js'), 'utf8');

describe('系统助手页签的回答渲染', () => {
  it('用共用的受控解析器，而不是把回答直出', () => {
    expect(SOURCE).toContain("from '@/utils/assistantText'");
    expect(SOURCE).toContain('parseAnswerBlocks');
    expect(SOURCE).toContain('toPlainText');
    // 直出（`{{ turn.answer }}`）会把 `**` 原样显示出来
    expect(SOURCE).not.toContain('{{ turn.answer }}');
  });

  it('渲染了 <strong>，且标签名写死在模板里', () => {
    expect(SOURCE).toMatch(/<strong v-if="segment\.bold">/);
  });

  it('没有 v-html=（模型输出是不可信输入）', () => {
    expect(SOURCE).not.toMatch(/v-html\s*=/);
  });
});

describe('系统助手：命令行按代码渲染（第 631 批）', () => {
  it('围栏代码块 / 行内代码都走受控解析，标签写死在模板里', () => {
    expect(SOURCE).toContain('parseAnswerBlocks');
    expect(SOURCE).toContain("block.type === 'code'");
    expect(SOURCE).toMatch(/<pre class="ops-code"><code>\{\{ block\.code \}\}<\/code><\/pre>/);
    expect(SOURCE).toMatch(/<code v-else-if="segment\.code" class="ops-inline-code">/);
    expect(SOURCE).not.toMatch(/v-html\s*=/);
  });

  it('代码块有单独「复制命令」按钮，只复制代码、不带 ``` 围栏', () => {
    expect(SOURCE).toContain('@click="copyCode(block.code)"');
    expect(SOURCE).toContain("t('opsAssistant.copyCode')");
    expect(SOURCE).toContain("navigator.clipboard.writeText(String(code || ''))");
  });

  it('整条复制走 toPlainText：去掉围栏/反引号/**，命令与缩进保留', () => {
    expect(SOURCE).toContain('navigator.clipboard.writeText(toPlainText(String(turn.answer || \'\')))');
    expect(SOURCE).not.toContain('navigator.clipboard.writeText(String(turn.answer');
  });
});

describe('系统助手：token 用量面板（第 645 批）', () => {
  it('看板展示 token 合计/输入/输出/有模型用量轮次，以及口径说明', () => {
    expect(SOURCE).toContain('class="ops-tokens"');
    expect(SOURCE).toContain("t('opsAssistant.statsTokensTitle')");
    expect(SOURCE).toContain('num(tokenTotal)');
    expect(SOURCE).toContain('num(stats.totals.tokens.prompt)');
    expect(SOURCE).toContain('num(stats.totals.tokens.completion)');
    expect(SOURCE).toContain("t('opsAssistant.statsTokensCoverage'");
    expect(SOURCE).toContain('stats.totals.tokens.coverage_rate');
    expect(SOURCE).toContain("t('opsAssistant.statsTokensNote')");
    // 合计优先用后端 total；老接口只有 prompt/completion 时兜底相加
    expect(SOURCE).toContain('Number(tk.total ?? ((tk.prompt || 0) + (tk.completion || 0)))');
  });

  it('口径明确：仅模型调用、不含金额；写操作规划/Agent 已汇总；中英成对', () => {
    for (const key of [
      'statsTokensTitle', 'statsTokensTotal', 'statsTokensPrompt',
      'statsTokensCompletion', 'statsTokensCoverage', 'statsTokensNote',
    ]) {
      expect(MESSAGES.match(new RegExp(`\\b${key}:`, 'g'))?.length).toBeGreaterThanOrEqual(2);
    }
    expect(MESSAGES).toContain("statsTokensTitle: '模型 token 用量（仅模型调用，不含金额）'");
    expect(MESSAGES).toContain("statsTokensTitle: 'Model token usage (model calls only; no cost)'");
    expect(MESSAGES).toContain('写操作规划与 Agent 多轮调用已汇总；不换算金额。');
    expect(MESSAGES).toContain('Write-action planning and multi-step agent calls are included. No monetary estimate.');
  });
});

describe('系统助手页签的对话状态', () => {
  it('状态放在 store，不放组件的 ref（切页签会卸载组件）', () => {
    // Hub 是 `<component :is="tab.panel" v-if="activeTab === tab.name" />` ——
    // 切到别的页签就卸载。状态留在组件里，用户切走再回来内容就没了（第 414 批实测）。
    expect(SOURCE).toContain("from '@/stores/opsAssistant'");
    expect(SOURCE).toContain('useOpsAssistantStore');
    expect(SOURCE).not.toMatch(/const turns = ref\(/);
  });

  it('把界面语言带进请求（切英文后新问的问题才是英文）', () => {
    expect(SOURCE).toMatch(/opsStore\.ask\(text, \{ lang:/);
  });
});

describe('不可逆写的二次确认（第 426 批）', () => {
  // 静态扫描，理由同上：接口可用但**页面上没有调用点**，等于没做（第 425 批就是这样）。
  it('页面上确实有确认 / 取消两个按钮，且都挂到 store.confirm', () => {
    expect(SOURCE).toContain("v-if=\"turn.pending\"");
    expect(SOURCE).toMatch(/@click="decide\(turn, 'confirm'\)"/);
    expect(SOURCE).toMatch(/@click="decide\(turn, 'cancel'\)"/);
    expect(SOURCE).toContain('opsStore.confirm(turn, decision)');
    expect(STORE).toContain('confirmOpsAction');
  });

  it('发给后端的只有 confirm / cancel，不是自然语言', () => {
    // 让模型判断"这句话算不算确认"= 模型可以确认自己刚提的议，是二次确认要防的那件事
    expect(SOURCE).not.toMatch(/confirmOpsAction\(/);      // 组件不直接发请求，统一走 store
    // 第 428 批起对话卡与待确认队列共用 `confirmToken`，只发 token + 两个词之一
    expect(STORE).toMatch(/confirmOpsAction\(\{ token, decision \}\)/);
    expect(STORE).not.toMatch(/confirmOpsAction\(\{ token: .*decision: .*words/);
  });

  it('决定之后按钮消失（凭据一次性）', () => {
    // `!turn.pendingResult` 才渲染按钮 —— 留着它只会让人重复点、再看到"已经处理过了"
    expect(SOURCE).toContain('v-if="!turn.pendingResult"');
    expect(STORE).toMatch(/turn\.token = ''/);
  });
});

describe('待确认队列（第 428 批）', () => {
  // 第 426 批的按钮只长在"提议它的那条对话"里，刷新页面就没了 ——
  // 这一块读服务端的 `OpsPendingWrite`，是那个缺口的补丁。
  it('页面上有队列区块，且确认/取消都走 store', () => {
    expect(SOURCE).toContain('opsStore.openPending');
    expect(SOURCE).toContain("t('opsAssistant.pendingTitle'");
    expect(SOURCE).toMatch(/@click="decideRow\(row, 'confirm'\)"/);
    expect(SOURCE).toMatch(/@click="decideRow\(row, 'cancel'\)"/);
    expect(SOURCE).toContain('opsStore.confirmToken(row.token, decision)');
  });

  it('进页面就取队列（刷新后靠它找回凭据）', () => {
    expect(SOURCE).toContain('opsStore.loadPending()');
    expect(STORE).toContain('fetchOpsPending');
    expect(STORE).toContain('openPending');
  });

  it('观测卡片显示待确认数（接口第 427 批就有，界面第 428 批才有）', () => {
    expect(SOURCE).toContain('stats.totals.pending_confirmations');
    expect(SOURCE).toContain("t('opsAssistant.statsPending')");
  });
});

describe('系统助手：压缩与降级原因（第 555 批）', () => {
  it('上下文被压缩时要显式告诉用户', () => {
    // 后端的 `done.compacted` 落到 turn 上，模板据此提示"模型看到的是摘要"
    expect(STORE).toContain('compacted');
    expect(SOURCE).toContain('turn.compacted');
    expect(SOURCE).toContain('opsAssistant.compactedHint');
  });

  it('降级原因说人话，机器码只留在 title 里', () => {
    expect(SOURCE).toMatch(/degradeText\(turn\.degrade_reason\)/);
    // 旧写法直接把机器码拼进正文（`· llm_error`），对管理员没有帮助
    expect(SOURCE).not.toMatch(/` · \$\{turn\.degrade_reason\}`/);
    // 机器码仍保留在 title 上（排查时需要）
    expect(SOURCE).toMatch(/:title="turn\.degrade_reason/);
  });
});

describe('系统助手：技术细节收进「诊断详情」（第 630 批）', () => {
  const MESSAGES = readFileSync(resolve(HERE, '../../i18n/messages.js'), 'utf8');

  it('主界面不再直接摆 intent / 工具耗时（旧 .ops-meta 已移除）', () => {
    expect(SOURCE).not.toContain('class="ops-meta"');
    // 旧版把 intent 作为标签直接挂在回答下方；现在只应有一处（诊断详情里）
    expect((SOURCE.match(/\{\{ turn\.intent \}\}/g) || []).length).toBe(1);
  });

  it('intent 与工具标签只出现在「诊断详情」折叠区内', () => {
    const diag = SOURCE.indexOf("t('opsAssistant.diagnosticsLabel')");
    expect(diag).toBeGreaterThan(0);
    // 诊断详情标题必须在 intent / 工具标签之前（同一折叠区里）
    expect(SOURCE.indexOf('turn.intent')).toBeGreaterThan(diag);
    expect(SOURCE.indexOf('tool.name')).toBeGreaterThan(diag);
    expect(SOURCE).toContain('hasDiagnostics(turn)');
  });

  it('证据摘要保留为独立折叠区，诊断详情是另一个折叠区', () => {
    expect(SOURCE).toContain("t('opsAssistant.evidenceLabel')");
    expect(SOURCE).toContain('class="ops-evidence"');
    expect(SOURCE).toContain('class="ops-diagnostics"');
    expect(SOURCE.indexOf('class="ops-evidence"')).toBeLessThan(SOURCE.indexOf('class="ops-diagnostics"'));
  });

  it('页面能力说明与真实边界一致：能查用户/反馈概览，不能停用账号', () => {
    expect(MESSAGES).toContain('用户概览');
    expect(MESSAGES).toContain('反馈概览');
    expect(MESSAGES).toContain('停用/改用户账号');
    expect(MESSAGES).toContain('user overview');
    expect(MESSAGES).toContain('feedback overview');
  });

  it('示例里有"用户数 / 反馈待处理"这类原先查不了的问题', () => {
    expect(MESSAGES).toContain("example2: '现在有多少个用户？'");
    expect(MESSAGES).toContain("example5: '待处理的反馈有多少条？'");
  });
});

describe('系统助手：回答后的「下一步」按钮（第 634 批）', () => {
  const API = readFileSync(resolve(HERE, '../../api/opsAssistant.js'), 'utf8');

  it('用 router 跳转，且只允许站内 /admin/ 路径（防开放重定向）', () => {
    expect(SOURCE).toContain("import { useRoute, useRouter } from 'vue-router'");
    expect(SOURCE).toContain('const router = useRouter()');
    expect(SOURCE).toContain('@click="openLink(link, turn)"');
    expect(SOURCE).toContain('router.push(to)');
    expect(SOURCE).toContain("to.startsWith('/admin/')");
    expect(SOURCE).toContain("to.includes('..')");
    expect(SOURCE).not.toMatch(/window\.location|location\.href/);
  });

  it('模板渲染 turn.links 的 label，流式未结束时不显示', () => {
    expect(SOURCE).toMatch(/v-if="!turn\.streaming && \(turn\.links \|\| \[\]\)\.length"/);
    expect(SOURCE).toContain('{{ link.label }}');
    expect(SOURCE).toContain('class="ops-links"');
  });

  it('store 的 turn 初始字段与 SSE 客户端都显式带 links（不静默丢新字段）', () => {
    expect(STORE).toContain('links: []');
    expect(API).toContain('links: []');
    expect(API).toContain('result.links = Array.isArray(data.links)');
  });
});

describe('系统助手：?q= 深链预填 / 自动诊断 + 点击观测（第 635 批）', () => {
  const API = readFileSync(resolve(HERE, '../../api/opsAssistant.js'), 'utf8');
  const MESSAGES = readFileSync(resolve(HERE, '../../i18n/messages.js'), 'utf8');

  it('读取 route.query.q；只有 autorun=1 才自动提问；消费后清掉 q（保留 tab 等其他参数）', () => {
    expect(SOURCE).toContain('const route = useRoute()');
    expect(SOURCE).toContain("queryText('q')");
    expect(SOURCE).toContain("queryText('autorun') === '1'");
    expect(SOURCE).toContain('question.value = q.slice(0, 480)');
    expect(SOURCE).toContain('delete nextQuery.q');
    expect(SOURCE).toContain('delete nextQuery.autorun');
    expect(SOURCE).toContain('await router.replace({ query: nextQuery })');
    expect(SOURCE).toContain("if (q && auto && !opsStore.loading) await submit(source || 'deep_link')");
    expect(SOURCE).toContain('watch([() => route.query.q, () => route.query.autorun, () => route.query.source]');
  });

  it('点击"下一步"先记观测（不阻塞跳转；失败静默）', () => {
    expect(SOURCE).toContain('trackOpsLinkClick({ turnId: turn.turn_id');
    expect(SOURCE).toContain('.catch(() => {})');
    expect(API).toContain('/admin/assistant/ops/links/click/');
    expect(API).toContain('export async function trackOpsLinkClick');
    expect(API).toContain('body: JSON.stringify({ turn_id: turnId, key, to })');
  });

  it('观测区展示结果指标：可逆写/撤销、下一步点击、重复提问、待确认写', () => {
    expect(SOURCE).toContain('stats.outcomes');
    expect(SOURCE).toContain("t('opsAssistant.statsOutcomes')");
    expect(SOURCE).toContain("t('opsAssistant.statsLinkClicks'");
    expect(SOURCE).toContain('stats.outcomes.link_clicks?.turns_clicked');
    expect(SOURCE).toContain('stats.outcomes.repeat_rate');
    expect(MESSAGES).toContain('办结与流转');
    expect(MESSAGES).toContain('Outcomes (did the task get done?)');
    expect(MESSAGES).toContain('下一步点击');
    expect(MESSAGES).toContain('Next-step clicks');
  });
});

describe('系统助手：入口来源 + 动态待办建议（第 636 批）', () => {
  const API = readFileSync(resolve(HERE, '../../api/opsAssistant.js'), 'utf8');
  const MESSAGES = readFileSync(resolve(HERE, '../../i18n/messages.js'), 'utf8');

  it('全局/反馈/告警/示例/手输各有 source，随 ask 提交（只用于观测）', () => {
    expect(SOURCE).toContain("const DEEP_LINK_SOURCES = ['global_entry', 'feedback_row', 'alert_email']");
    expect(SOURCE).toContain('delete nextQuery.source');
    expect(SOURCE).toContain('await opsStore.ask(text, { lang: answerLang.value, source: origin })');
    expect(SOURCE).toContain("submit('suggestion')");
    expect(STORE).toContain('source = \'\'');
    expect(API).toContain('body: JSON.stringify({ question, history, lang, source })');
    // 模板必须显式 submit()：写成 @click="submit" 会把 MouseEvent/KeyboardEvent 当 source 传进去
    // （线上实测：global_entry/typed 全变成空 → by_source 只有 unknown/suggestion）。
    expect(SOURCE).toContain('@click="submit()"');
    expect(SOURCE).toContain('@keydown.ctrl.enter.prevent="submit()"');
    expect(SOURCE).not.toContain('@click="submit"');
    expect(SOURCE).not.toContain('@keydown.ctrl.enter.prevent="submit"');
  });

  it('示例来自 stats.suggestions（当下真实待办）；没有时退回固定 5 句', () => {
    expect(SOURCE).toContain('stats.value.suggestions');
    expect(SOURCE).toContain('dynamic.length');
    expect(SOURCE).toContain("t('opsAssistant.example1')");
  });

  it('观测区展示入口来源分布', () => {
    expect(SOURCE).toContain('stats.by_source');
    expect(SOURCE).toContain("t('opsAssistant.statsSources')");
    expect(MESSAGES).toContain("statsSources: '入口来源'");
    expect(MESSAGES).toContain("statsSources: 'Entry sources'");
  });
});
