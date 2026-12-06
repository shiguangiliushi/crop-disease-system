<!--
  全局搜索命令面板（第 576 批）

  ## 交互
  `Ctrl / ⌘ + K` 打开，`↑ ↓` 选结果，`Enter` 跳转，`Esc` 关闭。

  ## 安全前提
  结果**全部来自后端** `GET /api/admin/search/`，并按调用者权限裁剪
  （没有 `USER_ADMIN` 就搜不到用户、没有新闻模块就搜不到新闻）。
  前端不做任何"先拿到再过滤"的动作 —— 那等于把数据发到了没权限的人手里。
-->
<template>
  <el-dialog
    v-model="visible"
    :show-close="false"
    width="640px"
    top="12vh"
    class="cmd-dialog"
    :close-on-click-modal="true"
    @opened="focusInput"
  >
    <template #header>
      <div class="cmd-head">
        <i class="fas fa-magnifying-glass"></i>
        <input
          ref="inputEl"
          v-model="keyword"
          class="cmd-input"
          :placeholder="t('cmdSearch.placeholder')"
          @keydown.down.prevent="move(1)"
          @keydown.up.prevent="move(-1)"
          @keydown.enter.prevent="pickActive"
          @keydown.esc.prevent="close"
        />
        <el-tag v-if="loading" size="small" type="info">{{ t('cmdSearch.searching') }}</el-tag>
      </div>
    </template>

    <div class="cmd-body">
      <p v-if="!keyword.trim()" class="cmd-hint">{{ t('cmdSearch.hint') }}</p>
      <p v-else-if="!flat.length && !loading" class="cmd-hint">{{ t('cmdSearch.empty') }}</p>

      <template v-for="group in groups" :key="group.key">
        <div class="cmd-group-label">{{ group.label }}</div>
        <div
          v-for="(item, index) in group.items"
          :key="`${group.key}-${index}`"
          class="cmd-item"
          :class="{ 'is-active': isActive(group.key, index) }"
          @mouseenter="setActive(group.key, index)"
          @click="go(item.url)"
        >
          <div class="cmd-item-main">
            <div class="cmd-item-title">{{ item.title }}</div>
            <div v-if="item.subtitle" class="cmd-item-sub">{{ item.subtitle }}</div>
          </div>
          <i class="fas fa-arrow-right cmd-item-arrow"></i>
        </div>
      </template>
    </div>

    <template #footer>
      <div class="cmd-foot">
        <span><kbd>↑</kbd><kbd>↓</kbd> {{ t('cmdSearch.kbdMove') }}</span>
        <span><kbd>Enter</kbd> {{ t('cmdSearch.kbdOpen') }}</span>
        <span><kbd>Esc</kbd> {{ t('cmdSearch.kbdClose') }}</span>
      </div>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { useI18n } from '@/i18n';
import { searchAdmin } from '@/api/adminSearch';

const { t } = useI18n();
const router = useRouter();

const visible = ref(false);
const keyword = ref('');
const groups = ref([]);
const loading = ref(false);
const active = ref({ group: '', index: 0 });
const inputEl = ref(null);

let timer = null;
let lastQuery = '';

/** 扁平化用于键盘导航（顺序与渲染一致） */
const flat = computed(() => groups.value.flatMap((group) => (
  group.items.map((item, index) => ({ group: group.key, index, item }))
)));

const isActive = (group, index) => active.value.group === group && active.value.index === index;
const setActive = (group, index) => { active.value = { group, index }; };

const move = (step) => {
  if (!flat.value.length) return;
  const current = flat.value.findIndex((row) => isActive(row.group, row.index));
  const next = (current + step + flat.value.length) % flat.value.length;
  active.value = { group: flat.value[next].group, index: flat.value[next].index };
};

const pickActive = () => {
  const row = flat.value.find((entry) => isActive(entry.group, entry.index)) || flat.value[0];
  if (row) go(row.item.url);
};

const go = (url) => {
  if (!url) return;
  visible.value = false;
  router.push(url);
};

const close = () => { visible.value = false; };

const focusInput = () => {
  // 弹窗动画结束后再聚焦，否则 Safari 会把焦点丢掉
  setTimeout(() => inputEl.value?.focus(), 30);
};

const search = async (value) => {
  const q = value.trim();
  if (q.length < 2) {
    groups.value = [];
    return;
  }
  loading.value = true;
  try {
    const data = await searchAdmin(q);
    groups.value = data.groups || [];
    const first = groups.value[0];
    active.value = { group: first?.key || '', index: 0 };
  } catch {
    groups.value = [];   // 搜索失败静默：命令面板不该弹错误打断输入
  } finally {
    loading.value = false;
  }
};

// 输入防抖 200ms：每敲一个字母都打一次接口没有意义
watch(keyword, (value) => {
  if (value === lastQuery) return;
  lastQuery = value;
  clearTimeout(timer);
  timer = setTimeout(() => search(value), 200);
});

/** 打开时重置状态 */
watch(visible, (open) => {
  if (open) {
    keyword.value = '';
    groups.value = [];
    active.value = { group: '', index: 0 };
  }
});

/** 全局快捷键：Ctrl/⌘ + K */
const onKeydown = (event) => {
  const key = event.key.toLowerCase();
  if ((event.ctrlKey || event.metaKey) && key === 'k') {
    event.preventDefault();
    visible.value = !visible.value;
  }
};

onMounted(() => window.addEventListener('keydown', onKeydown));
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown);
  clearTimeout(timer);
});

defineExpose({ open: () => { visible.value = true; } });
</script>

<style scoped>
.cmd-head {
  display: flex;
  align-items: center;
  gap: 10px;
}
.cmd-input {
  flex: 1;
  border: none;
  outline: none;
  font-size: 1rem;
  background: transparent;
  color: var(--el-text-color-primary, #303133);
}
.cmd-body {
  max-height: 52vh;
  overflow-y: auto;
}
.cmd-hint {
  margin: 8px 0;
  font-size: 0.85rem;
  color: var(--el-text-color-secondary, #909399);
}
.cmd-group-label {
  margin: 10px 0 4px;
  font-size: 0.72rem;
  letter-spacing: 0.04em;
  color: var(--el-text-color-secondary, #909399);
}
.cmd-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
}
.cmd-item.is-active {
  background: var(--el-fill-color-light, #f5f7fa);
}
.cmd-item-title {
  font-size: 0.9rem;
}
.cmd-item-sub {
  font-size: 0.75rem;
  color: var(--el-text-color-secondary, #909399);
}
.cmd-item-arrow {
  font-size: 0.7rem;
  color: var(--el-text-color-placeholder, #b1b3b8);
}
.cmd-foot {
  display: flex;
  gap: 16px;
  font-size: 0.72rem;
  color: var(--el-text-color-secondary, #909399);
}
.cmd-foot kbd {
  margin-right: 4px;
  padding: 1px 5px;
  border: 1px solid var(--el-border-color, #dcdfe6);
  border-radius: 3px;
  font-size: 0.7rem;
}
</style>
