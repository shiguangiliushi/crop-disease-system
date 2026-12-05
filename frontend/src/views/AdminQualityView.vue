<!--
  识别质量看板（第 562 批）

  ## 为什么需要这一页

  后台原来只有"识别量 / 病害分布 / 误认 Top10"这些**存量**视角 ——
  能看出"识别了多少"，看不出"识别得好不好、有没有变好"。
  而"效果趋势"正是识别类项目最该被证明的东西。

  后端 `/api/admin/quality-metrics/`（第 452/455 批）早就算好了周维度指标，
  只是没有页面消费它。这里把它渲染出来：

  | 指标 | 含义 |
  |---|---|
  | 未匹配率 | 识别结果在百科里找不到词条的比例（词条缺口） |
  | 低置信率 | 低于该类阈值的识别占比（模型"不确定"的比例） |
  | 纠错率 | 被用户明确反馈"识别不对"的占比（**最接近误判率的代理指标**） |
  | 确认样本 | 被确认为训练素材的条数（能回流多少数据） |

  ## 口径说明写在页面上，不藏在代码里

  这几个率的分母不同（识别条数 / 反馈条数），页面上直接标注，避免"两个百分比
  并排放着，被当成同一件事"。
-->
<template>
  <div class="quality-board">
    <div class="quality-toolbar">
      <h3>{{ t('quality.title') }}</h3>
      <el-select v-model="weeks" size="small" style="width: 120px" @change="load">
        <el-option v-for="option in weekOptions" :key="option" :value="option"
                   :label="t('quality.lastNWeeks', { n: option })" />
      </el-select>
    </div>

    <el-alert v-if="errorText" type="error" :title="errorText" :closable="false" show-icon />

    <div v-else-if="totals" class="quality-totals">
      <div class="quality-tile">
        <span class="tile-value">{{ percent(totals.unmatched_rate) }}</span>
        <span class="tile-label">{{ t('quality.unmatchedRate') }}</span>
        <span class="tile-hint">{{ t('quality.unmatchedHint') }}</span>
      </div>
      <div class="quality-tile">
        <span class="tile-value">{{ percent(totals.correction_rate) }}</span>
        <span class="tile-label">{{ t('quality.correctionRate') }}</span>
        <span class="tile-hint">{{ t('quality.correctionHint') }}</span>
      </div>
      <div class="quality-tile">
        <span class="tile-value">{{ totals.detections ?? 0 }}</span>
        <span class="tile-label">{{ t('quality.detections') }}</span>
        <span class="tile-hint">{{ t('quality.detectionsHint', { n: weeks }) }}</span>
      </div>
    </div>

    <el-table v-loading="loading" :data="rows" size="small" class="quality-table">
      <el-table-column :label="t('quality.colWeek')" min-width="170">
        <template #default="{ row }">
          <span>{{ formatRange(row) }}</span>
          <el-tag v-if="row.is_current" size="small" type="success" class="current-tag">
            {{ t('quality.currentWeek') }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column :label="t('quality.colDetections')" prop="detections" width="100" />
      <el-table-column :label="t('quality.unmatchedRate')" width="120">
        <template #default="{ row }">{{ percent(row.unmatched_rate) }}</template>
      </el-table-column>
      <el-table-column :label="t('quality.lowConfidenceRate')" width="130">
        <template #default="{ row }">{{ percent(row.low_confidence_rate) }}</template>
      </el-table-column>
      <el-table-column :label="t('quality.correctionRate')" width="120">
        <template #default="{ row }">{{ percent(row.correction_rate) }}</template>
      </el-table-column>
      <el-table-column :label="t('quality.colSamples')" prop="samples_confirmed" width="120" />
    </el-table>

    <!-- 后端口径说明原样展示：避免"评价指标"被误解成"准确率" -->
    <ul v-if="notes.length" class="quality-notes">
      <li v-for="(note, index) in notes" :key="index">{{ note }}</li>
    </ul>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue';
import { useI18n } from '@/i18n';
import { fetchQualityMetrics } from '@/api/adminQuality';

const { t } = useI18n();

const weeks = ref(8);
const weekOptions = [4, 8, 12, 26];
const rows = ref([]);
const totals = ref(null);
const notes = ref([]);
const loading = ref(false);
const errorText = ref('');

const percent = (value) => {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return `${(Number(value) * 100).toFixed(1)}%`;
};

const formatRange = (row) => {
  const fmt = (iso) => (iso ? String(iso).slice(0, 10) : '—');
  return `${fmt(row.start)} ~ ${fmt(row.end)}`;
};

const load = async () => {
  loading.value = true;
  errorText.value = '';
  try {
    const data = await fetchQualityMetrics(weeks.value);
    rows.value = data.weeks || [];
    totals.value = data.totals || null;
    notes.value = data.notes || [];
  } catch (error) {
    // 403（非全权管理员）/ 网络错误都落在这里：把原因说清楚，别只显示"加载失败"
    const status = error?.response?.status;
    errorText.value = status === 403
      ? t('quality.forbidden')
      : (error?.response?.data?.detail || t('quality.loadFailed'));
  } finally {
    loading.value = false;
  }
};

onMounted(load);
</script>

<style scoped>
.quality-board {
  padding: 4px 0;
}
.quality-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}
.quality-toolbar h3 {
  margin: 0;
  font-size: 1rem;
}
.quality-totals {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.quality-tile {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 12px 14px;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 8px;
  background: var(--el-fill-color-blank, #fff);
}
.tile-value {
  font-size: 1.4rem;
  font-weight: 600;
}
.tile-label {
  font-size: 0.85rem;
}
.tile-hint {
  font-size: 0.75rem;
  color: var(--el-text-color-secondary, #909399);
}
.current-tag {
  margin-left: 6px;
}
.quality-notes {
  margin: 12px 0 0;
  padding-left: 18px;
  font-size: 0.78rem;
  color: var(--el-text-color-secondary, #909399);
  line-height: 1.6;
}
</style>
