/**
 * 语言包键名检查：**模板里 `t('a.b')` 用到的键，必须在 zhCN 与 en 里都存在**
 * ============================================================================
 * 背景（第 473 批发现的问题）
 * ----------------------------------------------------------------------------
 * 管理端「数据看板」的 KPI 卡片上直接显示了 **键名本身**：
 *
 *     待审核帖子   3
 *     待处理反馈   dashboard.kpiPendingFeedback
 *                  dashboard.kpiPendingFeedbackHint
 *
 * 原因是模板里写了 `t('dashboard.kpiPendingFeedback')`，而 `messages.js` 里**根本没这个键**。
 * vue-i18n 找不到键时不会报错，而是**把键名当文案显示**。
 *
 * 更值得记的是：`npm run check` 当时是**全绿**的 —— 现有的四项检查
 * （英文包无中文 / 无重复键 / 中英不一字不差 / 术语一致 / 组件已注册 / docTitle）
 * 没有一项在比对"模板用了哪些键、语言包里有哪些键"。
 *
 * 这个脚本补的就是这一项：
 *
 *   1. 扫 `src/**\/*.{vue,js}` 里所有的 `t('ns.key'`、`t("ns.key"`、`$t('ns.key'`
 *   2. 与 `zhCN` / `en` 摊平后的键集合比对
 *   3. 缺失 → 退出码 1，并列出「哪个文件哪一行用了哪个键」
 *
 * 刻意**不做**的事：
 *   · 不检查 `t(key)` 这种动态键（`key` 是变量，静态分析猜不准，硬查会误报）；
 *   · 不检查键值里的 `{count}` 占位符是否与调用处匹配（那是另一件事，容易误报）。
 *
 * 用法：
 *   node scripts/check-i18n-keys.mjs            # 有缺失 → 退出码 1
 *   node scripts/check-i18n-keys.mjs --quiet    # 只打印结论
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { en, zhCN } from '../src/i18n/messages.js';

const quiet = process.argv.includes('--quiet');
const here = path.dirname(fileURLToPath(import.meta.url));
const srcRoot = path.resolve(here, '../src');

/** 把嵌套语言包摊平成 `a.b.c` 的键集合 */
function flatten(tree, prefix = '', out = new Set()) {
  for (const [key, value] of Object.entries(tree)) {
    const full = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === 'object' && !Array.isArray(value)) flatten(value, full, out);
    else out.add(full);
  }
  return out;
}

const zhKeys = flatten(zhCN);
const enKeys = flatten(en);

/** 递归收集要扫的文件 */
function walk(dir, files = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === '__tests__' || entry.name === 'node_modules') continue;
      walk(full, files);
    } else if (/\.(vue|js)$/.test(entry.name)) {
      files.push(full);
    }
  }
  return files;
}

//: `t('a.b')` / `t("a.b")` / `$t('a.b')` / `i18n.global.t('a.b')`
//: 只取**字面量**键：动态键（`t(key)`）不在静态检查范围内，见文件头说明。
const CALL_RE = /(?:\$?t|\bt)\(\s*['"]([A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+)['"]/g;

const missingZh = new Map();
const missingEn = new Map();

for (const file of walk(srcRoot)) {
  const rel = path.relative(path.resolve(here, '..'), file).replace(/\\/g, '/');
  const text = fs.readFileSync(file, 'utf8');
  const lines = text.split('\n');
  //: **块注释状态**：`/* … */` 里出现的 `t('x.y')` 是文档示例，不是真使用。
  //: 只按行首判断不够 —— `EmptyState.vue` 顶部的用法示例就是这么写的，
  //: 第 473 批第一次跑这个脚本时它被误报成"缺键"。
  let inBlockComment = false;
  let inHtmlComment = false;
  lines.forEach((line, index) => {
    const trimmed = line.trim();
    const startsInComment = inBlockComment || trimmed.startsWith('/*') || trimmed.startsWith('*');
    // 更新块注释状态（同一行开合都算：`/* … */` 出现过就不再算在里面）
    if (inBlockComment) {
      if (line.includes('*/')) inBlockComment = false;
    } else if (trimmed.startsWith('/*') && !line.includes('*/')) {
      inBlockComment = true;
    }
    // 跳过注释行：`// t('x.y')` 或块注释里的示例不该被当成使用
    //: 还有 **HTML 注释** `<!-- … -->`（模板里的用法示例常写在这里，
    //: 例如 `EmptyState.vue` 顶部的 ```` ```vue ```` 示例）。同样不算真使用。
    const htmlCommentLine = /^\s*<!--/.test(line);
    if (htmlCommentLine) inHtmlComment = !line.includes('-->');
    else if (inHtmlComment) {
      if (line.includes('-->')) inHtmlComment = false;
      if (startsInComment || trimmed.startsWith('//')) return;
      return;
    }
    if (startsInComment || trimmed.startsWith('//')) return;
    for (const match of line.matchAll(CALL_RE)) {
      const key = match[1];
      if (!zhKeys.has(key)) {
        const list = missingZh.get(key) || [];
        list.push(`${rel}:${index + 1}`);
        missingZh.set(key, list);
      } else if (!enKeys.has(key)) {
        const list = missingEn.get(key) || [];
        list.push(`${rel}:${index + 1}`);
        missingEn.set(key, list);
      }
    }
  });
}

const report = (title, map, hint) => {
  console.error(`❌ ${title}（${map.size} 个）`);
  for (const [key, places] of [...map.entries()].sort()) {
    console.error(`   · ${key}`);
    for (const place of places.slice(0, 3)) console.error(`       ${place}`);
    if (places.length > 3) console.error(`       …… 另有 ${places.length - 3} 处`);
  }
  console.error(`   ${hint}`);
};

if (missingZh.size) {
  report('模板用到的键在中文语言包里不存在', missingZh,
    '修法：在 src/i18n/messages.js 的 zhCN 里补上（同时补 en，否则英文界面会显示键名）');
}
if (missingEn.size) {
  report('中文语言包有、英文语言包缺的键', missingEn,
    '修法：在 src/i18n/messages.js 的 en 里补上，否则英文界面会直接显示中文');
}
if (missingZh.size || missingEn.size) process.exit(1);

if (!quiet) {
  console.log(`✅ 模板里 ${zhKeys.size} 个键都能在 zhCN / en 里找到（静态扫描，动态键不在范围内）`);
}
