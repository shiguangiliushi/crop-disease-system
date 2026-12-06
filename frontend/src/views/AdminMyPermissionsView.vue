<!--
  我的权限（第 575 批）

  ## 解决什么问题

  编辑员登进后台会看到：有些按钮是灰的、有些页面根本没有、点进去有的还会 403。
  此前**没有任何地方解释为什么** —— 只能去翻 `docs/角色与权限矩阵.md`，而那本是给
  开发者看的。

  这一页直接回答三个问题：
    1. 我是什么角色？有哪些能力？
    2. 我被授权了哪些内容模块？（每个模块能做什么）
    3. 每个管理页我能不能进？不能进的原因是什么？

  ## 数据来源

  `GET /api/admin/my-permissions/` —— 后端复用 `role_matrix` 的同一份页面清单与
  `capabilities` 的唯一判定函数。前端**不重新判断权限**，只展示结论与原因，
  避免出现"页面说有权限、接口 403"的两份口径。
-->
<template>
  <div class="perms-view">
    <header class="perms-head">
      <div>
        <h2><i class="fas fa-user-shield"></i> {{ t('myPermissions.title') }}</h2>
        <p class="perms-sub">{{ t('myPermissions.subtitle') }}</p>
      </div>
      <el-button plain :loading="loading" @click="load">
        <i class="fas fa-rotate"></i> {{ t('common.refresh') }}
      </el-button>
    </header>

    <el-skeleton v-if="loading && !data" :rows="4" animated />
    <el-alert v-else-if="errorText" type="error" :title="errorText" :closable="false" show-icon />

    <template v-else-if="data">
      <!-- 身份与能力 -->
      <section class="perms-card">
        <h3>{{ t('myPermissions.identity') }}</h3>
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item :label="t('myPermissions.role')">
            {{ roleLabel(data.role, data.role_display, data.is_full_admin) }}
            <!-- 第 588 批：全权身份已在上面那行体现，这里不再重复打同一个标签 -->
            <el-tag v-if="data.is_full_admin && data.role !== 'ADMIN'" size="small" type="danger" effect="plain">
              {{ t('myPermissions.fullAdmin') }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item :label="t('myPermissions.capabilities')">
            <template v-if="data.capabilities.length">
              <el-tag v-for="cap in data.capabilities" :key="cap" size="small" class="cap-tag">
                {{ capLabel(cap) }}
              </el-tag>
            </template>
            <span v-else class="muted">{{ t('myPermissions.noCapability') }}</span>
          </el-descriptions-item>
        </el-descriptions>
      </section>

      <!-- 内容模块 -->
      <section class="perms-card">
        <h3>{{ t('myPermissions.modules') }}</h3>
        <p v-if="!data.content_modules.length" class="muted">{{ t('myPermissions.noModules') }}</p>
        <div v-for="module in data.content_modules" :key="module.key" class="module-row">
          <el-tag size="small" type="success" effect="plain">{{ moduleLabel(module.key) }}</el-tag>
          <span class="module-functions">{{ functionList(module).join(' · ') }}</span>
        </div>
      </section>

      <!-- 页面 -->
      <section class="perms-card">
        <h3>{{ t('myPermissions.pages') }}</h3>
        <el-table :data="data.pages" size="small" class="perms-table">
          <el-table-column :label="t('myPermissions.colPage')" min-width="180">
            <template #default="{ row }">{{ pageLabel(row) }}</template>
          </el-table-column>
          <el-table-column :label="t('myPermissions.colAccess')" width="110">
            <template #default="{ row }">
              <el-tag v-if="row.allowed" size="small" type="success" effect="plain">
                {{ t('myPermissions.allowed') }}
              </el-tag>
              <el-tag v-else size="small" type="info" effect="plain">
                {{ t('myPermissions.denied') }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column :label="t('myPermissions.colReason')" min-width="200">
            <template #default="{ row }">
              <span v-if="!row.allowed">{{ reasonText(row) }}</span>
              <span v-else class="muted">—</span>
            </template>
          </el-table-column>
        </el-table>
      </section>
    </template>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue';
import { useI18n } from '@/i18n';
import { formatApiError } from '@/api/http';
import { fetchMyPermissions } from '@/api/myPermissions';

const { t, locale } = useI18n();

const loading = ref(false);
const data = ref(null);
const errorText = ref('');

/**
 * 角色 → 当前语言文案（第 588 批）
 *
 * 两个坑：
 *   ① 后端 `role_display` 是 DB 里的英文 label，中文界面会漏英文；
 *   ② `role` 字段是"账号类型"，与"是否全权管理员"**不是一回事** ——
 *      superuser 的 `role` 可能还是默认的 `USER`，直接按 role 显示会出现
 *      「普通用户 + 全权管理员」两个标签自相矛盾的画面。
 * 所以：全权管理员优先按全权显示，其余按 role。
 */
const ROLE_KEYS = { ADMIN: 'myPermissions.roleAdmin', EDITOR: 'myPermissions.roleEditor', USER: 'myPermissions.roleUser' };
const roleLabel = (role, fallback, isFullAdmin = false) => {
  if (isFullAdmin) return t('myPermissions.fullAdmin');
  return ROLE_KEYS[role] ? t(ROLE_KEYS[role]) : (fallback || role || '');
};

//: 能力代码 → 人话（后端只回代码）
const capLabel = (cap) => ({
  CONTENT: t('myPermissions.capContent'),
  USER_ADMIN: t('myPermissions.capUserAdmin'),
  BROADCAST: t('myPermissions.capBroadcast'),
}[cap] || cap);

/**
 * 页面名（第 588 批）
 *
 * 文案 key 由后端 `PAGE_LABEL_KEYS` 下发 —— 这里**不再手抄一份 path→文案 映射**。
 * 之前前端自己维护映射，后端第 185 批删掉 `manage.health`、新增 `/admin/me` 之后，
 * 页面上就直接漏出原始路径与 `manage.health` 这种键名。
 * 找不到 key（后端新增了页面但前端还没翻译）时显示原路径，不做假翻译。
 */
const pageLabel = (row) => {
  const key = row?.label_key;
  if (key) {
    const text = t(key);
    if (text && text !== key) return text;
  }
  return row?.path || '';
};

//: 不能访问的原因：用后端给的结构化原因码 + i18n，英文界面不再漏中文
const reasonText = (row) => {
  if (row?.allowed) return '';
  if (row.reason_code === 'capability') {
    return t('myPermissions.reasonCapability', { cap: capLabel(row.reason_param) });
  }
  if (row.reason_code === 'module') {
    return t('myPermissions.reasonModule', { module: moduleLabel(row.reason_param) });
  }
  if (row.reason_code === 'full_admin') return t('myPermissions.reasonFullAdmin');
  return row?.reason || '';
};

//: 内容模块名（后端只回中文标签，这里按 key 取界面语言文案）
const MODULE_KEYS = {
  review: 'myPermissions.moduleReview',
  forum: 'myPermissions.moduleForum',
  news: 'myPermissions.moduleNews',
  pests: 'myPermissions.modulePests',
  feedback: 'myPermissions.moduleFeedback',
};

const moduleLabel = (key) => (MODULE_KEYS[key] ? t(MODULE_KEYS[key]) : (key || ''));

/**
 * 模块能做的事（第 588 批）
 *
 * 中文沿用后端从权限矩阵派生的 `functions`（**不手抄第二份**，表改了自动跟着变）。
 * 英文没有对应译文，这里给一句概述 —— 宁可概述，也不要在英文界面里直接漏中文。
 */
const FUNCTIONS_SUMMARY = {
  review: 'myPermissions.fnReview',
  forum: 'myPermissions.fnForum',
  news: 'myPermissions.fnNews',
  pests: 'myPermissions.fnPests',
  feedback: 'myPermissions.fnFeedback',
};

const functionList = (module) => {
  const summaryKey = FUNCTIONS_SUMMARY[module.key];
  if (locale.value === 'en' && summaryKey) {
    return [t(summaryKey)];
  }
  return module.functions || [];
};

const load = async () => {
  loading.value = true;
  errorText.value = '';
  try {
    data.value = await fetchMyPermissions();
  } catch (error) {
    errorText.value = formatApiError(error, t('myPermissions.loadFailed'));
    data.value = null;
  } finally {
    loading.value = false;
  }
};

onMounted(load);
</script>

<style scoped>
.perms-view {
  padding: 4px 0;
}
.perms-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}
.perms-head h2 {
  margin: 0 0 4px;
  font-size: 1.1rem;
}
.perms-sub {
  margin: 0;
  font-size: 0.82rem;
  color: var(--el-text-color-secondary, #909399);
}
.perms-card {
  margin-bottom: 16px;
}
.perms-card h3 {
  margin: 0 0 8px;
  font-size: 0.92rem;
}
.cap-tag {
  margin-right: 6px;
}
.module-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--el-border-color-lighter, #ebeef5);
}
.module-functions {
  font-size: 0.8rem;
  color: var(--el-text-color-secondary, #909399);
}
</style>
