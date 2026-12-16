/**
 * 弹窗底部（`#footer`）里的可选数据必须用可选链 —— 回归测试（第 572 批）
 *
 * ## 为什么需要这条测试
 *
 * 线上真实崩溃（2026-12-06）：
 *
 * ```
 * TypeError: Cannot read properties of null (reading 'active_device_count')
 *     at AdminUsersView.vue:526
 * ```
 *
 * 抽屉打开时 `detail` 还是 `null`（骨架屏在加载）。弹窗**内容区**有
 * `v-else-if="detail"` 保护，但 **footer 不在那个作用域里** —— 于是每次点
 * 「详情」都抛错，页面白屏。
 *
 * 这类错误构建不会报、lint 也不会报（模板里的属性访问不在类型检查范围内），
 * 只有真点一下才会炸。所以用源码扫描把规则钉住：
 *
 * > 页面里的 `#footer` 中出现的 `<变量>.<属性>`，若该变量可能为 null，必须写 `?.`。
 *
 * 这里只覆盖"确实可能为 null"的几个名字（detail / activity / row），
 * 其余变量（如 stats、filters）在 setup 里初始化过，不会为 null。
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

/** 这些变量可能为 null（接口未返回 / 加载中） */
const NULLABLE = ['detail', 'activity', 'row', 'pointsTarget', 'notifyTarget', 'suspendTarget'];

/** 取文件里所有 `<template #footer>` 区块的文本 */
function footerBlocks(source) {
  const blocks = [];
  const openRe = /<template\s+#footer\s*>/g;
  let match;
  while ((match = openRe.exec(source)) !== null) {
    const start = match.index + match[0].length;
    const end = source.indexOf('</template>', start);
    if (end === -1) continue;
    blocks.push({ start, text: source.slice(start, end) });
  }
  return blocks;
}

describe('弹窗 footer 的可选链', () => {
  // vitest 的 root 是 frontend/，直接用 cwd 拼路径最稳（import.meta.url 在 jsdom 下
  // 不是 file: 协议，fileURLToPath 会抛 "URL must be of scheme file"）
  const viewPath = resolve(process.cwd(), 'src/views/AdminUsersView.vue');
  const source = readFileSync(viewPath, 'utf8');

  it('footer 里访问可能为 null 的变量时必须用 ?.', () => {
    const blocks = footerBlocks(source);
    expect(blocks.length).toBeGreaterThan(0);

    const offenders = [];
    for (const block of blocks) {
      for (const name of NULLABLE) {
        // 匹配 `name.prop`，但排除 `name?.prop`
        const re = new RegExp(`\\b${name}\\.([A-Za-z_$][\\w$]*)`, 'g');
        let hit;
        while ((hit = re.exec(block.text)) !== null) {
          const line = source.slice(0, block.start + hit.index).split('\n').length;
          offenders.push(`第 ${line} 行：${name}.${hit[1]}`);
        }
      }
    }

    expect(offenders, `以下 footer 直接访问了可能为 null 的变量：\n${offenders.join('\n')}`)
      .toEqual([]);
  });
});
