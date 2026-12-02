<template>
  <div class="auth-event-page tinted-page">
    <header class="admin-hero">
      <div class="admin-hero-main">
        <span class="admin-hero-icon"><i class="fas fa-user-shield"></i></span>
        <div>
          <h1>{{ t('authEvents.title') }}</h1>
          <p>{{ t('authEvents.subtitle') }}</p>
        </div>
      </div>
      <div class="admin-hero-actions">
        <el-button plain :loading="exporting" @click="exportCsv">
          <i class="fas fa-file-csv"></i> {{ t('authEvents.export') }}
        </el-button>
        <el-button plain :loading="loading" @click="loadList">
          <i class="fas fa-sync-alt"></i> {{ t('common.refresh') }}
        </el-button>
      </div>
    </header>

    <!-- 只读声明写进页面（第 511 批）：审计日志不可改、不可删 -->
    <el-alert type="info" :closable="false" show-icon class="readonly-note">
      {{ t('authEvents.readonlyNote') }}
    </el-alert>

    <div class="filter-bar">
      <el-select
        v-model="filters.event"
        :placeholder="t('authEvents.eventFilter')"
        clearable
        style="width: 190px"
        @change="applyFilter"
        @clear="applyFilter"
      >
        <el-option
          v-for="item in eventOptions"
          :key="item.value"
          :label="item.label"
          :value="item.value"
        />
      </el-select>

      <el-date-picker
        v-model="dateRange"
        type="daterange"
        value-format="YYYY-MM-DD"
        :range-separator="t('authEvents.rangeSeparator')"
        :start-placeholder="t('authEvents.startDate')"
        :end-placeholder="t('authEvents.endDate')"
        style="width: 260px"
        @change="applyFilter"
      />

      <el-input
        v-model="filters.search"
        :placeholder="t('authEvents.searchPlaceholder')"
        clearable
        style="width: 240px"
        @clear="applyFilter"
        @keyup.enter="applyFilter"
      >
        <template #prefix><i class="fas fa-search"></i></template>
        <template #append>
          <el-button @click="applyFilter"><i class="fas fa-search"></i></el-button>
        </template>
      </el-input>

      <el-button plain :disabled="!hasFilter" @click="resetFilters">
        <i class="fas fa-rotate-left"></i> {{ t('authEvents.resetFilters') }}
      </el-button>

      <span class="total-hint">{{ t('authEvents.totalHint', { count: total }) }}</span>
    </div>

    <el-table v-loading="loading" :data="items" row-key="id" class="admin-table">
      <el-table-column :label="t('authEvents.colTime')" width="170">
        <template #default="{ row }">
          {{ formatTime(row.created_at, 'YYYY-MM-DD HH:mm:ss') }}
        </template>
      </el-table-column>

      <el-table-column :label="t('authEvents.colEvent')" width="130">
        <template #default="{ row }">
          <el-tag size="small" :type="eventTagType(row.event)" effect="light">
            {{ row.event_label || row.event }}
          </el-tag>
        </template>
      </el-table-column>

      <el-table-column :label="t('authEvents.colUser')" width="160">
        <template #default="{ row }">
          <span :class="{ muted: !row.username }">{{ row.username || '—' }}</span>
        </template>
      </el-table-column>

      <el-table-column :label="t('authEvents.colIp')" width="150">
        <template #default="{ row }">
          <code class="ip-cell">{{ row.ip || '—' }}</code>
        </template>
      </el-table-column>

      <el-table-column :label="t('authEvents.colDevice')" width="150">
        <template #default="{ row }">
          <span :class="{ muted: !row.device_id }">{{ row.device_id || '—' }}</span>
        </template>
      </el-table-column>

      <el-table-column :label="t('authEvents.colDetail')" min-width="160">
        <template #default="{ row }">
          <span class="muted">{{ row.detail || '—' }}</span>
        </template>
      </el-table-column>

      <el-table-column :label="t('authEvents.colUa')" min-width="220" show-overflow-tooltip>
        <template #default="{ row }">
          <span class="muted ua-cell">{{ row.user_agent || '—' }}</span>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      v-model:current-page="page"
      v-model:page-size="pageSize"
      :total="total"
      :page-sizes="[20, 50, 100]"
      layout="total, sizes, prev, pager, next"
      class="admin-pagination"
      @current-change="loadList"
      @size-change="handleSizeChange"
    />
  </div>
</template>

<script>
/**
 * 认证事件（第 511 批）
 * ----------------------------------------------------------------------------
 * 为什么这个页签存在：备案《安全评估报告》要求"注册/登录事件可追溯、留存不少于
 * 6 个月"。光有数据库表不够 —— 审核时会问"在哪里能看到"，所以这里给一个
 * **只读**页面：不能改、不能删、没有导出按钮之外的任何写操作。
 *
 * 数据来源：`GET /api/admin/auth-events/`（USER_ADMIN 能力）。
 * 与「操作日志」是两个不同维度：
 *   · 操作日志 = 管理员对**内容**做了什么（删帖、改角色…）；
 *   · 认证事件 = 任何人**登录/注册**时留下的痕迹（IP、设备、结果）。
 */
import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { exportAuthEvents, fetchAuthEvents } from '@/api/adminAuthEvents';
import { formatApiError } from '@/api/http';
import { formatTime } from '@/utils/date';
import { useI18n } from '@/i18n';

export default {
  name: 'AdminAuthEventsView',
  setup() {
    const { t } = useI18n();

    const items = ref([]);
    const total = ref(0);
    const loading = ref(false);
    const exporting = ref(false);
    const page = ref(1);
    const pageSize = ref(20);
    const filters = ref({ event: '', search: '' });
    const dateRange = ref([]);

    const hasFilter = computed(() => Boolean(
      filters.value.event || filters.value.search || (dateRange.value && dateRange.value.length === 2),
    ));

    const eventOptions = computed(() => [
      { value: 'register', label: t('authEvents.eventRegister') },
      { value: 'login_ok', label: t('authEvents.eventLoginOk') },
      { value: 'login_fail', label: t('authEvents.eventLoginFail') },
      { value: 'login_locked', label: t('authEvents.eventLoginLocked') },
      { value: 'password_change', label: t('authEvents.eventPasswordChange') },
      { value: 'password_reset', label: t('authEvents.eventPasswordReset') },
    ]);

    const eventTagType = (event) => ({
      register: 'success',
      login_ok: 'success',
      login_fail: 'danger',
      login_locked: 'warning',
      password_change: 'info',
      password_reset: 'info',
    })[event] || 'info';

    const loadList = async () => {
      loading.value = true;
      try {
        const params = { page: page.value, page_size: pageSize.value };
        if (filters.value.event) params.event = filters.value.event;
        if (filters.value.search) params.search = filters.value.search.trim();
        if (dateRange.value && dateRange.value.length === 2) {
          params.date_from = dateRange.value[0];
          params.date_to = dateRange.value[1];
        }
        const data = await fetchAuthEvents(params);
        items.value = data.results || [];
        total.value = data.count || 0;
      } catch (error) {
        items.value = [];
        total.value = 0;
        console.error('加载认证事件失败:', formatApiError(error));
      } finally {
        loading.value = false;
      }
    };

    const applyFilter = () => {
      page.value = 1;
      loadList();
    };

    const resetFilters = () => {
      filters.value = { event: '', search: '' };
      dateRange.value = [];
      page.value = 1;
      loadList();
    };

    /**
     * 导出当前筛选结果为 CSV（第 511 批）
     *
     * 与列表同口径：把当前筛选条件原样传给后端，导出的就是"屏幕上看到的这批"，
     * 而不是整表 —— 否则用户筛完再导出，会得到一份以为什么都没筛的数据。
     */
    const exportCsv = async () => {
      exporting.value = true;
      try {
        const params = {};
        if (filters.value.event) params.event = filters.value.event;
        if (filters.value.search) params.search = filters.value.search.trim();
        if (dateRange.value && dateRange.value.length === 2) {
          params.date_from = dateRange.value[0];
          params.date_to = dateRange.value[1];
        }
        const blob = await exportAuthEvents(params);
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `auth-events-${new Date().toISOString().slice(0, 10)}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        ElMessage.success(t('authEvents.exportDone'));
      } catch (error) {
        console.error('导出认证事件失败:', formatApiError(error));
        ElMessage.error(t('authEvents.exportFailed'));
      } finally {
        exporting.value = false;
      }
    };

    const handleSizeChange = () => {
      page.value = 1;
      loadList();
    };

    loadList();

    return {
      t, items, total, loading, exporting, page, pageSize,
      filters, dateRange, hasFilter, eventOptions,
      eventTagType, loadList, applyFilter, resetFilters, handleSizeChange, exportCsv,
      formatTime,
    };
  },
};
</script>

<style scoped>
.auth-event-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.readonly-note {
  border-radius: 10px;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.total-hint {
  margin-left: auto;
  color: var(--text-muted, #6b7280);
  font-size: 13px;
}

.admin-table {
  width: 100%;
}

.ip-cell {
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 12.5px;
  /* 别让 <code> inherited 的红/紫当主色 —— 这里不是错误信息 */
  color: var(--text, #1f2937);
  background: transparent;
}

.ua-cell {
  font-size: 12.5px;
}

.muted {
  color: var(--text-muted, #6b7280);
}

.admin-pagination {
  align-self: flex-end;
}
</style>
