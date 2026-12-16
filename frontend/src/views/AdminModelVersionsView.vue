<template>
  <div class="model-versions-view">
    <header class="mv-head">
      <div>
        <h2><i class="fas fa-microchip"></i> {{ t('modelVersions.title') }}</h2>
        <p class="mv-sub">{{ t('modelVersions.subtitle') }}</p>
      </div>
      <el-button plain :loading="loading" @click="load">
        <i class="fas fa-rotate"></i> {{ t('common.refresh') }}
      </el-button>
    </header>

    <el-alert
      v-if="!loading && !versions.length"
      type="info"
      :closable="false"
      show-icon
      :title="t('modelVersions.empty')"
      :description="t('modelVersions.emptyHint')"
    />

    <el-table v-else v-loading="loading" :data="versions" class="mv-table">
      <el-table-column :label="t('modelVersions.colName')" min-width="200">
        <template #default="{ row }">
          <strong>{{ row.name }}</strong>
          <el-tag v-if="row.is_active" size="small" type="success" effect="dark" class="mv-active">
            {{ t('modelVersions.active') }}
          </el-tag>
        </template>
      </el-table-column>

      <el-table-column :label="t('modelVersions.colTrainedAt')" width="140">
        <template #default="{ row }">
          {{ row.trained_at ? row.trained_at.slice(0, 10) : '—' }}
        </template>
      </el-table-column>

      <el-table-column :label="t('modelVersions.colClasses')" width="90" align="center">
        <template #default="{ row }">{{ row.class_count || '—' }}</template>
      </el-table-column>

      <!-- 固定三列：横向对比时数字要对齐，动态 key 排不出来 -->
      <el-table-column v-for="metric in KEY_METRICS" :key="metric.key"
                       :label="metric.label" width="100" align="center">
        <template #default="{ row }">
          <span v-if="metricValue(row, metric.key) === null" class="muted">—</span>
          <b v-else>{{ formatMetric(metricValue(row, metric.key)) }}</b>
        </template>
      </el-table-column>

      <!-- 其余指标（有就列出来，没有就不占位） -->
      <el-table-column :label="t('modelVersions.colOtherMetrics')" min-width="160">
        <template #default="{ row }">
          <span v-if="!otherMetrics(row).length" class="muted">—</span>
          <span v-else class="mv-metrics">
            <span v-for="item in otherMetrics(row)" :key="item.key" class="mv-metric">
              {{ item.key }} <b>{{ formatMetric(item.value) }}</b>
            </span>
          </span>
        </template>
      </el-table-column>

      <el-table-column :label="t('modelVersions.colRegisteredAt')" width="120">
        <template #default="{ row }">
          {{ row.created_at ? row.created_at.slice(0, 10) : '—' }}
        </template>
      </el-table-column>

      <!-- 指纹：出问题时用来确认"线上到底跑的是哪一版权重" -->
      <el-table-column :label="t('modelVersions.colFingerprint')" width="120">
        <template #default="{ row }">
          <el-tooltip :content="`weights ${row.weights_sha256 || '—'} · classes ${row.classes_sha256 || '—'}`"
                      placement="top">
            <span class="mv-fingerprint">{{ row.weights_sha256 || '—' }}</span>
          </el-tooltip>
        </template>
      </el-table-column>

      <el-table-column :label="t('modelVersions.colNotes')" min-width="140">
        <template #default="{ row }">
          <span v-if="!row.notes" class="muted">—</span>
          <el-tooltip v-else :content="row.notes" placement="top">
            <span class="mv-notes">{{ row.notes }}</span>
          </el-tooltip>
        </template>
      </el-table-column>

      <el-table-column :label="t('modelVersions.colActions')" width="150" fixed="right">
        <template #default="{ row }">
          <el-button
            v-if="!row.is_active"
            size="small"
            type="primary"
            plain
            :loading="activating === row.id"
            @click="activate(row)"
          >
            {{ t('modelVersions.activate') }}
          </el-button>
          <span v-else class="muted">{{ t('modelVersions.inUse') }}</span>
        </template>
      </el-table-column>
    </el-table>

    <p class="mv-tip">
      <i class="fas fa-circle-info"></i>
      {{ t('modelVersions.tip') }}
    </p>
  </div>
</template>

<script setup>
/**
 * 模型版本管理（第 532 批）
 * ============================================================================
 * 背景：第 528 批做了 `ModelVersion` 表 + 管理命令，但换版本只能上服务器敲命令，
 * 且看不到"历史上登记过哪些"。这一页把它搬到后台。
 *
 * 交互上只有一个动作：**切换线上版本**。表里所有信息都是只读的 ——
 * 登记新版本仍走 `manage.py register_model_version`（它要算权重/类别指纹，
 * 那是命令行才方便做的事）。
 */
import { onMounted, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { useI18n } from '@/i18n';
import { formatApiError } from '@/api/http';
import { activateModelVersion, fetchModelVersions } from '@/api/adminModelVersions';
import { switchRisk } from '@/utils/modelVersionRisk';

const { t } = useI18n();
const loading = ref(false);
const activating = ref(null);
const versions = ref([]);
const activeVersion = ref(null);

//: 横向对比用的固定指标（其余指标另列一列）
const KEY_METRICS = [
  { key: 'mAP50', label: 'mAP50' },
  { key: 'P', label: 'P' },
  { key: 'R', label: 'R' },
];

/** 取指标值，兼容大小写与常见别名（mAP50 / map50 / precision / recall） */
const metricValue = (row, key) => {
  const metrics = row.metrics || {};
  const aliases = {
    mAP50: ['mAP50', 'map50', 'mAP@50'],
    P: ['P', 'precision', 'Precision'],
    R: ['R', 'recall', 'Recall'],
  };
  for (const name of aliases[key] || [key]) {
    if (metrics[name] !== undefined && metrics[name] !== null) return metrics[name];
  }
  return null;
};

const otherMetrics = (row) => {
  const used = new Set(KEY_METRICS.flatMap((m) => m.key === 'mAP50' ? ['mAP50', 'map50', 'mAP@50']
    : m.key === 'P' ? ['P', 'precision', 'Precision'] : ['R', 'recall', 'Recall']));
  return Object.entries(row.metrics || {})
    .filter(([key]) => !used.has(key))
    .map(([key, value]) => ({ key, value }));
};

const load = async () => {
  loading.value = true;
  try {
    const data = await fetchModelVersions();
    versions.value = Array.isArray(data?.results) ? data.results : [];
    activeVersion.value = data?.active || versions.value.find((row) => row.is_active) || null;
  } catch (error) {
    ElMessage.error(formatApiError(error, t('modelVersions.loadFailed')));
    versions.value = [];
  } finally {
    loading.value = false;
  }
};

/** 指标可能写成小数（0.915）或百分数（91.5），这里统一显示成易读形式 */
const formatMetric = (value) => {
  const num = Number(value);
  if (Number.isNaN(num)) return String(value);
  if (num > 0 && num <= 1) return `${(num * 100).toFixed(1)}%`;
  return String(num);
};

const activate = async (row) => {
  // 切换是全站生效：先说清楚"从谁到谁""类别数变没变""能不能切回"
  const risk = switchRisk(activeVersion.value, row);
  const riskText = {
    same: t('modelVersions.riskSame', { count: row.class_count }),
    changed: t('modelVersions.riskChanged', { from: activeVersion.value?.class_count ?? '?', to: row.class_count ?? '?' }),
    unknown: t('modelVersions.riskUnknown'),
  }[risk];
  try {
    await ElMessageBox.confirm(
      `${t('modelVersions.confirmActivate', { name: row.name })}\n\n${riskText}\n${t('modelVersions.confirmRevert')}`,
      t('modelVersions.activate'),
      { type: 'warning', confirmButtonText: t('common.confirm'), cancelButtonText: t('common.cancel') },
    );
  } catch {
    return; // 用户取消
  }

  activating.value = row.id;
  try {
    const data = await activateModelVersion(row.id);
    ElMessage.success(t('modelVersions.activateOk', { name: data?.name || row.name }));
    await load();
  } catch (error) {
    ElMessage.error(formatApiError(error, t('modelVersions.activateFailed')));
  } finally {
    activating.value = null;
  }
};

onMounted(load);
</script>

<style scoped>
.model-versions-view {
  padding: 4px 2px;
}

.mv-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.mv-head h2 {
  margin: 0 0 4px;
  font-size: 18px;
}

.mv-sub {
  margin: 0;
  color: var(--text-muted, #6b7c8a);
  font-size: 13px;
}

.mv-active {
  margin-left: 8px;
}

.mv-fingerprint,
.mv-notes {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.78rem;
  color: var(--el-text-color-secondary, #909399);
}

.mv-metrics {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 10px;
}

.mv-metric {
  font-size: 12.5px;
  color: var(--text-muted, #5b6b7c);
}

.mv-metric b {
  color: var(--brand-700, #1f6f4a);
}

.mv-tip {
  margin-top: 14px;
  font-size: 12.5px;
  color: var(--text-muted, #6b7c8a);
}

.muted {
  color: var(--text-muted, #9aa7b3);
}
</style>
