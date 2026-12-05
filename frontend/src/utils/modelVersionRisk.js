/**
 * 切换模型版本的风险判定（第 563 批）
 *
 * 为什么单独抽出来：切换线上模型是全站生效的动作，而"类别数变了"是最危险的一种
 * 情况 —— 新版缺少某些类别时，那些病害会**识别不出来**，但因为接口照常返回 200，
 * 现场很难发现。把判定写成纯函数，组件只负责显示，单测直接覆盖三种情况。
 *
 * @param {{ class_count?: number } | null} active 当前线上版本
 * @param {{ class_count?: number } | null} target 要切换到的版本
 * @returns {'same' | 'changed' | 'unknown'}
 *   `same` 类别数一致；`changed` 类别数不同（要显式提醒）；`unknown` 信息不足
 */
export function switchRisk(active, target) {
  const from = Number(active?.class_count ?? 0);
  const to = Number(target?.class_count ?? 0);
  if (!from || !to) return 'unknown';
  return from === to ? 'same' : 'changed';
}
