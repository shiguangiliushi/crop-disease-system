/**
 * 切换模型版本的风险判定 —— 单测（第 563 批）
 *
 * 类别数变化是最危险的一种切换：新版缺少某些类别时那些病害直接识别不出来，
 * 而接口照常返回 200，现场很难发现。所以这条判定必须有测试兜着。
 */
import { describe, expect, it } from 'vitest';
import { switchRisk } from '@/utils/modelVersionRisk';

describe('switchRisk', () => {
  it('类别数一致 → same', () => {
    expect(switchRisk({ class_count: 39 }, { class_count: 39 })).toBe('same');
  });

  it('类别数变化 → changed', () => {
    expect(switchRisk({ class_count: 39 }, { class_count: 17 })).toBe('changed');
  });

  it('缺少类别数信息 → unknown', () => {
    expect(switchRisk(null, { class_count: 17 })).toBe('unknown');
    expect(switchRisk({ class_count: 39 }, {})).toBe('unknown');
    expect(switchRisk({ class_count: 0 }, { class_count: 0 })).toBe('unknown');
  });
});
