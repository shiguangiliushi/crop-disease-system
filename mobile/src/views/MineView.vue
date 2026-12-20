<template>
  <div class="page mine-page">

    <div class="page-pad">
      <!-- 未登录：不弹回登录页，就地引导（点"我的"多半只是想看看有没有登录） -->
      <!-- 第 439 批：**游客也走这一块** —— 试用账号没有资料可看，
           显示 `guest_ab12cd34` 这种用户名只会让人以为注册成功了。 -->
      <div v-if="!auth.isAuthenticated || auth.isGuest" class="card guest-card">
        <span class="avatar avatar--guest">?</span>
        <div>
          <p class="guest-name">{{ auth.isGuest ? t('guest.badge') : t('mine.guest') }}</p>
          <p class="muted">{{ auth.isGuest ? t('mine.guestTrialHint') : t('mine.guestHint') }}</p>
        </div>
        <van-button
          size="small"
          round
          type="primary"
          @click="router.push(auth.isGuest ? '/register' : '/login')"
        >
          {{ auth.isGuest ? t('guest.register') : t('mine.goLogin') }}
        </van-button>
      </div>

      <div v-else class="card user-card">
        <img v-if="avatarUrl" class="avatar" :src="avatarUrl" :alt="auth.username" />
        <span v-else class="avatar avatar--text">{{ initial }}</span>
        <div class="user-body">
          <p class="user-name">{{ auth.username }}</p>
          <van-tag :type="auth.isAdmin ? 'primary' : 'default'" size="medium">
            {{ auth.isAdmin ? t('mine.admin') : t('mine.user') }}
          </van-tag>
        </div>
      </div>

      <!-- 第 637 批：田间四指标 —— 识别 / 待同步 / 我的反馈 / 未读通知；不再显示没有入口的发帖数、积分 -->
      <div v-if="auth.isAuthenticated" class="card stats-card">
        <div class="stat">
          <strong>{{ stats.detections }}</strong>
          <span>{{ t('mine.detections') }}</span>
        </div>
        <div class="stat">
          <strong>{{ stats.pendingSync }}</strong>
          <span>{{ t('mine.pendingSync') }}</span>
        </div>
        <div class="stat">
          <strong>{{ stats.feedback }}</strong>
          <span>{{ t('mine.myFeedback') }}</span>
        </div>
        <div class="stat">
          <strong>{{ unread }}</strong>
          <span>{{ t('mine.unread') }}</span>
        </div>
      </div>
      <RouterLink
        v-if="auth.isAuthenticated && !auth.isGuest && stats.replied > 0"
        to="/feedback/mine"
        class="reply-hint"
      >
        <i class="bi bi-chat-left-text"></i>
        <span>{{ t('mine.repliesHint', { count: stats.replied }) }}</span>
        <em>{{ t('mine.viewReplies') }} ›</em>
      </RouterLink>

      <van-cell-group inset class="cells">
        <van-cell
          :title="t('mine.language')"
          :value="currentLocaleLabel"
          is-link
          @click="showLanguageSheet = true"
        />
        <van-cell
          v-if="auth.isAuthenticated && !auth.isGuest"
          :title="t('notify.title')"
          :value="unread ? String(unread) : ''"
          is-link
          to="/notifications"
        />
        <van-cell
          v-if="auth.isAuthenticated && !auth.isGuest"
          :title="t('profileEdit.title')"
          is-link
          to="/profile/edit"
        />
        <van-cell
          v-if="auth.isAuthenticated && !auth.isGuest"
          :title="t('feedbackForm.title')"
          is-link
          to="/feedback"
        />
        <van-cell
          v-if="auth.isAuthenticated && !auth.isGuest"
          :title="t('myFeedback.title')"
          is-link
          to="/feedback/mine"
        />
        <van-cell :title="t('mine.about')" is-link @click="showAbout = true" />
        <van-cell v-if="auth.isAuthenticated" :title="t('history.title')" is-link to="/history" />
      </van-cell-group>

      <div v-if="auth.isAuthenticated && !auth.isGuest" class="logout-box">
        <van-button block round plain type="danger" @click="confirmLogout">{{ t('mine.logout') }}</van-button>
        <!--
          第 95 批：注销账号
          移动端此前**完全没有注销入口**（桌面端也没有，第 95 批一起补的）。
          移动端用户想注销只能找管理员 —— 而隐私政策写的是"可申请注销"，
          所以这里必须给一个自助入口。
        -->
        <van-button block round plain class="danger-link" @click="confirmDeleteAccount">
          {{ t('mine.deleteAccount') }}
        </van-button>
      </div>

      <p class="version muted">{{ t('mine.version') }} {{ APP_VERSION }}</p>
      <!-- 第 638 批：手机用户想用完整桌面版时的逃生口（写偏好，回首页不再被自动送去 /m/） -->
      <p class="desktop-version">
        <a href="/?desktop=1" @click="preferDesktop">{{ t('mine.desktopVersion') }}</a>
      </p>
    </div>

    <van-action-sheet
      v-model:show="showLanguageSheet"
      :actions="languageActions"
      :cancel-text="t('common.cancel')"
      @select="onSelectLanguage"
    />

    <van-dialog
      v-model:show="showAbout"
      :title="t('mine.about')"
      :message="t('mine.aboutDesc')"
      show-cancel-button
      :confirm-button-text="t('common.confirm')"
      :cancel-button-text="t('common.cancel')"
    />

    <!--
      注销账号确认（第 95 批）
      用 `before-close` 而不是 `@confirm`：注销可能失败（密码错），
      失败时**不能**把弹窗关掉 —— 否则用户以为删成功了，其实没有。
    -->
    <van-dialog
      v-model:show="deleteDialog"
      :title="t('mine.deleteAccount')"
      :show-cancel-button="true"
      :confirm-button-text="t('mine.deleteAccountConfirm')"
      :cancel-button-text="t('common.cancel')"
      :before-close="onDeleteDialogClose"
    >
      <div class="delete-dialog-body">
        <p class="delete-warn">{{ t('mine.deleteAccountWarning') }}</p>
        <ul class="delete-list">
          <li>{{ t('mine.deleteAccountItem1') }}</li>
          <li>{{ t('mine.deleteAccountItem2') }}</li>
          <li>{{ t('mine.deleteAccountItem3') }}</li>
        </ul>
        <van-field
          v-model="deletePassword"
          type="password"
          :label="t('mine.deleteAccountPassword')"
          :placeholder="t('mine.deleteAccountPasswordPlaceholder')"
        />
      </div>
    </van-dialog>
  </div>
</template>

<script setup>
/**
 * 「我的」页（移动端）
 * ----------------------------------------------------------------------------
 * 统计数字（识别次数 / 待同步照片 / 我的反馈 / 未读通知）都是**尽力而为**：任何一个接口挂了都只回落 0，
 * 不让整页打不开 —— 这些只是"看一眼"的信息，不该阻塞用户退出登录或换语言。
 *
 * 第 637 批：发帖数 / 积分在论坛关闭期没有任何移动端入口（FEATURE_FORUM=false），
 * 显示它们只会让用户看到 0 却不知道去哪用；换成当前真能办事的四项。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { RouterLink, useRouter } from 'vue-router';
import { showConfirmDialog, showFailToast, showSuccessToast } from 'vant';
import { fetchDetectionCount } from '@/api/user';
import { fetchMyFeedback } from '@/api/feedback';
import { getOfflineQueue } from '@/utils/offlineStorage';
import { toAbsoluteMediaUrl, formatApiError } from '@/api/http';
import { deleteMyAccount } from '@/api/account';  // 第 95 批：自助注销
import { useAuthStore } from '@/stores/auth';
import { useI18n } from '@/i18n';

const APP_VERSION = '0.1.0';

const router = useRouter();
const auth = useAuthStore();
const unread = ref(0);  // 第 261 批：未读通知数
import { fetchUnreadCount } from '@/api/notify';
const { t, locale, setLocale, locales } = useI18n();

const stats = ref({ detections: 0, pendingSync: 0, feedback: 0, replied: 0 });
const showLanguageSheet = ref(false);
const showAbout = ref(false);

const initial = computed(() => (auth.username || '?').slice(0, 1).toUpperCase());
const avatarUrl = computed(() => toAbsoluteMediaUrl(auth.user?.avatar || ''));
const currentLocaleLabel = computed(
  () => locales.find((item) => item.value === locale.value)?.label || locales[0].label,
);
const languageActions = computed(() =>
  locales.map((item) => ({ name: item.label, value: item.value })),
);

const loadStats = async () => {
  if (!auth.isAuthenticated || !auth.userId) {
    stats.value = { detections: 0, pendingSync: 0, feedback: 0, replied: 0 };
    return;
  }
  // 任何一项失败只回落 0，不影响其它数字与整页
  const [detRes, queueRes, feedbackRes] = await Promise.allSettled([
    fetchDetectionCount(),
    getOfflineQueue().count(),
    fetchMyFeedback({ pageSize: 100 }),
  ]);
  const items = feedbackRes.status === 'fulfilled' ? (feedbackRes.value.items || []) : [];
  stats.value = {
    detections: detRes.status === 'fulfilled' ? detRes.value : 0,
    // 待同步 = 还没传上去的（pending）+ 多次失败留在队列里的（failed，仍可手动重试）
    pendingSync: queueRes.status === 'fulfilled'
      ? Number(queueRes.value.pending || 0) + Number(queueRes.value.failed || 0) : 0,
    feedback: feedbackRes.status === 'fulfilled' ? Number(feedbackRes.value.count || items.length) : 0,
    replied: items.filter((item) => item.admin_reply).length,
  };
};

const refreshUnread = async () => { unread.value = await fetchUnreadCount(); };
const handleQueueChanged = () => { loadStats(); };
/** 与 frontend/src/utils/mobileEntry.js 的 MOBILE_PREFER_KEY 保持同一 key（跨两个独立工程） */
const preferDesktop = () => {
  try { localStorage.setItem('crop_prefer_desktop', '1'); } catch { /* 存不了也能靠 ?desktop=1 进电脑版 */ }
};

const onSelectLanguage = (action) => {
  setLocale(action.value);
  showLanguageSheet.value = false;
};

const confirmLogout = async () => {
  try {
    await showConfirmDialog({
      title: t('mine.logout'),
      message: t('mine.logoutConfirm'),
      confirmButtonColor: '#d9534f',
    });
  } catch {
    return;
  }
  await auth.logout();
  showSuccessToast(t('mine.loggedOut'));
  router.replace('/detect');
};

/**
 * 注销账号（第 95 批）
 *
 * 移动端上不做"输入用户名/DELETE 确认"那一套（软键盘打字在田里很烦），
 * 改为**两段确认**：第一段说明后果 + 输入密码，第二段再确认一次。
 * 服务端仍然要求 `confirm=DELETE` 且校验密码 —— 前端只是引导，不是护栏。
 */
const deleteDialog = ref(false);
const deletePassword = ref('');
const deleting = ref(false);

const confirmDeleteAccount = () => {
  deletePassword.value = '';
  deleteDialog.value = true;
};

/**
 * 弹窗关闭前的钩子：只有"密码正确、服务端删除成功"才允许关闭。
 * 返回 false 会把弹窗留在原地（Vant 的 before-close 语义）。
 */
const onDeleteDialogClose = async (action) => {
  if (action !== 'confirm') return true;      // 点取消 → 直接关
  if (!deletePassword.value) {
    showFailToast(t('mine.deleteAccountPasswordRequired'));
    return false;
  }
  if (deleting.value) return false;
  deleting.value = true;
  try {
    await deleteMyAccount({ password: deletePassword.value });
    showSuccessToast(t('mine.deleteAccountOk'));
    auth.clearAuth();          // 后端已删 Token，本地也要清干净
    router.replace('/detect'); // 账号没了，回识别页（游客态）而不是登录页
    return true;
  } catch (error) {
    showFailToast(formatApiError(error, t('mine.deleteAccountFailed')));
    return false;             // 失败不关弹窗，用户可以改密码重试
  } finally {
    deleting.value = false;
  }
};

onMounted(async () => {
  await Promise.all([loadStats(), refreshUnread()]);
  window.addEventListener('offline-queue-changed', handleQueueChanged);
});
onBeforeUnmount(() => {
  window.removeEventListener('offline-queue-changed', handleQueueChanged);
});
// 登录/退出后刷新统计（同一个页面内切换账号不会重新 mount）
watch(() => auth.userId, () => { loadStats(); refreshUnread(); });
</script>

<style scoped>
.mine-page {
  min-height: 100vh;
}

.guest-card,
.user-card {
  display: flex;
  align-items: center;
  gap: 12px;
}

.guest-card > div {
  flex: 1;
}

.avatar {
  width: 52px;
  height: 52px;
  border-radius: 50%;
  object-fit: cover;
  flex: 0 0 auto;
  background: var(--brand-soft);
}

.avatar--guest,
.avatar--text {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--brand);
  font-size: 1.2rem;
  font-weight: 700;
}

.guest-name,
.user-name {
  margin: 0 0 4px;
  font-size: 1.05rem;
  font-weight: 600;
}

.user-body {
  display: flex;
  flex-direction: column;
  gap: 6px;
  align-items: flex-start;
}

.stats-card {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px 4px;
  text-align: center;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.stat strong {
  font-size: 1.25rem;
  color: var(--brand);
}

.stat span {
  font-size: 0.8rem;
  color: #6f806f;
}

/* 第 637 批：有管理员回复时的提示（指向我的反馈） */
.reply-hint {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: -4px 16px 14px;
  padding: 9px 11px;
  border-radius: 10px;
  background: #eef8f1;
  color: #23613e;
  font-size: 0.8rem;
  line-height: 1.45;
  text-decoration: none;
}

.reply-hint span { flex: 1; }
.reply-hint em { font-style: normal; color: var(--brand); white-space: nowrap; }

.cells {
  margin-bottom: 18px;
}

.logout-box {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

/* 第 95 批：注销账号（比退出登录更危险，用弱化的文字按钮区分开） */
.danger-link {
  --van-button-default-color: #8a8a8a;
  color: #8a8a8a !important;
  border-color: #e2e2e2 !important;
  font-size: 0.86rem;
}

.delete-dialog-body {
  padding: 14px 16px 6px;
  text-align: left;
}

.delete-warn {
  margin: 0 0 8px;
  font-size: 0.86rem;
  color: #a32f22;
  font-weight: 600;
}

.delete-list {
  margin: 0 0 10px;
  padding-left: 18px;
  font-size: 0.82rem;
  line-height: 1.7;
  color: #55665a;
}

.version {
  text-align: center;
  margin-top: 18px;
  font-size: 0.78rem;
}

/* 第 638 批：访问电脑版逃生口 */
.desktop-version {
  text-align: center;
  margin: 10px 0 0;
  font-size: 0.78rem;
}

.desktop-version a {
  color: #6f806f;
  text-decoration: underline;
  text-underline-offset: 2px;
}
</style>
