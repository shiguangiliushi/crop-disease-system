<!--
  运维待办（第 574 批）

  ## 为什么要有这一页

  "有没有事要做"此前分散在四个页面：待审帖、待处理反馈、举报、备份/快照过期。
  结果只有两种状态：要么逐页翻，要么都不看。这一页把**该做的事**汇总成清单，
  侧栏再给一个总数角标 —— 一眼就知道今天要不要动手。

  ## 条目是后端按模块授权给的

  `GET /api/admin/todo/` 已按当前账号的模块过滤：编辑员看不到运维条目，
  无权限的条目**根本不出现**（不是显示 0）。所以这里不做任何权限判断，
  只负责渲染与跳转 —— 避免"前端判了一套、后端判了一套"的两份口径。
-->
<template>
  <div class="todo-view">
    <header class="todo-head">
      <div>
        <h2><i class="fas fa-list-check"></i> {{ t('adminTodo.title') }}</h2>
        <p class="todo-sub">{{ t('adminTodo.subtitle') }}</p>
      </div>
      <el-button plain :loading="loading" @click="load">
        <i class="fas fa-rotate"></i> {{ t('common.refresh') }}
      </el-button>
    </header>

    <el-skeleton v-if="loading && !items.length" :rows="3" animated />

    <el-alert v-else-if="errorText" type="error" :title="errorText" :closable="false" show-icon />

    <el-empty v-else-if="!items.length" :description="t('adminTodo.empty')">
      <template #description>
        <p class="todo-empty-title">{{ t('adminTodo.empty') }}</p>
        <p class="todo-empty-hint">{{ t('adminTodo.emptyHint') }}</p>
      </template>
    </el-empty>

    <div v-else class="todo-list">
      <!-- 第 582 批：先给一句汇总。只有一条待办时，页面大片留白会像"没加载出来" -->
      <p class="todo-summary">{{ t('adminTodo.summary', { total, kinds: items.length }) }}</p>
      <div v-for="item in items" :key="item.key" class="todo-item"
           :class="`is-${item.severity}`">
        <div class="todo-main">
          <div class="todo-title">
            <el-tag size="small" :type="tagType(item.severity)" effect="dark">
              {{ item.count }}
            </el-tag>
            <strong>{{ item.label }}</strong>
          </div>
          <p v-if="item.hint" class="todo-hint">{{ item.hint }}</p>
        </div>
        <el-button size="small" type="primary" plain @click="go(item.url)">
          {{ t('adminTodo.goHandle') }} <i class="fas fa-arrow-right"></i>
        </el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { useI18n } from '@/i18n';
import { formatApiError } from '@/api/http';
import { fetchAdminTodo } from '@/api/adminTodo';

const { t } = useI18n();
const router = useRouter();

const loading = ref(false);
const items = ref([]);
const total = ref(0);
const errorText = ref('');

//: 严重程度 → Element Plus 标签配色
const tagType = (severity) => ({
  danger: 'danger',
  warning: 'warning',
  info: 'info',
}[severity] || 'info');

const go = (url) => {
  if (url) router.push(url);
};

const load = async () => {
  loading.value = true;
  errorText.value = '';
  try {
    const data = await fetchAdminTodo();
    items.value = Array.isArray(data?.items) ? data.items : [];
    total.value = Number(data?.total || 0);
  } catch (error) {
    errorText.value = formatApiError(error, t('adminTodo.loadFailed'));
    items.value = [];
    total.value = 0;
  } finally {
    loading.value = false;
  }
};

onMounted(load);

// 供侧栏角标刷新后重新拉取（父组件通过 ref 调用）
defineExpose({ load });
</script>

<style scoped>
.todo-view {
  padding: 4px 0;
}
.todo-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}
.todo-head h2 {
  margin: 0 0 4px;
  font-size: 1.1rem;
}
.todo-sub {
  margin: 0;
  font-size: 0.82rem;
  color: var(--el-text-color-secondary, #909399);
}
.todo-summary {
  margin: 0 0 10px;
  font-size: 0.82rem;
  color: var(--el-text-color-secondary, #909399);
}

.todo-empty-title {
  margin: 0 0 4px;
  font-size: 0.95rem;
  color: var(--el-text-color-primary, #303133);
}

.todo-empty-hint {
  margin: 0;
  font-size: 0.8rem;
  color: var(--el-text-color-secondary, #909399);
}

.todo-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.todo-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 14px;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-left-width: 3px;
  border-radius: 8px;
  background: var(--el-fill-color-blank, #fff);
}
.todo-item.is-danger {
  border-left-color: var(--el-color-danger, #f56c6c);
}
.todo-item.is-warning {
  border-left-color: var(--el-color-warning, #e6a23c);
}
.todo-item.is-info {
  border-left-color: var(--el-color-info, #909399);
}
.todo-title {
  display: flex;
  align-items: center;
  gap: 8px;
}
.todo-hint {
  margin: 4px 0 0;
  font-size: 0.78rem;
  color: var(--el-text-color-secondary, #909399);
}
</style>
