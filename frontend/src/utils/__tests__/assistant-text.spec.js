/**
 * 助手回答排版解析的单测（第 210 批）
 *
 * 为什么值得单独测：
 *   ① 它接的是**外部大模型的输出**，是不可信内容 —— 这层是"不引入 HTML 注入面"的边界，
 *      被改坏就等于把 `v-html` 那条路重新打开；
 *   ② 它是**正则改写**，最容易出的问题不是崩溃而是**误伤**
 *      （把 `*` 项目符号当加粗、把未闭合的 `**` 吃掉、把公式里的星号改坏）；
 *   ③ 用户是**看到星号**才反馈的，所以"未闭合时原样保留"必须钉死 ——
 *      流式输出中途每一帧都可能处于未闭合状态。
 */
import { describe, expect, it } from 'vitest';

import {
  parseAnswerBlocks, parseAnswerLines, parseAnswerParagraphs, parseInlineBold, toPlainText,
} from '../assistantText';

describe('parseInlineBold', () => {
  it('把成对的 **加粗** 拆成加粗片段', () => {
    expect(parseInlineBold('**苹果黑星病** —— 叶面放射状霉点')).toEqual([
      { bold: true, text: '苹果黑星病' },
      { bold: false, text: ' —— 叶面放射状霉点' },
    ]);
  });

  it('一行里多个加粗都能拆出来', () => {
    expect(parseInlineBold('**病名** 用 **15%三唑酮** 防治')).toEqual([
      { bold: true, text: '病名' },
      { bold: false, text: ' 用 ' },
      { bold: true, text: '15%三唑酮' },
      { bold: false, text: ' 防治' },
    ]);
  });

  it('⚠️ 未闭合的 ** 原样保留（流式输出中途的每一帧都可能是这样）', () => {
    // 关键：不能把 "**苹果" 里的星号吃掉，否则星号会忽隐忽现
    expect(parseInlineBold('**苹果')).toEqual([{ bold: false, text: '**苹果' }]);
    expect(parseInlineBold('已闭合 **OK** 但后面 **又开了')).toEqual([
      { bold: false, text: '已闭合 ' },
      { bold: true, text: 'OK' },
      { bold: false, text: ' 但后面 **又开了' },
    ]);
  });

  it('空标记 **** 不产生加粗片段', () => {
    expect(parseInlineBold('****')).toEqual([{ bold: false, text: '****' }]);
  });

  it('单个星号不动它（模型有时拿它当项目符号）', () => {
    expect(parseInlineBold('* 第一条')).toEqual([{ bold: false, text: '* 第一条' }]);
    expect(parseInlineBold('1 * 2 * 3')).toEqual([{ bold: false, text: '1 * 2 * 3' }]);
  });

  it('引用序号保持普通文本（会和加粗连排，但不该被吞掉）', () => {
    expect(parseInlineBold('**病名** 【1】')).toEqual([
      { bold: true, text: '病名' },
      { bold: false, text: ' 【1】' },
    ]);
  });

  it('整段加粗', () => {
    expect(parseInlineBold('**全段都是重点**')).toEqual([{ bold: true, text: '全段都是重点' }]);
  });

  it('空串与空值返回空数组', () => {
    expect(parseInlineBold('')).toEqual([]);
    expect(parseInlineBold(null)).toEqual([]);
    expect(parseInlineBold(undefined)).toEqual([]);
  });

  it('⚠️ HTML 只是文字，不会被解析成标签（这是本层存在的意义）', () => {
    const out = parseInlineBold('<script>alert(1)</script> 和 **正常加粗**');
    expect(out).toEqual([
      { bold: false, text: '<script>alert(1)</script> 和 ' },
      { bold: true, text: '正常加粗' },
    ]);
    // 产出物只可能是"文本 + bold 标志"，没有别的字段可以承载 HTML
    for (const seg of out) {
      expect(Object.keys(seg).sort()).toEqual(['bold', 'text']);
    }
  });

  it('加粗标记里不会嵌星号（`[^*]+` 的边界）', () => {
    // `**a**b**c**` 应解析为 加粗 a、普通 b、加粗 c —— 而不是吞掉中间的 b
    expect(parseInlineBold('**a**b**c**')).toEqual([
      { bold: true, text: 'a' },
      { bold: false, text: 'b' },
      { bold: true, text: 'c' },
    ]);
  });
});

describe('parseAnswerLines', () => {
  it('按行拆分，去掉空行（与改动前的 linesOf 行为一致）', () => {
    const lines = parseAnswerLines('第一段\n\n第二段');
    expect(lines).toHaveLength(2);
    expect(lines[0]).toEqual([{ bold: false, text: '第一段' }]);
    expect(lines[1]).toEqual([{ bold: false, text: '第二段' }]);
  });

  it('每行各自解析加粗', () => {
    const lines = parseAnswerLines('**苹果**\n1. **黑腐病** —— 萼端腐烂');
    expect(lines[0]).toEqual([{ bold: true, text: '苹果' }]);
    expect(lines[1][0]).toEqual({ bold: false, text: '1. ' });
    expect(lines[1][1]).toEqual({ bold: true, text: '黑腐病' });
  });

  it('全是空白行时返回空数组（气泡不渲染空段落）', () => {
    expect(parseAnswerLines('\n\n   \n')).toEqual([]);
  });
});

describe('parseAnswerParagraphs（第 211 批：空行才是段落）', () => {
  const ANSWER = [
    '苹果常见病害主要有三种。',
    '',
    '**苹果雪松锈病** 【1】',
    '- 识别：叶片橙黄圆斑',
    '- 关键时机：花芽露红期',
    '',
    '**苹果黑腐病** 【2】',
    '- 识别：萼端褐色腐烂',
  ].join('\n');

  it('⚠️ 按空行切段，不按单换行切 —— 这是"每条之间多出一行"的修正', () => {
    const paras = parseAnswerParagraphs(ANSWER);
    // 4 段：首句 / 雪松锈病 / 黑腐病 = 3 段（首句与雪松锈病之间有空行）
    expect(paras).toHaveLength(3);
  });

  it('段内的单换行原样保留（子弹点不会挤成一行）', () => {
    const paras = parseAnswerParagraphs(ANSWER);
    const second = paras[1].map((s) => s.text).join('');
    //: 期望里**没有** `**` —— 加粗标记本就该被解析成"加粗片段"，
    //: 拼回来的纯文本自然不带星号（第一版断言里写了 `**`，是测试写错了）。
    expect(second).toBe('苹果雪松锈病 【1】\n- 识别：叶片橙黄圆斑\n- 关键时机：花芽露红期');
    //: 换行确实还在，交给 CSS `pre-wrap` 渲染成换行
    expect(second).toContain('\n');
    expect(second.split('\n')).toHaveLength(3);
  });

  it('加粗在段落内照常解析', () => {
    const paras = parseAnswerParagraphs(ANSWER);
    expect(paras[1][0]).toEqual({ bold: true, text: '苹果雪松锈病' });
  });

  it('连续空行只算一次分隔', () => {
    expect(parseAnswerParagraphs('A\n\n\n\nB')).toHaveLength(2);
  });

  it('兼容 CRLF', () => {
    expect(parseAnswerParagraphs('A\r\n\r\nB')).toHaveLength(2);
  });

  it('preserveLineBreaks=false 时把段内换行折成空格', () => {
    const paras = parseAnswerParagraphs('A\nB\n\nC', { preserveLineBreaks: false });
    expect(paras[0].map((s) => s.text).join('')).toBe('A B');
  });

  it('空内容返回空数组', () => {
    expect(parseAnswerParagraphs('')).toEqual([]);
    expect(parseAnswerParagraphs('   \n  \n ')).toEqual([]);
    expect(parseAnswerParagraphs(null)).toEqual([]);
  });
});

describe('行内代码（第 631 批：运维回答里的 `--yes` / `backend`）', () => {
  it('成对反引号拆成 code 片段，反引号本身不显示', () => {
    expect(parseInlineBold('先跑 `backend_restore --list` 看备份，再 `--yes` 执行')).toEqual([
      { bold: false, text: '先跑 ' },
      { bold: false, code: true, text: 'backend_restore --list' },
      { bold: false, text: ' 看备份，再 ' },
      { bold: false, code: true, text: '--yes' },
      { bold: false, text: ' 执行' },
    ]);
  });

  it('未闭合的反引号原样保留（流式输出中途）', () => {
    expect(parseInlineBold('反引号 `没闭合')).toEqual([{ bold: false, text: '反引号 `没闭合' }]);
    // 空行内代码 `` 不产生空片段
    expect(parseInlineBold('空的 `` 不动')).toEqual([{ bold: false, text: '空的 `` 不动' }]);
  });

  it('代码片段里的 ** 不再被当加粗，HTML 也只是文字', () => {
    expect(parseInlineBold('`**x**`')).toEqual([{ bold: false, code: true, text: '**x**' }]);
    expect(parseInlineBold('**重点** 用 `--yes`')).toEqual([
      { bold: true, text: '重点' },
      { bold: false, text: ' 用 ' },
      { bold: false, code: true, text: '--yes' },
    ]);
    expect(parseInlineBold('`<script>alert(1)</script>`')).toEqual([
      { bold: false, code: true, text: '<script>alert(1)</script>' },
    ]);
  });
});

describe('parseAnswerBlocks（第 631 批：```bash 代码块）', () => {
  const ANSWER = [
    '恢复前先看有哪些备份：',
    '',
    '```bash',
    'cd backend',
    'python manage.py backend_restore --list',
    'python manage.py backend_restore 20261004-024456 --yes',
    '```',
    '',
    '再按 `--list` 的输出选一份恢复。',
  ].join('\n');

  it('拆成 段落 → 代码块 → 段落，代码逐字保留（语言标记单独给出）', () => {
    const blocks = parseAnswerBlocks(ANSWER);
    expect(blocks.map((block) => block.type)).toEqual(['paragraph', 'code', 'paragraph']);
    expect(blocks[1]).toMatchObject({
      type: 'code',
      lang: 'bash',
      code: 'cd backend\npython manage.py backend_restore --list\n'
        + 'python manage.py backend_restore 20261004-024456 --yes',
    });
    expect(blocks[2].segments).toContainEqual({ bold: false, code: true, text: '--list' });
    // 代码块之外的正文里没有围栏残留
    expect(blocks[0].segments.map((s) => s.text).join('')).toBe('恢复前先看有哪些备份：');
  });

  it('代码块内容不解析加粗/反引号/HTML（命令里的符号不能被动）', () => {
    const blocks = parseAnswerBlocks('```sh\n**not bold** `x` <script>\n```');
    expect(blocks).toHaveLength(1);
    expect(blocks[0].code).toBe('**not bold** `x` <script>');
    expect(blocks[0].segments).toBeUndefined();
  });

  it('未闭合围栏（流式到一半）把剩余内容按代码块渲染', () => {
    const blocks = parseAnswerBlocks('步骤：\n```bash\ncd backend\npython manage.py backup_verify --strict');
    expect(blocks.map((block) => block.type)).toEqual(['paragraph', 'code']);
    expect(blocks[1].code).toContain('python manage.py backup_verify --strict');
  });

  it('无空行紧挨围栏也能切分；兼容 CRLF；空内容返回 []', () => {
    const blocks = parseAnswerBlocks('看这里：\r\n```\r\nls -la\r\n```\r\n后面');
    expect(blocks.map((block) => block.type)).toEqual(['paragraph', 'code', 'paragraph']);
    expect(blocks[1].code).toBe('ls -la');
    expect(blocks[1].lang).toBe('');
    expect(parseAnswerBlocks('')).toEqual([]);
    expect(parseAnswerBlocks('   \n\n ')).toEqual([]);
    expect(parseAnswerBlocks(null)).toEqual([]);
  });

  it('普通（无围栏）回答与 parseAnswerParagraphs 的段落语义一致', () => {
    const plain = '**标题**\n- 要点一\n- 要点二\n\n第二段';
    const blocks = parseAnswerBlocks(plain);
    const paragraphs = parseAnswerParagraphs(plain);
    expect(blocks).toHaveLength(paragraphs.length);
    expect(blocks[0].segments).toEqual(paragraphs[0]);
  });
});

describe('toPlainText（第 631 批：复制不带 Markdown 围栏/反引号）', () => {
  const ANSWER = '恢复步骤：\n\n```bash\ncd backend\npython manage.py backend_restore --list\n```\n\n看 `--list` 输出，**确认后**再 `--yes`。';

  it('去掉围栏、语言标记、反引号与 **，命令和缩进原样保留', () => {
    const plain = toPlainText(ANSWER);
    expect(plain).not.toContain('```');
    expect(plain).not.toContain('`');
    expect(plain).not.toMatch(/\*\*/);
    expect(plain).toContain('cd backend\npython manage.py backend_restore --list');
    expect(plain).toContain('看 --list 输出，确认后再 --yes。');
  });

  it('没有 Markdown 标记的文本原样返回（首尾空白修掉）', () => {
    expect(toPlainText(' 系统健康正常。\n')).toBe('系统健康正常。');
    expect(toPlainText('')).toBe('');
  });
});
