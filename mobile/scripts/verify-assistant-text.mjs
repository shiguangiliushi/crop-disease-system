/**
 * 第 638 批：移动端助手回答受控排版回归（与桌面同一套 assistantText 解析）。
 * 重点：`**加粗**` 不再裸奔、未闭合标记原样保留、代码块/行内代码保留、HTML 只是文字。
 */
import assert from 'node:assert/strict';
import {
  parseAnswerBlocks,
  parseAnswerParagraphs,
  parseInlineBold,
  toPlainText,
} from '../src/utils/assistantText.js';

// 1) 加粗：真机里出现的 `**依据**：` 应解析成 bold 片段，文本里不残留星号
{
  const blocks = parseAnswerBlocks('**依据**：病菌在枝干越冬。\n\n第二段');
  assert.equal(blocks.length, 2);
  assert.equal(blocks[0].type, 'paragraph');
  assert.deepEqual(blocks[0].segments[0], { bold: true, text: '依据' });
  assert.equal(blocks[0].segments.map((s) => s.text).join(''), '依据：病菌在枝干越冬。');
  assert.ok(!toPlainText('**依据**：x').includes('**'));
  assert.equal(blocks[1].segments.map((s) => s.text).join(''), '第二段');
}

// 2) 未闭合 ** 原样保留（流式输出中常见）
{
  const segs = parseInlineBold('开头 **还没闭合');
  assert.equal(segs.map((s) => s.text).join(''), '开头 **还没闭合');
  assert.ok(segs.every((s) => !s.bold));
}

// 3) 行内代码 + 围栏代码块；代码块里的 * 不再解析
{
  const src = '先运行 `backup --now`。\n\n```bash\ncp a* b\n```';
  const blocks = parseAnswerBlocks(src);
  assert.equal(blocks[0].type, 'paragraph');
  assert.ok(blocks[0].segments.some((s) => s.code && s.text === 'backup --now'));
  const code = blocks.find((b) => b.type === 'code');
  assert.ok(code);
  assert.equal(code.code, 'cp a* b');
  assert.equal(toPlainText(src), '先运行 backup --now。\n\ncp a* b');
}

// 4) 未闭合围栏 → 剩余按代码块；HTML 只作为文字片段（模板走插值，不注入）
{
  const open = parseAnswerBlocks('```\nrm -rf /tmp/x');
  assert.equal(open.length, 1);
  assert.equal(open[0].type, 'code');
  const html = parseAnswerBlocks('<script>alert(1)</script> **安全**');
  const texts = html.flatMap((b) => b.segments || []).map((s) => s.text).join('');
  assert.ok(texts.includes('<script>alert(1)</script>'));
  assert.ok(html.flatMap((b) => b.segments || []).some((s) => s.bold && s.text === '安全'));
}

// 5) 段内单换行保留
{
  const paras = parseAnswerParagraphs('第一行\n第二行\n\n新段落');
  assert.equal(paras.length, 2);
  assert.equal(paras[0].map((s) => s.text).join(''), '第一行\n第二行');
  assert.deepEqual(paras[1], [{ bold: false, text: '新段落' }]);
}

console.log('✅ assistantText: bold/inline-code/fenced-code/unclosed/HTML-as-text all OK');
