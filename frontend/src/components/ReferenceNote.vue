<template>
  <p class="reference-note" :class="`reference-note--${tone}`">
    <i class="fas fa-circle-info" aria-hidden="true"></i>
    <span>{{ t(textKey) }}</span>
  </p>
</template>

<script>
/**
 * 「仅供参考」提示条（第 513 批）
 * ============================================================================
 * 为什么做成组件而不是每页各写一段：
 *
 * 备案与合规要求"AI 生成内容 / 整理内容不得让用户误认为权威结论"。这类提示必须
 * **说法一致**、**位置统一**，否则今天这页写"仅供参考"、明天那页写"以系统为准"，
 * 很容易自相矛盾。文案集中在 `disclaimer.*` 命名空间里，改一处全站生效。
 *
 * 用法：
 *   <ReferenceNote text-key="disclaimer.wiki" />
 *   <ReferenceNote text-key="disclaimer.detect" tone="warn" />
 */
import { useI18n } from '@/i18n';

export default {
  name: 'ReferenceNote',
  props: {
    /** i18n 键名（`disclaimer.*`），决定文案 */
    textKey: { type: String, default: 'disclaimer.general' },
    /** 视觉：info = 中性说明；warn = 需要更醒目的场合（如用药建议） */
    tone: { type: String, default: 'info' },
  },
  setup() {
    const { t } = useI18n();
    return { t };
  },
};
</script>

<style scoped>
.reference-note {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin: 14px 0 0;
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--text-muted, #5b6b7c);
  background: var(--surface-muted, #f4f7f6);
  border: 1px solid var(--border, #e3ece8);
}

.reference-note i {
  margin-top: 2px;
  flex: 0 0 auto;
  color: var(--brand-600, #2f7d5b);
}

.reference-note--warn {
  color: #8a5a00;
  background: #fff8ea;
  border-color: #f3dfb3;
}

.reference-note--warn i {
  color: #c98a00;
}
</style>
