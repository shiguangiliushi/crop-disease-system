<script setup>
/**
 * 管理后台外壳（第 117 批新增）
 * ============================================================================
 * 为什么要有它：
 *   第 116 批把**入口**分开了（农户 /login，管理员 /admin/login），但管理员登录后
 *   进来的仍是农户那套页面：主站顶栏（首页/识别/百科/历史…）+ 页脚（快速导航/农事工具
 *   /联系我们）+ 一条「管理」下拉。也就是"管理端 = 农户端 + 一个下拉菜单"，
 *   两边的信息在同一个屏幕里抢位置。
 *
 * 现在 `/admin/**` 走这一套独立外壳：
 *   · **左侧固定侧栏**：只放管理功能（数据看板 / 用户管理 / 内容审核 / 新闻管理 / 意见反馈），
 *     底部是「返回用户端」——管理端不再出现农户端的导购式导航；
 *   · **顶部条**：面包屑（管理后台 / 当前页）+ 语言切换 + 身份 + 退出登录（退出直接回
 *     管理员登录页，不回农户登录页）；
 *   · **内容区**：各管理页原样嵌进来（它们的 `.admin-hero` 页头继续用，所以这里不再重复大标题）。
 *
 * 怎么接进 App.vue：路由 meta 标 `adminArea: true`，App.vue 据此**不渲染**主站顶栏与页脚，
 * 并把 RouterView 包进本组件（见 App.vue 的 isAdminArea / .is-admin-area）。
 * 这样做而不是改路由成父子结构：路径、路由名、重定向全部保持不变，
 * 书签、外链与 E2E 用例里的 `/admin/users` 一律照旧。
 */
import { computed, onMounted, ref, watch } from 'vue';
import { RouterLink, useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '@/stores/auth';
import { useI18n } from '@/i18n';
import LanguageSwitcher from '@/components/LanguageSwitcher.vue';
import { fetchFeedbackStats } from '@/api/feedback';
import { fetchAdminTodo } from '@/api/adminTodo';   // 第 574 批：待办角标
import AdminCommandPalette from '@/components/AdminCommandPalette.vue';   // 第 576 批：全局搜索面板

const { t } = useI18n();

//: 第 576 批：命令面板引用（侧栏按钮与 Ctrl+K 都能唤起）
const palette = ref(null);
const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

/**
 * 侧栏导航。文案直接复用 `manage.*`（顶栏「管理」下拉用的就是这几个 key），
 * 免得同一个功能在"下拉里叫一个名、侧栏里叫另一个名"。
 *
 * 第 126 批：每一项带 `capability` —— 侧栏**只显示当前账号真能用的**。
 * 第 128 批：内容那几项再带 `module` —— 内容能力拆成了四个互不干扰的模块，
 * 只勾了「新闻管理」的编辑员不该看到「病害百科维护」。
 * 但这只是体验：直接输网址由路由守卫拦，真正拦住的是后端（403）。
 */
const navItems = [
  // 数据看板：只读、聚合数字（没有用户明细），任何能进后台的人都可看
  { to: '/admin/dashboard', icon: 'fas fa-chart-line', labelKey: 'manage.dashboard',
    capability: authStore.CAP_CONTENT },
  { to: '/admin/todo', icon: 'fas fa-list-check', labelKey: 'adminTodo.title',
    capability: authStore.CAP_CONTENT, badge: 'todo' },
  { to: '/admin/users', icon: 'fas fa-users-gear', labelKey: 'manage.users',
    capability: authStore.CAP_USER_ADMIN },
  // 第 172 批：识别记录（跨用户的全局视图）原先**单独占一项** —— 记录里带用户身份
  // 与用户上传的图片，所以走 USER_ADMIN 而不是内容能力。
  // 第 184 批：它已并入「用户管理」页的第二个页签（`/admin/users?tab=detections`），
  // 侧栏不再单列；能进这一页的人（USER_ADMIN）才能看到那个页签。
  // 第 183 批：「内容管理」—— 原来的「内容审核」「论坛管理」「评论管理」三项合并成一页
  // （页签：帖子 / 评论 / 举报）。三项本来就是同一件事的三个入口：都由
  // 「内容审核(review)」或「论坛交流(forum)」覆盖，用户在三个入口之间来回找。
  // ⚠️ 一个相关模块都没有的人**看不到这一项**（modules 过滤），与后端一致。
  { to: '/admin/content', icon: 'fas fa-layer-group', labelKey: 'manage.content',
    capability: authStore.CAP_CONTENT,
    modules: [authStore.MODULE_REVIEW, authStore.MODULE_FORUM] },
  // 第 185 批：「系统」—— 第 157 批的「系统健康」与第 148 批的「操作日志」合并成
  // **一项 + 两个页签**（`/admin/health?tab=health|audit`）。两项本来就是同一档：
  // 系统健康会暴露服务器路径与部署细节，操作日志显示"谁对谁做了什么"，
  // 都**仅全权管理员**可见（后端 `is_full_admin`，见 role_matrix.py 的 FULL_ADMIN_PAGES）。
  // 第 186 批：第 140 批单独占一项的「版块管理」也并进这一页（第三个页签），侧栏
  // 不再单列 —— 于是这一项的可见条件从 `fullAdminOnly` 放宽成
  // "**全权管理员 或 BROADCAST**"。
  // 怎么表达的：`capability: CAP_BROADCAST` —— 后端 `capabilities.has_capability()`
  // 对全权管理员**恒返回 True**（三项能力全给），所以它对管理员同样成立；
  // 而页签级别仍按权限画（BROADCAST 的人只看得到「版块管理」，
  // 系统健康 / 操作日志两个页签不画给他，见 AdminSystemHubView 的 tabs）。
  { to: '/admin/health', icon: 'fas fa-heart-pulse', labelKey: 'manage.system',
    capability: authStore.CAP_BROADCAST },
  // 第 228 批：「助手质量」看板 —— 与系统 / 操作日志同一档（仅全权管理员）。
  // 为什么单列成一项而不是塞进「系统」的页签：它回答的是**产品问题**（哪类问题答不上来、
  // 用户说没用时在说什么），和"服务器健不健康"不是同一类事，混在一页里两边都看不清。
  { to: '/admin/assistant', icon: 'fas fa-robot', labelKey: 'manage.assistant',
    capability: authStore.CAP_BROADCAST, fullAdminOnly: true },
  { to: '/admin/news', icon: 'fas fa-newspaper', labelKey: 'manage.news',
    capability: authStore.CAP_CONTENT, module: authStore.MODULE_NEWS },
  // 第 122 批：病害百科维护（原来长在农户端百科页上，现在归这里）
  { to: '/admin/pests', icon: 'fas fa-book-medical', labelKey: 'manage.pests',
    capability: authStore.CAP_CONTENT, module: authStore.MODULE_PESTS },
  { to: '/admin/feedback', icon: 'fas fa-comment-dots', labelKey: 'manage.feedback',
    capability: authStore.CAP_CONTENT, module: authStore.MODULE_FEEDBACK, badge: 'feedback' },
  // 第 140 批的「版块管理」原先是这里的一项（BROADCAST）。
  // 第 186 批：它已成为「系统」页的**版块管理页签**（`/admin/health?tab=boards`），
  // 侧栏不再单列 —— 与第 183/184 批对「内容管理」「用户管理」的处理一致：
  // 一个功能只留一个入口。旧地址 `/admin/boards` 仍可访问（路由重定向到该页签）。
];

/**
 * 当前账号看得见的导航项（先按能力、再按内容模块过滤，顺序不变）
 *
 * 第 128 批：`module` 只对内容那几项有意义 —— 用户管理靠 USER_ADMIN，
 * 看板不带 module（任何能进后台的人都该有个落脚页，否则"只勾一块"的编辑员
 * 登录后会落在空白侧栏上）。
 */
/**
 * 待处理反馈数（第 226 批 · P2-10）
 *
 * 只在**有 feedback 模块**时拉：`/feedback/stats/` 的权限是 IsFeedbackEditor，
 * 没有该模块的账号会拿到 403 —— 那时不该在控制台里刷红。
 * 拉不到就保持 0（角标不显示），这是"锦上添花"的信息，不能影响后台可用性。
 */
const pendingFeedback = ref(0);

//: vite.config.ts 的 define 注入；未定义时（如单元测试）回落 dev
const appVersion = typeof __APP_VERSION__ === 'string' ? __APP_VERSION__ : 'dev';

//: 第 574 批：待办总数（侧栏角标）。编辑员看自己模块，全权管理员看全部
const todoTotal = ref(0);

const fetchTodoTotal = async () => {
  if (!authStore.hasCapability(authStore.CAP_CONTENT)) return;
  try {
    const data = await fetchAdminTodo();
    todoTotal.value = Number(data?.total || 0);
  } catch {
    todoTotal.value = 0;   // 角标失败不该打扰使用
  }
};

/** 导航项角标数字（0 = 不渲染） */
const badgeCount = (item) => {
  if (item.badge === 'feedback') return pendingFeedback.value;
  if (item.badge === 'todo') return todoTotal.value;
  return 0;
};

const badgeTitle = (item) => (item.badge === 'todo'
  ? t('adminTodo.badgeHint', { count: todoTotal.value })
  : t('adminLayout.feedbackBadgeHint', { count: pendingFeedback.value }));

const fetchPendingFeedback = async () => {
  if (!authStore.hasCapability(authStore.CAP_CONTENT)) return;
  if (!authStore.hasContentModule(authStore.MODULE_FEEDBACK)) return;
  try {
    const data = await fetchFeedbackStats({ status: 'pending' });
    pendingFeedback.value = Number(data?.total || 0);
  } catch {
    pendingFeedback.value = 0;
  }
};

const visibleNavItems = computed(() => navItems.filter((item) => {
  if (!authStore.hasCapability(item.capability)) return false;
  if (item.module && !authStore.hasContentModule(item.module)) return false;
  // 第 151 批：多模块项（论坛管理 / 评论管理）—— 任一命中即可见
  if (item.modules && !item.modules.some(m => authStore.hasContentModule(m))) return false;
  // 第 148 批：只给全权管理员看的入口（操作日志）
  if (item.fullAdminOnly && !authStore.isAdmin) return false;
  return true;
}));

/**
 * 第 553 批：点「意见反馈」时把**角标的口径**带进页面。
 *
 * 角标数的是"全站待处理"（`/feedback/stats/?status=pending`），而反馈页的列表
 * 跟随当前筛选 —— 两者不同源时就会出现"角标 31、列表 0 条"，看着像统计坏了。
 * 这里让点击直接落到 `?status=pending`：角标数什么，列表就显示什么。
 *
 * ⚠️ 已经在该页时**不动地址栏**：否则用户正筛着"类型=bug"，点一下侧栏
 *    就会被重置成"只看待处理"，他刚才的筛选白选了。
 */
const navTarget = (item) => {
  if (item.to !== '/admin/feedback' || pendingFeedback.value <= 0) return item.to;
  if (route.path === item.to) return item.to;
  return { path: item.to, query: { status: 'pending' } };
};

/** 当前页名：优先用侧栏里那一条的文案，取不到再退回（不会露出 key 本身） */
const currentLabel = computed(() => {
  const hit = navItems.find((item) => route.path === item.to || route.path.startsWith(`${item.to}/`));
  return hit ? t(hit.labelKey) : t('adminLayout.title');
});

const userInitial = computed(() => (authStore.user?.username || '?').slice(0, 1).toUpperCase());

// 第 126 批：删掉了原来的 `isAdminUser`（身份标签改用下面的 roleLabel）。
// 这个页面里凡是与"能做什么"有关的显示都应当走 capabilities ——
// 留一个"是不是全权管理员"的 computed 只会让下一个人继续拿它当权限判断。

/**
 * 身份标签（第 126 批）
 *
 * 以前只有"管理员 / 普通用户"两种，因为能进后台的只有全权管理员；
 * 现在信息编辑员也能进，标签要如实显示 —— 否则编辑员会以为自己是管理员，
 * 然后困惑于"为什么没有用户管理"。
 */
const roleLabel = computed(() => {
  if (authStore.hasCapability(authStore.CAP_USER_ADMIN)) return t('adminLayout.roleAdmin');
  if (authStore.hasCapability(authStore.CAP_CONTENT)) return t('adminLayout.roleEditor');
  return t('adminLayout.roleUser');
});

// 窄屏抽屉：<1024px 时侧栏收起来，点顶部条的菜单键展开
const drawerOpen = ref(false);
onMounted(fetchPendingFeedback);
onMounted(fetchTodoTotal);

watch(() => route.fullPath, () => {
  drawerOpen.value = false;
  //: 第 226 批：从反馈页回来时角标要跟着更新（刚处理完的那几条不该还算"待处理"）
  fetchPendingFeedback();
  fetchTodoTotal();
});

// ============================================================================
// 侧栏折叠（第 117 批）
// ----------------------------------------------------------------------------
// 为什么需要：侧栏占了 236px，而「用户管理」那张表各列的 min-width 加起来就有
// 1406px —— 1440 这类常见笔记本宽度下表格会被挤到横向滚动（实测：内容区 1122px
// vs 表格 1406px，固定的「操作」列会盖住「注册时间」）。
// 折叠成图标栏（68px）能把 168px 还给内容；1600px 以上折叠后整张表放得下。
// 选择记在 localStorage：管理员的选择不该每次进后台都重置。
// ============================================================================
const COLLAPSE_KEY = 'admin_sidebar_collapsed';
const collapsed = ref(false);

try {
  collapsed.value = localStorage.getItem(COLLAPSE_KEY) === '1';
} catch {
  /* 隐私模式下 localStorage 可能不可用，忽略：默认展开 */
}

const toggleCollapsed = () => {
  collapsed.value = !collapsed.value;
  try {
    localStorage.setItem(COLLAPSE_KEY, collapsed.value ? '1' : '0');
  } catch {
    /* 存不了就算了，本次会话仍然生效 */
  }
};

const handleLogout = async () => {
  // 管理端退出后回**管理员登录页**（第 117 批给 logout 加了第二参数，
  // 默认仍是农户登录页，主站那边行为不变）
  await authStore.logout(router, '/admin/login');
};
</script>

<template>
  <div class="admin-console">
    <!-- 左侧导航（可折叠成图标栏，见 script 里的说明） -->
    <aside class="admin-sidebar" :class="{ 'is-open': drawerOpen, 'is-collapsed': collapsed }">
      <RouterLink to="/admin/dashboard" class="admin-brand" :title="t('adminLayout.title')">
        <span class="admin-brand-badge"><i class="fas fa-user-shield"></i></span>
        <span class="admin-brand-text">
          <strong>{{ t('adminLayout.title') }}</strong>
          <em>{{ t('adminLayout.subtitle') }}</em>
        </span>
      </RouterLink>

      <nav class="admin-nav">
        <RouterLink
          v-for="item in visibleNavItems"
          :key="item.to"
          :to="navTarget(item)"
          class="admin-nav-item"
          :title="collapsed ? t(item.labelKey) : ''"
        >
          <i :class="item.icon"></i>
          <span>{{ t(item.labelKey) }}</span>
          <!--: ⚠️ 第 226 批（P2-10）：待处理反馈角标。
               改前"意见反馈"和其他菜单长得一模一样，新反馈被旧条目淹没，
               管理员得主动点进去才知道有没有新东西。 -->
          <!-- 角标恒为"全站待处理"，与列表当前筛选无关；hover 说清楚，
               免得被当成"列表里应该有这么多条" -->
          <!-- 第 574 批：角标通用化（feedback 用待处理反馈数，todo 用待办总数） -->
          <span v-if="badgeCount(item) > 0" class="admin-nav-badge" :title="badgeTitle(item)">
            {{ badgeCount(item) }}
          </span>
        </RouterLink>
      </nav>

      <!-- 第 575 批：我的权限（任何能进后台的人都能看；不参与角色矩阵的页面校验） -->
      <RouterLink to="/admin/me" class="admin-me-link">
        <i class="fas fa-user-shield"></i>
        <span>{{ t('myPermissions.title') }}</span>
      </RouterLink>

      <!-- 第 576 批：全局搜索入口（Ctrl/⌘ + K 也能唤起） -->
      <button type="button" class="admin-search-trigger" @click="palette?.open()">
        <i class="fas fa-magnifying-glass"></i>
        <span>{{ t('cmdSearch.trigger') }}</span>
        <kbd>Ctrl K</kbd>
      </button>

      <div class="admin-sidebar-foot">
        <RouterLink to="/" class="admin-exit" :title="t('adminLayout.backToSite')">
          <i class="fas fa-arrow-up-right-from-square"></i>
          <span>{{ t('adminLayout.backToSite') }}</span>
        </RouterLink>
        <p class="admin-sidebar-hint">{{ t('adminLayout.sidebarHint') }}</p>
        <!-- 构建版本：排查"线上是不是旧构建"用，只出现在管理端 -->
        <p class="admin-build-version" :title="t('adminLayout.buildVersionHint')">
          {{ t('adminLayout.buildVersion', { version: appVersion }) }}
        </p>
      </div>
    </aside>

    <!-- 窄屏：抽屉遮罩 -->
    <div v-if="drawerOpen" class="admin-drawer-mask" @click="drawerOpen = false"></div>

    <!-- 第 576 批：全局搜索面板（本身处理 Ctrl/⌘+K） -->
    <AdminCommandPalette ref="palette" />

    <div class="admin-body">
      <header class="admin-topbar">
        <button
          type="button"
          class="admin-burger"
          :aria-label="t('adminLayout.menu')"
          :title="t('adminLayout.menu')"
          @click="drawerOpen = !drawerOpen"
        >
          <i class="fas fa-bars"></i>
        </button>

        <!-- 折叠/展开侧栏（窄屏用抽屉，这个键只在 ≥1025px 出现） -->
        <button
          type="button"
          class="admin-collapse"
          :aria-label="collapsed ? t('adminLayout.expandSidebar') : t('adminLayout.collapseSidebar')"
          :title="collapsed ? t('adminLayout.expandSidebar') : t('adminLayout.collapseSidebar')"
          @click="toggleCollapsed"
        >
          <i :class="collapsed ? 'fas fa-angles-right' : 'fas fa-angles-left'"></i>
        </button>

        <nav class="admin-crumb" :aria-label="t('adminLayout.title')">
          <RouterLink to="/admin/dashboard" class="admin-crumb-root">{{ t('adminLayout.title') }}</RouterLink>
          <i class="fas fa-angle-right admin-crumb-sep" aria-hidden="true"></i>
          <span class="admin-crumb-current">{{ currentLabel }}</span>
        </nav>

        <div class="admin-topbar-actions">
          <!-- 第 636 批：全局「问助手」入口（仅全权管理员；source=global_entry 用于入口归因） -->
          <RouterLink
            v-if="authStore.isAdmin"
            :to="{ path: '/admin/health', query: { tab: 'assistant', source: 'global_entry' } }"
            class="admin-ask-assistant"
            :title="t('adminLayout.askAssistantHint')"
          >
            <i class="fas fa-comments"></i>
            <span>{{ t('adminLayout.askAssistant') }}</span>
          </RouterLink>

          <LanguageSwitcher />

          <span class="admin-who" :title="authStore.user?.username || ''">
            <img
              v-if="authStore.user?.avatar"
              :src="authStore.user.avatar"
              :alt="authStore.user?.username || ''"
              class="admin-who-avatar-img"
            >
            <span v-else class="admin-who-avatar">{{ userInitial }}</span>
            <span class="admin-who-text">
              <strong>{{ authStore.user?.username }}</strong>
              <em>{{ roleLabel }}</em>
            </span>
          </span>

          <button type="button" class="admin-logout" :title="t('app.logout')" @click="handleLogout">
            <i class="fas fa-right-from-bracket"></i>
            <span>{{ t('app.logout') }}</span>
          </button>
        </div>
      </header>

      <main class="admin-content">
        <slot />
      </main>
    </div>
  </div>
</template>

<style scoped>
.admin-console {
  display: flex;
  align-items: stretch;
  width: 100%;
  min-height: 100vh;
  background: var(--ink-50, #f8fbf9);
}

/* ---------- 左侧导航 ---------- */
.admin-sidebar {
  flex: 0 0 236px;
  width: 236px;
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 20px 16px 18px;
  color: rgba(255, 255, 255, 0.86);
  background: linear-gradient(180deg, #0d3f2c 0%, #123a29 60%, #0e3424 100%);
  position: sticky;
  top: 0;
  height: 100vh;
  box-sizing: border-box;
  z-index: 40;
}

.admin-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 8px 16px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.12);
  text-decoration: none;
}

.admin-brand-badge {
  flex: 0 0 auto;
  width: 36px;
  height: 36px;
  display: grid;
  place-items: center;
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.14);
  color: #b7e6cb;
  font-size: 15px;
}

.admin-brand-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.admin-brand-text strong {
  font-size: 15px;
  font-weight: 800;
  color: #fff;
  letter-spacing: 0.3px;
}

.admin-brand-text em {
  font-style: normal;
  font-size: 11.5px;
  color: rgba(255, 255, 255, 0.55);
  letter-spacing: 0.4px;
}

/*: 第 226 批（P2-10）：待处理反馈角标 —— 让"有新东西"在侧栏就能看见 */
.admin-nav-badge {
  margin-left: auto;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  box-sizing: border-box;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 9px;
  background: #e5484d;
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
}

.admin-nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.admin-nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  color: rgba(255, 255, 255, 0.78);
  font-size: 14px;
  font-weight: 600;
  text-decoration: none;
  transition: background 0.2s ease, color 0.2s ease, transform 0.2s ease;
}

.admin-nav-item i {
  width: 18px;
  text-align: center;
  font-size: 14px;
  color: rgba(255, 255, 255, 0.6);
  transition: color 0.2s ease;
}

.admin-nav-item:hover {
  background: rgba(255, 255, 255, 0.1);
  color: #fff;
}

.admin-nav-item.router-link-active {
  background: rgba(255, 255, 255, 0.16);
  color: #fff;
  box-shadow: inset 3px 0 0 #7ddca8;
}

.admin-nav-item.router-link-active i {
  color: #b7e6cb;
}

.admin-sidebar-foot {
  border-top: 1px solid rgba(255, 255, 255, 0.12);
  padding-top: 14px;
}

.admin-exit {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 12px;
  border-radius: 10px;
  border: 1px solid rgba(255, 255, 255, 0.2);
  color: rgba(255, 255, 255, 0.85);
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  transition: background 0.2s ease, border-color 0.2s ease;
}

.admin-exit:hover {
  background: rgba(255, 255, 255, 0.12);
  border-color: rgba(255, 255, 255, 0.34);
  color: #fff;
}

.admin-build-version {
      margin: 4px 0 0;
      font-size: 0.7rem;
      color: var(--el-text-color-placeholder, #b1b3b8);
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    }

    .admin-sidebar-hint {
  margin: 10px 2px 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: rgba(255, 255, 255, 0.45);
}

/* ---------- 侧栏底部：我的权限 / 全局搜索 / 返回用户端 ---------- */
/* 第 581 批：这两个块此前**从来没有被写进样式**（加代码时判断条件看的是模板里的类名，
   于是 CSS 一直没加上），结果搜索按钮在深绿侧栏上渲染成"白底黑字"的一块补丁。 */
.admin-me-link {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 10px 12px 0;
  padding: 8px 10px;
  border-radius: var(--radius-sm, 8px);
  font-size: 0.82rem;
  color: rgba(255, 255, 255, 0.72);
  text-decoration: none;
  transition: background 0.15s ease, color 0.15s ease;
}

.admin-me-link:hover,
.admin-me-link.router-link-active {
  background: rgba(255, 255, 255, 0.08);
  color: #fff;
}

.admin-search-trigger {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 8px 12px 0;
  padding: 8px 10px;
  border: 1px solid rgba(255, 255, 255, 0.18);
  border-radius: var(--radius-sm, 8px);
  background: rgba(255, 255, 255, 0.06);
  font-size: 0.8rem;
  color: rgba(255, 255, 255, 0.78);
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
}

.admin-search-trigger:hover {
  background: rgba(255, 255, 255, 0.12);
  border-color: rgba(255, 255, 255, 0.3);
  color: #fff;
}

.admin-search-trigger kbd {
  margin-left: auto;
  padding: 0 4px;
  border: 1px solid rgba(255, 255, 255, 0.25);
  border-radius: 3px;
  font-size: 0.68rem;
  color: rgba(255, 255, 255, 0.7);
}

/* ---------- 右半：顶部条 + 内容 ---------- */
.admin-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.admin-topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  height: 62px;
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 0 22px;
  background: rgba(255, 255, 255, 0.94);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border, #e2ebe5);
}

.admin-burger {
  display: none;
  width: 36px;
  height: 36px;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--border, #e2ebe5);
  border-radius: 10px;
  background: #fff;
  color: var(--ink-600, #566b60);
  font-size: 15px;
  cursor: pointer;
}

.admin-collapse {
  display: inline-flex;
  width: 32px;
  height: 32px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--border, #e2ebe5);
  border-radius: 9px;
  background: #fff;
  color: var(--ink-500, #78897f);
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s ease;
}

.admin-collapse:hover {
  border-color: var(--brand-300, #93cdad);
  background: var(--brand-50, #f1f9f4);
  color: var(--brand-700, #1f6343);
}

.admin-crumb {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  font-size: 13.5px;
  color: var(--ink-400, #9dada5);
}

.admin-crumb i {
  font-size: 10px;
}

.admin-crumb-root {
  color: var(--ink-500, #78897f);
  text-decoration: none;
}

.admin-crumb-root:hover {
  color: var(--brand-700, #1f6343);
}

.admin-crumb-current {
  font-weight: 700;
  color: var(--ink-800, #24352c);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.admin-topbar-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.admin-who {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 5px 12px 5px 6px;
  border-radius: var(--radius-pill, 999px);
  background: var(--ink-50, #f8fbf9);
  border: 1px solid var(--border, #e2ebe5);
}

.admin-who-avatar,
.admin-who-avatar-img {
  width: 28px;
  height: 28px;
  flex: 0 0 auto;
  border-radius: 50%;
  display: grid;
  place-items: center;
  object-fit: cover;
  background: var(--gradient-brand, linear-gradient(135deg, #3d9a68, #1f6343));
  color: #fff;
  font-size: 13px;
  font-weight: 700;
}

.admin-who-text {
  display: flex;
  flex-direction: column;
  line-height: 1.25;
  min-width: 0;
}

.admin-who-text strong {
  font-size: 13px;
  font-weight: 700;
  color: var(--ink-800, #24352c);
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.admin-who-text em {
  font-style: normal;
  font-size: 11px;
  color: var(--ink-400, #9dada5);
}

/* 第 636 批：顶栏全局「问助手」入口（绿色主按钮，区别于普通操作） */
.admin-ask-assistant {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 8px 14px;
  border-radius: var(--radius-pill, 999px);
  background: #1f7a57;
  color: #fff;
  font-size: 0.82rem;
  font-weight: 600;
  text-decoration: none;
  white-space: nowrap;
  transition: background 0.15s ease;
}

.admin-ask-assistant:hover {
  background: #166246;
  color: #fff;
}

@media (max-width: 720px) {
  .admin-ask-assistant {
    padding: 8px 10px;
  }

  .admin-ask-assistant span {
    display: none;
  }
}

.admin-logout {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 8px 14px;
  border: 1px solid var(--border, #e2ebe5);
  border-radius: var(--radius-pill, 999px);
  background: #fff;
  color: var(--ink-600, #566b60);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.admin-logout:hover {
  border-color: #f0c9c9;
  background: #fdf5f5;
  color: #c0392b;
}

.admin-content {
  flex: 1;
  min-width: 0;
  padding: 18px 18px 36px;
}

/* 抽屉遮罩（只在窄屏出现） */
.admin-drawer-mask {
  display: none;
}

/* ---------- 折叠态：只留图标（把宽度还给表格） ---------- */
.admin-sidebar.is-collapsed {
  flex-basis: 68px;
  width: 68px;
  padding-left: 10px;
  padding-right: 10px;
  align-items: center;
}

.admin-sidebar.is-collapsed .admin-brand {
  justify-content: center;
  padding-left: 0;
  padding-right: 0;
}

.admin-sidebar.is-collapsed .admin-brand-text,
.admin-sidebar.is-collapsed .admin-nav-item span,
.admin-sidebar.is-collapsed .admin-exit span,
.admin-sidebar.is-collapsed .admin-sidebar-hint {
  display: none;
}

.admin-sidebar.is-collapsed .admin-nav {
  width: 100%;
}

.admin-sidebar.is-collapsed .admin-nav-item {
  justify-content: center;
  padding: 11px 0;
}

.admin-sidebar.is-collapsed .admin-nav-item i {
  width: auto;
  font-size: 16px;
}

.admin-sidebar.is-collapsed .admin-exit {
  justify-content: center;
  padding: 9px 0;
}

.admin-sidebar.is-collapsed .admin-sidebar-foot {
  width: 100%;
}

/* ---------- 窄屏：侧栏收成抽屉 ---------- */
@media (max-width: 1024px) {
  .admin-sidebar {
    position: fixed;
    top: 0;
    left: 0;
    height: 100vh;
    transform: translateX(-100%);
    transition: transform 0.25s ease;
    box-shadow: 0 18px 40px rgba(9, 40, 27, 0.3);
  }

  .admin-sidebar.is-open {
    transform: translateX(0);
  }

  /* 窄屏一律用抽屉 + 完整侧栏：折叠键在这里没有意义 */
  .admin-sidebar.is-collapsed {
    flex-basis: 236px;
    width: 236px;
    padding-left: 16px;
    padding-right: 16px;
    align-items: stretch;
  }

  .admin-sidebar.is-collapsed .admin-brand {
    justify-content: flex-start;
    padding-left: 8px;
    padding-right: 8px;
  }

  .admin-sidebar.is-collapsed .admin-brand-text,
  .admin-sidebar.is-collapsed .admin-nav-item span,
  .admin-sidebar.is-collapsed .admin-exit span,
  .admin-sidebar.is-collapsed .admin-sidebar-hint {
    display: initial;
  }

  .admin-sidebar.is-collapsed .admin-brand-text {
    display: flex;
  }

  .admin-sidebar.is-collapsed .admin-nav-item {
    justify-content: flex-start;
    padding: 10px 12px;
  }

  .admin-sidebar.is-collapsed .admin-nav-item i {
    width: 18px;
  }

  .admin-sidebar.is-collapsed .admin-exit {
    justify-content: flex-start;
    padding: 9px 12px;
  }

  .admin-collapse {
    display: none;
  }

  .admin-drawer-mask {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 35;
    background: rgba(12, 32, 23, 0.42);
  }

  .admin-burger {
    display: inline-flex;
  }

  .admin-content {
    padding: 14px 12px 30px;
  }
}

@media (max-width: 720px) {
  .admin-who-text {
    display: none;
  }

  .admin-logout span {
    display: none;
  }

  .admin-logout {
    padding: 8px 11px;
  }
}
/* 586-ADMIN-MOBILE */
@media (max-width: 640px) {
  /* 面包屑只留当前页：原来"管理后台 > 用户…"被挤成两行 */
  .admin-crumb-root,
  .admin-crumb-sep {
    display: none;
  }

  .admin-crumb {
    min-width: 0;
  }

  .admin-topbar {
    height: 54px;
    padding: 0 10px;
    gap: 6px;
  }

  .admin-topbar-actions {
    gap: 4px;
  }

  .admin-content {
    padding: 12px;
  }
}
</style>
