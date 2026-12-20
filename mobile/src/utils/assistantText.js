/**
 * 第 638 批：从桌面 `frontend/src/utils/assistantText.js` 原样移植（纯函数、无依赖）。
 * 移动端结果页助手气泡使用同一套受控解析：只输出文本/粗体/行内代码/代码块，
 * 碎片内容一律走文本插值，**绝不使用 v-html**；模型输出里的 `<script>` 等只是文字。
 *
 * 助手回答的**受控**排版解析（第 210 批；第 631 批补 fenced code block 与行内代码）。
 *
 * ## 为什么单独一个文件
 *
 * 用户反馈"回答为什么会出现 `**` 和【数字】"。原因是：助手气泡一直是**纯文本渲染**
 * （`split('\n')` 后 `{{ line }}`），而模型习惯写 `**加粗**` ——
 * 星号就原样显示出来了。抽屉与独立问答页两处都要改，所以抽到这里共用，
 * 而不是在两个 `.vue` 里各抄一份正则（抄两份迟早只改一处）。
 *
 * ## ⚠️ 为什么不用 `utils/richText.js` 或 `utils/markdown.js`
 *
 * 那两个是给**论坛帖子**用的：输入是**自己用户**写的内容，允许渲染 HTML /
 * 图片 / 链接，靠 `sanitizeRichText` 过滤危险标签。
 *
 * 助手回答的输入是**外部大模型**的输出 —— 属于完全不可信内容。给它开 HTML 通道，
 * 就等于把整个 sanitize 链条的正确性押在一次过滤上。
 * 所以这里**只做三种替换**：`**加粗**` → 加粗片段、`` `行内代码` `` → 行内代码片段、
 * ```` ```lang ... ``` ```` → 代码块（第 631 批：系统助手的恢复步骤里有命令，之前
 * ``` 与反引号会原样显示）。目标标签由模板写死（`<strong>` / `<code>` / `<pre>`），
 * 片段内容走文本插值 —— **模型无论输出什么，都只能是文字**，没有 HTML 注入面。
 *
 * ## 边界（都有单测钉住）
 *
 * - 未闭合的 `**` / 反引号（流式输出中途很常见）**不当作标记**，原样保留；
 * - 空标记 `****` 不产生加粗片段；空行内代码 `` `` `` 原样保留；
 * - 单星号 `*` 原样保留（模型有时用 `*` 当项目符号）；
 * - 代码块内容**不解析**加粗/行内代码，逐字保留（命令里的 `*`、`#` 不能被动）；
 * - 未闭合的 ``` 围栏（流式输出到一半）把剩余内容当代码块渲染；
 * - 内容里的 `<script>` 等只是文字，不会被当标签解析（交给模板插值）。
 */

/**
 * 把一行/一段文本拆成片段数组，供模板渲染。
 *
 * 片段形状：`{bold: boolean, text: string}`；行内代码额外带 `code: true`
 * （普通/加粗片段**不带** `code` 字段，保持旧调用方与单测的断言形状）。
 *
 * @param {string} line 原始文本（模型输出的一行）
 * @returns {Array<{bold: boolean, text: string, code?: boolean}>} 按原顺序排列的片段
 */
export function parseInlineBold(line) {
  const text = String(line ?? '');
  if (!text) return [];

  const out = [];
  let loose = '';
  const flush = () => {
    if (loose) {
      out.push({ bold: false, text: loose });
      loose = '';
    }
  };
  let i = 0;
  while (i < text.length) {
    // ── 行内代码：`...`（非空；未闭合则原样当文字）──────────────────────
    if (text[i] === '`') {
      const end = text.indexOf('`', i + 1);
      if (end > i + 1) {
        flush();
        out.push({ bold: false, code: true, text: text.slice(i + 1, end) });
        i = end + 1;
        continue;
      }
    }
    // ── 加粗：**...**，内容不含星号（与旧正则 `[^*]+` 同一边界）──────────
    if (text.startsWith('**', i)) {
      let j = i + 2;
      while (j < text.length && text[j] !== '*') j += 1;
      if (j > i + 2 && text.startsWith('**', j)) {
        flush();
        out.push({ bold: true, text: text.slice(i + 2, j) });
        i = j + 2;
        continue;
      }
      // 未闭合：只吃掉一个 `*` 当普通文字，下一个位置继续尝试（保持 `****` 原样）
      loose += '*';
      i += 1;
      continue;
    }
    loose += text[i];
    i += 1;
  }
  flush();
  return out;
}

/**
 * 把回答拆成**块**：段落（含加粗/行内代码片段）与围栏代码块（第 631 批）。
 *
 * 为什么需要它：系统助手的回答常带命令（`backend_restore --list` 等），
 * 模型会写成 ```` ```bash ... ``` ```` 或行内反引号。原来的 `parseAnswerParagraphs`
 * 只认 `**加粗**`，于是 ``` 和反引号原样显示在界面上。
 *
 * 解析规则：
 * - 以 ```` ``` ````（可带语言标记）开头到下一个围栏之间的内容 → `{type:'code', lang, code}`，
 *   内容逐字保留（不解析加粗/反引号）；未闭合围栏（流式到一半）把剩余内容当代码块；
 * - 其余文本按**空行**分段，段内单换行保留，行内解析加粗与反引号；
 * - 空内容 / 全空白 → `[]`。
 *
 * @param {string} content 完整回答
 * @returns {Array<{type:'paragraph', segments: Array<object>} | {type:'code', lang: string, code: string}>}
 */
export function parseAnswerBlocks(content) {
  const text = String(content ?? '').replace(/\r\n?/g, '\n');
  if (!text.trim()) return [];

  const blocks = [];
  let paraLines = [];
  let codeLines = null;
  let codeLang = '';

  const flushParagraphs = () => {
    if (!paraLines.length) return;
    const raw = paraLines.join('\n');
    paraLines = [];
    for (const chunk of raw.split(/\n\s*\n/)) {
      const trimmed = chunk.trim();
      if (!trimmed) continue;
      const segments = [];
      trimmed.split('\n').forEach((line, index) => {
        if (index > 0) segments.push({ bold: false, text: '\n' });
        segments.push(...parseInlineBold(line));
      });
      blocks.push({ type: 'paragraph', segments });
    }
  };

  for (const line of text.split('\n')) {
    const fence = /^\s*```+\s*([\w+-]*)\s*$/.exec(line);
    if (fence) {
      if (codeLines === null) {
        flushParagraphs();
        codeLines = [];
        codeLang = fence[1] || '';
      } else {
        blocks.push({ type: 'code', lang: codeLang, code: codeLines.join('\n') });
        codeLines = null;
        codeLang = '';
      }
      continue;
    }
    if (codeLines !== null) {
      codeLines.push(line);
    } else {
      paraLines.push(line);
    }
  }
  if (codeLines !== null) {
    // 未闭合（流式输出中途）：剩余内容按代码块渲染，避免整段命令挤成一行
    blocks.push({ type: 'code', lang: codeLang, code: codeLines.join('\n') });
  } else {
    flushParagraphs();
  }
  return blocks;
}

/**
 * 复制用纯文本：去掉 `**`、反引号与 ``` 围栏、语言标记，保留命令与换行（第 631 批）。
 *
 * 一键复制整条回答时用它可以粘到聊天/工单里不带走 Markdown 围栏；
 * 代码块按钮则直接复制 `code`（更短）。两处都不改 store 里的原始 `answer`。
 *
 * @param {string} content 完整回答（模型原文）
 * @returns {string}
 */
export function toPlainText(content) {
  return parseAnswerBlocks(content)
    .map((block) => (block.type === 'code'
      ? block.code
      : block.segments.map((segment) => segment.text).join('')))
    .join('\n\n')
    .trim();
}

/**
 * 按**空行**把回答切成段落，段内保留单换行（第 211 批）。
 *
 * 农户端（抽屉 / 独立问答页）仍用这个函数；它不识别围栏代码块
 * （农户问答里没有命令），行内反引号会被去掉反引号、渲染成普通文字。
 *
 * @param {string} content 完整回答
 * @param {{preserveLineBreaks?: boolean}} [options]
 * @returns {Array<Array<{bold: boolean, text: string, code?: boolean}>>} 每个段落一组的片段数组
 */
export function parseAnswerParagraphs(content, options = {}) {
  const { preserveLineBreaks = true } = options;
  const text = String(content ?? '');
  if (!text.trim()) return [];

  const paragraphs = [];

  for (const block of text.split(/\n\s*\n/)) {
    const trimmed = block.trim();
    if (trimmed === '') continue;

    //: ⚠️ 段内**逐行**解析，行与行之间显式插入 `\n` 片段。
    //:   直接把整段丢给 `parseInlineBold` 会**丢换行**（见第 211 批注释）。
    const lines = preserveLineBreaks ? trimmed.split('\n') : [trimmed.replace(/\n+/g, ' ')];
    const segments = [];
    lines.forEach((line, index) => {
      if (index > 0) segments.push({ bold: false, text: '\n' });
      segments.push(...parseInlineBold(line));
    });
    paragraphs.push(segments);
  }

  return paragraphs;
}

/**
 * 按行拆分回答，并逐行解析加粗/行内代码。
 *
 * ⚠️ 第 211 批起界面改用 {@link parseAnswerParagraphs}；本函数保留给
 * "确实需要逐行"的场景（例如逐行做关键字高亮）。
 *
 * @param {string} content 完整回答
 * @returns {Array<Array<{bold: boolean, text: string, code?: boolean}>>} 每行的片段数组
 */
export function parseAnswerLines(content) {
  return String(content ?? '')
    .split('\n')
    .filter((line) => line.trim() !== '')
    .map((line) => parseInlineBold(line));
}
