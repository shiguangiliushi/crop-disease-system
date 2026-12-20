/**
 * 第 639 批：页脚备案信息回归。
 *
 * 上线前用到的两个号必须真的进构建：ICP 号（VITE_ICP_NUMBER）与公安联网备案号
 * （VITE_POLICE_NUMBER，用户 2026-12 提供的 粤公网安备44030002021079号）。
 * 公安备案同时要展示官方徽标并链接到 beian.mps.gov.cn；徽标使用官方下载的 PNG，不自绘。
 * 2026-12-21 已按备案记录核对：网站 `shiguangiliushi.com`、状态有效；ICP 为 桂ICP备2026029123号-1、
 * 公安为 粤公网安备44030002021079号（两号省份字头不同，以备案记录为准）。
 * ⚠️ 若 ICP 号后续更换，请同步改 .env.production 与本测试。
 */
import { existsSync, readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const HERE = dirname(fileURLToPath(import.meta.url));
const APP = readFileSync(resolve(HERE, '../../App.vue'), 'utf8');
const ENV = readFileSync(resolve(HERE, '../../../.env.production'), 'utf8');
const ICON = resolve(HERE, '../../assets/beian-gongan.png');

describe('页脚备案信息（第 639 批）', () => {
  it('构建环境带上 ICP 与公安备案号', () => {
    expect(ENV).toContain('VITE_ICP_NUMBER=桂ICP备2026029123号-1');
    expect(ENV).toContain('VITE_POLICE_NUMBER=粤公网安备44030002021079号');
  });

  it('页脚展示公安备案官方徽标 + 链接 + 号码', () => {
    expect(APP).toContain('class="beian-police"');
    expect(APP).toContain('src="@/assets/beian-gongan.png"');
    expect(APP).toContain('https://beian.mps.gov.cn/');
    expect(APP).toContain('{{ POLICE_NUMBER }}');
    expect(existsSync(ICON)).toBe(true);
    const bytes = readFileSync(ICON);
    expect(bytes[0]).toBe(0x89);
    expect(bytes.subarray(1, 4).toString('ascii')).toBe('PNG');
  });
});
