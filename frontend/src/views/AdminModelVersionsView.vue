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

      <el-table-column :label="t('modelVersions.colMetrics')" min-width="200">
        <template #default="{ row }">
          <span v-if="!Object.keys(row.metrics || {}).length" class="muted">—</span>
          <span v-else class="mv-metrics">
            <span v-for="(value, key) in row.metrics" :key="key" class="mv-metric">
              {{ key }} <b>{{ formatMetric(value) }}</b>
            </span>
          </span>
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

const { t } = useI18n();
const loading = ref(false);
const activating = ref(null);
const versions = ref([]);

const load = async () => {
  loading.value = true;
  try {
    const data = await fetchModelVersions();
    versions.value = Array.isArray(data?.results) ? data.results : [];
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
  try {
    await ElMessageBox.confirm(
      t('modelVersions.confirmActivate', { name: row.name }),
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
