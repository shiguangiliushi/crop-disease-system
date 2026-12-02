<!--
  智能问答（独立页面，第 198 批）

  ## 为什么需要一个独立页面

  在此之前助手只能从**识别结果页**打开抽屉 —— 也就是说：
  - 手上没有识别结果时（比如刚听说某个病、想先查明白），**根本没法提问**；
  - 问过的问答记录**看不到**，关掉抽屉就找不回来了。

  这个页面补上这两点：左侧问答历史（可搜索、可删除、可点回去接着问），
  中间是完整对话，顶部可以随时开新提问。

  ## 与抽屉的分工（_刻意保留两套渲染_）

  抽屉是"识别完之后就地追问一句"，空间窄、只显示当前这一轮；
  本页是"专门来查资料的"，空间宽、要显示历史与全部往来。
  两者的布局与交互差别很大，**共用一套消息组件反而会互相牵制**
  （抽屉要紧凑、页面要舒展），所以这里自己渲染一次。
  但**反馈闭环的行为是共享的**（走同一套 `api/assistant.js` 接口），
  不存在"页面上能打分、抽屉里不能"这种不一致。
-->
<template>
  <div class="assistant-page">
    <!-- 左：问答历史 -->
    <aside class="assistant-side" :class="{ 'is-hidden-mobile': mobileView === 'chat' }">
      <div class="assistant-side-head">
        <el-button type="primary" class="w-100" @click="startNewChat">
          <i class="bi bi-plus-lg me-1"></i>{{ t('assistant.newChat') }}
        </el-button>
      </div>

      <div class="assistant-side-search">

        <el-input
          v-model="keyword"
          size="small"
          clearable
          :placeholder="t('assistant.searchHistory')"
          :prefix-icon="Search"
        />
      </div>

      <div class="assistant-side-list" v-loading="listLoading">
        <p v-if="!filteredSessions.length && !listLoading" class="assistant-side-empty">
          {{ keyword ? t('assistant.noSessions') : t('assistant.historyEmpty') }}
        </p>
        <div
          v-for="item in filteredSessions"
          :key="item.id"
          class="assistant-side-item"
          :class="{ 'is-active': item.id === currentSessionId }"
          @click="openSession(item)"
        >
          <div class="assistant-side-title">
            <span class="assistant-side-name">{{ item.title || t('assistant.newChat') }}</span>
            <!-- 降级标记：让用户扫一眼就知道"这次没真的答上来"。
                 ⚠️ 这里**不写"降级"** —— 那是内部术语，用户看不懂；
                 改用已有的"未用 AI 生成"说明短语。 -->
            <el-tag v-if="item.degraded" size="small" type="warning" effect="plain">
              {{ t('assistant.hintArchiveOnly') }}
            </el-tag>
          </div>
          <div class="assistant-side-meta">
            <span v-if="item.pest_name">{{ item.pest_name }} · </span>
            <span>{{ formatTime(item.updated_at) }}</span>
          </div>
          <div class="assistant-side-preview">{{ item.preview }}</div>
          <el-button
            class="assistant-side-del"
            link
            size="small"
            :title="t('assistant.deleteSession')"
            @click.stop="removeSession(item)"
          >
            <i class="bi bi-trash"></i>
          </el-button>
        </div>
        <div v-if="hasMore" class="assistant-side-more">
          <el-button link size="small" :loading="listLoading" @click="loadSessions(false)">
            {{ t('assistant.loadMore') }}
          </el-button>
        </div>
      </div>
    </aside>

    <!-- 右：对话 -->
    <section class="assistant-main" :class="{ 'is-hidden-mobile': mobileView === 'list' }">
      <header class="assistant-main-head">
        <el-button class="assistant-back" link @click="mobileView = 'list'">
          <i class="bi bi-arrow-left"></i>
        </el-button>
        <div class="assistant-main-title">
          <h1>{{ t('assistant.pageTitle') }}</h1>
          <p>{{ t('assistant.pageSubtitle') }}</p>
        </div>
        <span v-if="currentPestName" class="assistant-context">
          {{ t('assistant.contextDisease', { name: currentPestName }) }}
        </span>
      </header>

      <!-- 第 439 批：游客试用条（登录用户不显示） -->
      <GuestTrialBar kind="ask" />

      <div ref="scrollBox" class="assistant-thread">
        <!-- 空态 -->
        <div v-if="!messages.length" class="assistant-welcome">
          <i class="bi bi-chat-square-text assistant-welcome-icon"></i>
          <h2>{{ t('assistant.welcomeTitle') }}</h2>
          <p>{{ t('assistant.welcomeHint') }}</p>
          <div class="assistant-presets">
            <el-button
              v-for="preset in presets"
              :key="preset"
              size="small"
              plain
              :disabled="loading"
              @click="submit(preset)"
            >
              {{ preset }}
            </el-button>
          </div>
        </div>

        <!-- 消息 -->
        <div
          v-for="msg in messages"
          :key="msg.key"
          class="assistant-msg"
          :class="msg.role === 'user' ? 'is-user' : 'is-assistant'"
        >
          <div class="assistant-bubble">
            <!-- 第 229 批：图片问答。刚上传的图有本地预览；翻历史时图片没存，
                 只留一行"当时看到了什么"的摘要（后端 image_summary）。 -->
            <img
              v-if="msg.imageUrl"
              :src="msg.imageUrl"
              :alt="t('assistant.imageAlt')"
              class="assistant-msg-image"
            />
            <p v-else-if="msg.imageSummary" class="assistant-msg-image-note">
              <i class="fas fa-image"></i> {{ msg.imageSummary }}
            </p>
            <!-- ⚠️ 仍然是**纯文本渲染，绝不用 `v-html`**：模型输出是不可信输入。
                 但模型习惯写 `**加粗**`，纯文本渲染会把星号原样显示（用户反馈过
                 "回答为什么会出现 `**` 和【数字】"）。所以**只解析加粗一种标记**：
                 拆成文本片段 + `<strong>`，其余一律纯文本 ——
                 标签名写死在模板里，不引入任何 HTML 注入面。 -->
            <p v-for="(segments, i) in answerParagraphs(msg.content)" :key="i">
              <template v-for="(seg, si) in segments" :key="si">
                <strong v-if="seg.bold">{{ seg.text }}</strong>
                <template v-else>{{ seg.text }}</template>
              </template>
            </p>            <p v-if="msg.role === 'assistant' && msg.hasPesticide" class="assistant-disclaimer">
              {{ t('assistant.pesticideDisclaimer') }}
            </p>
          <span v-if="isStreaming(msg)" class="typing-caret" aria-hidden="true"></span></div>

          <!-- 引用来源 -->
          <!-- 第 304 批：可信度标注（避免把推测当医嘱） -->
          <p v-if="msg.role === 'assistant' && msg.confidenceNote" class="confidence-note">
            {{ msg.confidenceNote }}
          </p>

          <div v-if="msg.citations?.length" class="assistant-cites">
            <span class="assistant-cites-label">{{ t('assistant.citations') }}</span>
            <el-tooltip
              v-for="(cite, i) in msg.citations"
              :key="i"
              :content="cite.snippet || cite.label"
              placement="top"
              :show-after="200"
            >
              <router-link
                v-if="cite.pest_id"
                :to="`/pests/${cite.pest_id}`"
                class="assistant-cite"
              >【{{ i + 1 }}】{{ cite.label }}</router-link>
              <span v-else class="assistant-cite">【{{ i + 1 }}】{{ cite.label }}</span>
            </el-tooltip>
          </div>

          <p v-if="msg.degradeHint" class="assistant-degrade-hint">
            <i class="bi bi-info-circle me-1"></i>{{ msg.degradeHint }}
            <!-- 第 361 批：降级说明后面紧跟一个「问专家」入口。
                 原来用户看到"没把握"之后只能自己去找咨询页，路径断了。 -->
            <el-button
              v-if="FEATURE_CONSULT && !msg.escalated"
              link
              type="primary"
              size="small"
              class="degrade-escalate"
              :loading="escalating"
              @click="escalate(msg)"
            >{{ t('assistant.askExpert') }}</el-button>
          </p>

          <!-- 回答被长度上限截断（与"降级"是两件事：降级=没调用模型，截断=模型没说完） -->
          <p v-if="msg.truncated" class="assistant-truncated">
            <i class="bi bi-exclamation-triangle me-1"></i>{{ t('assistant.hintTruncatedAnswer') }}
          </p>

          <!-- 反馈闭环（与抽屉走同一套接口） -->
          <!-- 第 369 批：同作物的其他病害，点了去百科 -->
          <div v-if="msg.role === 'assistant' && msg.related?.length" class="related-pests">
            <span class="related-label">{{ t('assistant.relatedTitle') }}</span>
            <router-link
              v-for="item in msg.related"
              :key="item.id"
              :to="`/pests/${item.id}`"
              class="related-link"
            >{{ item.name }}</router-link>
          </div>

          <!-- 第 307 批：追问建议（后端按词条+意图给出，点了直接发问） -->
          <div v-if="msg.role === 'assistant' && msg.suggestions?.length && !isStreaming(msg)" class="followup-chips">
            <button
              v-for="(sug, si) in msg.suggestions"
              :key="si"
              type="button"
              class="followup-chip"
              @click="submit(sug.question)"
            >{{ sug.question }}</button>
          </div>

          <div v-if="msg.role === 'assistant' && msg.messageId && !isStreaming(msg)" class="assistant-feedback">
            <template v-if="msg.verdict">
              <span class="assistant-feedback-done">
                <i class="bi bi-check-circle" aria-hidden="true"></i>
                {{ t('assistant.feedbackThanks') }}
                <em v-if="msg.verdict === 'useless'">{{ t('assistant.feedbackUseless') }}</em>
              </span>
            </template>
            <template v-else>
              <el-button size="small" plain :disabled="feedbackBusy" @click="promptNote(msg)">
                <i class="bi bi-hand-thumbs-up me-1"></i>{{ t('assistant.feedbackHelpful') }}
              </el-button>
              <el-button size="small" plain :disabled="feedbackBusy" @click="openNote(msg)">
                <i class="bi bi-hand-thumbs-down me-1"></i>{{ t('assistant.feedbackUseless') }}
              </el-button>
            </template>
            <el-button
              v-if="msg.role === 'assistant' && msg.content"
              link
              size="small"
              class="assistant-add-task"
              @click="addToReminders(msg)"
            >
              <i class="bi bi-calendar-plus me-1"></i>{{ t('assistant.addToCalendar') }}
            </el-button>
            <span class="assistant-escalate">
              <el-button
                v-if="FEATURE_CONSULT && !escalatedQuestionId"
                link
                size="small"
                :loading="escalating"
                @click="escalate(msg)"
              >
                <i class="bi bi-person-plus me-1"></i>{{ t('assistant.escalate') }}
              </el-button>
              <span v-else class="assistant-escalate-done">
                <i class="bi bi-check-circle me-1" aria-hidden="true"></i>{{ t('assistant.escalateDone') }}
              </span>
              <router-link
                v-if="FEATURE_CONSULT && escalatedQuestionId && expertReplyCount > 0"
                to="/consult"
                class="assistant-expert-replied"
              >
                <i class="bi bi-chat-left-text me-1" aria-hidden="true"></i>
                {{ t('assistant.expertReplied', { count: expertReplyCount }) }}
              </router-link>
              <span v-else-if="escalatedQuestionId" class="assistant-expert-waiting">
                <i class="bi bi-hourglass-split me-1" aria-hidden="true"></i>{{ t('assistant.expertWaiting') }}
              </span>
            </span>
          </div>

          <div v-if="msg.showNoteInput" class="assistant-note">
            <p class="assistant-note-label">{{ t('assistant.feedbackReasonLabel') }}</p>
            <el-input
              v-model="msg.noteDraft"
              type="textarea"
              :rows="2"
              resize="none"
              maxlength="500"
              :placeholder="t('assistant.feedbackReasonPlaceholder')"
            />
            <div class="assistant-note-actions">
              <el-button size="small" text @click="msg.showNoteInput = false">
                {{ t('assistant.feedbackCancel') }}
              </el-button>
              <el-button size="small" type="primary" :loading="feedbackBusy" @click="rate(msg, 'useless')">
                {{ t('assistant.feedbackSubmit') }}
              </el-button>
            </div>
          </div>
        </div>

        <!-- 等待首个字符：流式下这段空窗很短，但不能什么都不显示 -->
        <div v-if="loading && !streamingStarted" class="assistant-msg is-assistant">
          <div class="assistant-bubble assistant-typing">
            <span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>
            {{ t('assistant.thinking') }}
          </div>
        </div>
      </div>

      <!-- 输入区 -->
      <footer class="assistant-composer">
        <!-- 第 229 批：待发送的图片预览（本地 objectURL，不落盘） -->
        <div v-if="pendingImageUrl" class="assistant-image-preview">
          <img :src="pendingImageUrl" :alt="t('assistant.imageAlt')" />
          <button
            type="button"
            class="assistant-image-remove"
            :title="t('assistant.removeImage')"
            :aria-label="t('assistant.removeImage')"
            @click="clearPendingImage"
          >
            <i class="fas fa-xmark"></i>
          </button>
          <span class="assistant-image-hint">{{ t('assistant.imageHint') }}</span>
        </div>

        <!-- 第 376 批：隐私提示 + 开关（关掉后不调用外部模型） -->
        <div class="privacy-notice">
          <span class="privacy-text">{{ t('assistant.privacyNotice') }}</span>
          <el-switch v-model="allowLlm" size="small" />
        </div>

        <el-input
          v-model="draft"
          type="textarea"
          :rows="2"
          resize="none"
          maxlength="500"
          show-word-limit
          :placeholder="t('assistant.inputPlaceholder')"
          @keydown.enter.exact.prevent="submit()"
        />
        <input
          ref="fileInput"
          type="file"
          accept="image/*"
          class="assistant-file-input"
          @change="onPickImage"
        />
        <el-button
          class="assistant-pick"
          plain
          :disabled="loading"
          :title="t('assistant.pickImage')"
          @click="fileInput?.click()"
        >
          <i class="fas fa-image"></i>
        </el-button>
        <el-button
          type="primary"
          class="assistant-send"
          :loading="loading"
          :disabled="!canSubmit"
          @click="submit()"
        >
          {{ t('assistant.send') }}
        </el-button>
      </footer>
    </section>
  </div>
</template>

<script setup>
import { FEATURE_CONSULT } from '@/config/features'
import { computed, nextTick, onMounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';  // 第 242 批：支持 ?q= 深链（结果页推荐问题）
import { ElMessage, ElMessageBox } from 'element-plus';
import { Search } from '@element-plus/icons-vue';
import { useI18n } from '@/i18n';
import { parseAnswerParagraphs } from '@/utils/assistantText';
// 第 439 批：游客试用（试用条 + 额度刷新）
import GuestTrialBar from '@/components/GuestTrialBar.vue';
import { useAuthStore } from '@/stores/auth';
import {
  askAssistantStream,
  createTaskReminder,
  fetchSuggestions,
  deleteAssistantSession,
  escalateSession,
  formatAssistantError,
  getAssistantSession,
  listAssistantSessions,
  sendAssistantFeedback,
} from '@/api/assistant';

const { t } = useI18n();
// 第 439 批：游客试用 —— 提问成功/失败后都要刷新"还剩几次"
const authStore = useAuthStore();

const PAGE_SIZE = 20;

const sessions = ref([]);
const listLoading = ref(false);
const hasMore = ref(false);
const page = ref(1);
const keyword = ref('');

const currentSessionId = ref(null);
const currentPestName = ref('');

// ── 第 229 批：图片问答 ────────────────────────────────────────────────────
// 只在前端保留"待发送的那一张"；发出去之后**不存后端图**（见 backend 的 vision.py），
// 所以刷新后只能看到 image_summary 那一行摘要。
const fileInput = ref(null);
const pendingImage = ref(null);
const pendingImageUrl = ref('');
const MAX_IMAGE_MB = 5;
const canSubmit = computed(() => Boolean(draft.value.trim() || pendingImage.value));

/** 选图：只做**前端能做的**三项检查（类型/大小/重复），格式真伪交给后端 */
const onPickImage = (event) => {
  const file = event.target.files?.[0];
  event.target.value = '';   // 允许再次选同一张
  if (!file) return;
  if (!file.type.startsWith('image/')) {
    ElMessage.error(t('assistant.imageOnly'));
    return;
  }
  if (file.size > MAX_IMAGE_MB * 1024 * 1024) {
    ElMessage.error(t('assistant.imageTooLarge', { mb: MAX_IMAGE_MB }));
    return;
  }
  clearPendingImage();
  pendingImage.value = file;
  pendingImageUrl.value = URL.createObjectURL(file);
};

const clearPendingImage = () => {
  if (pendingImageUrl.value) URL.revokeObjectURL(pendingImageUrl.value);
  pendingImageUrl.value = '';
  pendingImage.value = null;
  if (fileInput.value) fileInput.value.value = '';
};


const messages = ref([]);
const draft = ref('');

/**
 * 隐私开关（第 376 批）：是否允许把问题发送到外部 AI 模型。
 *
 * 默认**开** —— 关掉后只能拿到词条原文，观感是"答非所问"。
 * 但"不告知就外发"不合适，所以输入区上方常驻提示 + 开关；
 * 关掉后后端走 `user_opt_out` 降级，不产生任何外部请求。
 */
const allowLlm = ref(localStorage.getItem('assistant_allow_llm') !== '0');
watch(allowLlm, (value) => {
  localStorage.setItem('assistant_allow_llm', value ? '1' : '0');
});
const route = useRoute();  // 第 242 批：结果页推荐问题跳过来时自动提问
const loading = ref(false);
const streamingStarted = ref(false);
const scrollBox = ref(null);
const mobileView = ref('list');

const feedbackBusy = ref(false);
const escalating = ref(false);
const escalatedQuestionId = ref(null);
// 第 314 批：专家回复追踪 —— 转人工后告诉用户"专家回没回"
const expertReplyCount = ref(0);

let messageKey = 0;

// 快捷问题：**不能**复用抽屉的 `qXxxText` —— 那些文案是绑定具体病害的
// （"这个病怎么防治？"），而独立页面**没有病害上下文**，问了只会落进降级。
// 所以这里用带作物名的通用问题，由用户点完再自己改成目标作物。
// 文案必须走 i18n：第一版硬编码了中文，英文界面下会显示中文（i18n 检查也不查模板里的裸文案）。
const presets = computed(() => [
  t('assistant.presetLateBlight'),
  t('assistant.presetAppleScab'),
  t('assistant.presetMetalaxyl'),
  t('assistant.presetHealthyCare'),
]);

// 搜索在**前端内存里过滤**，只过滤已加载的那几页。
// 理由：问答历史是个人数据、量级很小（用户自己问过多少次），
// 为一个侧栏再做一个后端搜索接口不划算。代价是"只能搜到已加载的"，
// 所以下面明确用 loadMore 让用户能继续加载。
const filteredSessions = computed(() => {
  const key = keyword.value.trim().toLowerCase();
  if (!key) return sessions.value;
  return sessions.value.filter((item) => (
    (item.title || '').toLowerCase().includes(key)
    || (item.preview || '').toLowerCase().includes(key)
    || (item.pest_name || '').toLowerCase().includes(key)
  ));
});

/**
 * 把回答**按空行分段**并解析加粗，供模板渲染（解析逻辑见 `utils/assistantText.js`，含单测）。
 *
 * ⚠️ 刻意不在这里自己写正则：抽屉与独立问答页都要这段解析，抄两份迟早只改一处。
 * ⚠️ 用 `parseAnswerParagraphs` 而**不是**逐行版：逐行成段会把段内换行也套上
 *    段落间距，用户看到的就是"每条之间多出一行"（第 211 批修正）。
 */
const answerParagraphs = parseAnswerParagraphs;
const hasPesticideText = (text) => /(\d+%|倍液|稀释|可湿性粉剂|悬浮剂|水分散粒剂|间隔期)/.test(String(text || ''));
const isStreaming = (msg) => loading.value && !msg.messageId;

const degradeHintOf = (reason) => {
  if (!reason) return '';
  // 复用抽屉里那一套提示键（第 198 批：一开始我给本页另造了 6 个重复键，
  // 同一份文案存两份迟早出现"改了页面忘了抽屉"的不一致，已改成共用）
  if (reason === 'llm_error_partial') return t('assistant.hintTruncated');
  if (['llm_disabled', 'llm_error', 'no_citation'].includes(reason)) {
    return t('assistant.hintArchiveOnly');
  }
  if (reason === 'no_source') return t('assistant.hintNoSource');
  if (reason === 'rate_limited') return t('assistant.hintRateLimited');
  if (reason === 'sensitive') return t('assistant.hintSensitive');
  if (reason === 'too_long') return t('assistant.hintTooLong');
  return '';
};

const formatTime = (value) => {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} `
    + `${pad(date.getHours())}:${pad(date.getMinutes())}`;
};

const scrollToBottom = () => nextTick(() => {
  const box = scrollBox.value;
  if (box) box.scrollTop = box.scrollHeight;
});

const loadSessions = async (reset = true) => {
  if (listLoading.value) return;
  listLoading.value = true;
  try {
    const target = reset ? 1 : page.value + 1;
    const data = await listAssistantSessions({ page: target, page_size: PAGE_SIZE });
    const results = data?.results || [];
    sessions.value = reset ? results : sessions.value.concat(results);
    page.value = target;
    hasMore.value = Boolean(data?.has_more);
  } catch (error) {
    ElMessage.error(formatAssistantError(error) || t('assistant.loadFailed'));
  } finally {
    listLoading.value = false;
  }
};

const resetThread = () => {
  currentSessionId.value = null;
  currentPestName.value = '';
  escalatedQuestionId.value = null;
  // 第 229 批：顺手回收本地预览的 objectURL（否则每聊一次就漏一个 blob）
  messages.value.forEach((msg) => { if (msg.imageUrl) URL.revokeObjectURL(msg.imageUrl); });
  messages.value = [];
  draft.value = '';
  clearPendingImage();
};

const startNewChat = () => {
  resetThread();
  mobileView.value = 'chat';
};

const applySession = (data) => {
  currentSessionId.value = data.id;
  currentPestName.value = data.pest_name || '';
  escalatedQuestionId.value = data.consult_question_id || null;
  expertReplyCount.value = data.expert_answer_count || 0;
  messages.value = (data.messages || []).map((item) => ({
    key: ++messageKey,
    role: item.role,
    content: item.content,
    citations: item.citations || [],
    // 第 229 批：当时那张图的识别结论（第 230 批起图片本身也存了，优先显示图）
    imageSummary: item.image_summary || '',
    imageUrl: item.image_url || '',
    degradeHint: item.degraded ? degradeHintOf(item.degrade_reason) : '',
    // 历史里的回答也可能当初就被截断过 —— 要一直提示，不能只在刚生成时提示
    truncated: Boolean(item.truncated),
    hasPesticide: item.role === 'assistant' && hasPesticideText(item.content),
    // 历史消息不带推荐（后端只在当次回答返回），刷新后 chips 自然消失
    suggestions: [],
    related: [],
    // 只有助手消息能评价；历史里的 id 就是真实消息 id
    messageId: item.role === 'assistant' ? item.id : null,
    verdict: item.verdict || '',
    feedbackNote: item.feedback_note || '',
    noteDraft: '',
    showNoteInput: false,
  }));
  scrollToBottom();
};

const openSession = async (item) => {
  mobileView.value = 'chat';
  if (item.id === currentSessionId.value) return;
  listLoading.value = true;
  try {
    applySession(await getAssistantSession(item.id));
  } catch (error) {
    ElMessage.error(formatAssistantError(error) || t('assistant.loadFailed'));
  } finally {
    listLoading.value = false;
  }
};

const removeSession = async (item) => {
  try {
    await ElMessageBox.confirm(t('assistant.deleteConfirm'), t('assistant.deleteSession'), {
      confirmButtonText: t('assistant.deleteSession'),
      cancelButtonText: t('assistant.feedbackCancel'),
      type: 'warning',
    });
  } catch {
    return;   // 用户取消，不是错误
  }
  try {
    await deleteAssistantSession(item.id);
    sessions.value = sessions.value.filter((s) => s.id !== item.id);
    if (currentSessionId.value === item.id) resetThread();
    ElMessage.success(t('assistant.sessionDeleted'));
  } catch (error) {
    ElMessage.error(formatAssistantError(error) || t('assistant.deleteFailed'));
  }
};

/**
 * 把这条回答加入"我的农事提醒"（第 315 批）
 *
 * ⚠️ 一定要**先确认**：回答里的"发病初期/一周后"是相对时间，
 *    系统无法确定具体日期，替用户编一个日期比不填更糟。
 */
const addToReminders = async (msg) => {
  const fallbackTitle = (currentPestName.value || '').trim()
    ? `${currentPestName.value}农事提醒`
    : t('assistant.reminderDefaultTitle');
  try {
    await ElMessageBox.confirm(
      t('assistant.reminderConfirm', { title: fallbackTitle }),
      t('assistant.reminderConfirmTitle'),
      { confirmButtonText: t('common.confirm'), cancelButtonText: t('common.cancel'), type: 'info' },
    );
  } catch {
    return;  // 用户取消
  }
  try {
    await createTaskReminder({
      title: fallbackTitle,
      detail: (msg.content || '').slice(0, 1500),
      cropType: currentPestName.value || '',
      taskType: 'pest_control',
      messageId: msg.messageId || null,
    });
    ElMessage.success(t('assistant.reminderAdded'));
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || t('assistant.reminderFailed'));
  }
};

const submit = async (presetText) => {
  const question = String(presetText ?? draft.value).trim();
  const image = pendingImage.value;
  if ((!question && !image) || loading.value) return;

  // 图片的本地预览要跟着这条气泡走：对象 URL 移交给消息，不再在输入区显示
  const imageUrl = pendingImageUrl.value;
  const bubbleText = question || t('assistant.imageOnlyQuestion');

  messages.value.push({ key: ++messageKey, role: 'user', content: bubbleText, citations: [], imageUrl });
  draft.value = '';
  pendingImage.value = null;
  pendingImageUrl.value = '';
  loading.value = true;
  streamingStarted.value = false;
  scrollToBottom();

  // 先占一条空气泡，正文随 SSE 的 delta 逐段追加（与抽屉同一策略）
  const placeholder = {
    key: ++messageKey, role: 'assistant', content: '', citations: [],
    degradeHint: '', hasPesticide: false, messageId: null,
    verdict: '', feedbackNote: '', noteDraft: '', showNoteInput: false,
  };
  messages.value.push(placeholder);
  const target = messages.value[messages.value.length - 1];
  let received = false;

  try {
    const data = await askAssistantStream(
      {
        question,
        session_id: currentSessionId.value || undefined,
        // 独立页面没有识别上下文：由**问题文本自己**去检索（后端按词条名匹配）；
        // 第 229 批：带了图片时后端会先跑本地识别，用结论当锚点
        image: image || undefined,
        allow_llm: allowLlm.value,
      },
      {
        onDelta: (text, finalText) => {
          received = true;
          streamingStarted.value = true;
          //: 第 212 批：`finalText` 是后端定稿的正文（单来源时 `【1】` 已折叠成一处）。
          //: 增量只是"过程"，定稿到达时**整体替换**，避免刷新前后两副样子。
          if (typeof finalText === 'string' && finalText) target.content = finalText;
          else target.content += text;
          scrollToBottom();
        },
      },
    );
    if (data?.session_id) {
      currentSessionId.value = data.session_id;
      // 新会话第一次提问后，把它加进（或刷新）左侧历史
      loadSessions(true);
    }
    if (data?.answer && data.answer !== target.content) target.content = data.answer;
    // 第 304 批：可信度标注（有来源 / 降级）
    target.confidenceNote = data?.degraded
      ? t('assistant.confidenceDegraded')
      : ((Array.isArray(data?.citations) ? data.citations.length : 0) > 0
        ? t('assistant.confidenceCited', { count: data.citations.length })
        : '');
    target.citations = Array.isArray(data?.citations) ? data.citations : [];
    target.suggestions = Array.isArray(data?.suggestions) ? data.suggestions : [];
    // 第 312 批：流式链路拿不到建议时，回答结束后单独要一次（独立接口，确定可用）
    if (!target.suggestions.length) {
      fetchSuggestions({
        question,
        pestName: currentPestName.value,
      }).then((list) => {
        target.suggestions = list;
      }).catch(() => {});
    }
    target.degradeHint = data?.degraded ? degradeHintOf(data.degrade_reason) : '';
    target.hasPesticide = hasPesticideText(target.content);
    target.messageId = data?.message_id || null;
    // 第 204 批：回答被长度上限截断时如实提示（否则用户看到的是"半句话 + 好像答完了"）
    target.truncated = Boolean(data?.truncated);
    // 第 439 批：游客问完一次，刷新剩余额度
    if (authStore.isGuest) authStore.refreshQuota();
  } catch (error) {
    const index = messages.value.indexOf(target);
    if (index >= 0) messages.value.splice(index, 1);
    // 第 439 批：402 = 今天的试用问答次数用完（后端已给中文说明，直接用）
    if (authStore.isGuest) {
      authStore.refreshQuota();
      // 402 = 今天的试用问答次数用完；两种错误形状都要认（见 api/http.js）
      if ((error?.status ?? error?.response?.status) === 402) {
        ElMessage.error(
          error?.response?.data?.message || error?.data?.message || t('guest.exhausted'),
        );
        return;
      }
    }
    ElMessage.error(formatAssistantError(error));
  } finally {
    if (!received && target.content) target.content = target.content.trim();
    loading.value = false;
    scrollToBottom();
  }
};

// 反馈：与抽屉同一套接口与语义（最后一次评价为准）
const openNote = (msg) => {
  msg.noteDraft = msg.feedbackNote || '';
  msg.showNoteInput = true;
};
const promptNote = (msg) => rate(msg, 'helpful');

const rate = async (msg, verdict) => {
  if (feedbackBusy.value || !msg.messageId) return;
  feedbackBusy.value = true;
  try {
    const data = await sendAssistantFeedback(msg.messageId, verdict, msg.noteDraft || '');
    msg.verdict = data?.verdict || verdict;
    msg.feedbackNote = data?.note || '';
    msg.showNoteInput = false;
    ElMessage.success(t('assistant.feedbackThanks'));
  } catch (error) {
    ElMessage.error(formatAssistantError(error) || t('assistant.feedbackSubmitFailed'));
  } finally {
    feedbackBusy.value = false;
  }
};

const escalate = async (msg) => {
  if (escalating.value || !currentSessionId.value) return;
  escalating.value = true;
  try {
    const data = await escalateSession(currentSessionId.value, msg.feedbackNote || '');
    escalatedQuestionId.value = data?.consult_question_id || 'sent';
    ElMessage.success(data?.created === false
      ? t('assistant.escalateAlready')
      : t('assistant.escalateDone'));
  } catch (error) {
    ElMessage.error(formatAssistantError(error) || t('assistant.escalateFailed'));
  } finally {
    escalating.value = false;
  }
};

onMounted(async () => {
  await loadSessions(true);

  // 第 242 批：结果页「你可能还想问」带 ?q= 跳过来 → 直接提问
  const preset = String(route.query.q || '').trim();
  if (preset) {
    mobileView.value = 'chat';
    await submit(preset);
    return;
  }

  // 窄屏默认停在列表；宽屏直接进对话（`mobileView` 只在窄屏生效，见 CSS）
  if (window.matchMedia('(max-width: 768px)').matches) mobileView.value = 'list';
  else mobileView.value = 'chat';
});
</script>

<style scoped>
/* 第 376 批：隐私提示 */
.privacy-notice {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 6px;
  padding: 6px 10px;
  border-radius: 8px;
  background: #f6f8f7;
  font-size: 12px;
  color: var(--ink-400, #8a8f8c);
}
.privacy-text { line-height: 1.5; }

/* 第 369 批：相关词条 */
.related-pests { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 6px 0 2px; font-size: 12.5px; }
.related-label { color: var(--ink-400, #8a8f8c); }
.related-link { color: #2f6b4f; text-decoration: none; border-bottom: 1px dashed rgba(47,107,79,.4); }
.related-link:hover { border-bottom-style: solid; }

/* 第 361 批：降级提示里的「问专家」入口 */
.degrade-escalate {
  margin-left: 6px;
  font-size: 12.5px;
}

/* 第 318 批：流式输出的打字光标（纯 CSS，不碰数据流） */
.typing-caret {
  display: inline-block;
  width: 2px;
  height: 1em;
  margin-left: 2px;
  vertical-align: -0.15em;
  background: currentColor;
  animation: caret-blink 1s steps(1, end) infinite;
}

@keyframes caret-blink {
  0%, 50% { opacity: 1; }
  50.01%, 100% { opacity: 0; }
}

/* 第 315 批：加入农事提醒 */
.assistant-add-task { margin-left: 10px; font-size: 12.5px; }

/* 第 314 批：专家回复状态 */
.assistant-expert-replied,
.assistant-expert-waiting {
  margin-left: 10px;
  font-size: 12.5px;
  text-decoration: none;
}
.assistant-expert-replied { color: #2f6b4f; font-weight: 600; }
.assistant-expert-waiting { color: #8a8f8c; }

/* 第 307 批：追问建议 chips */
.followup-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 8px 0 4px;
}

.followup-chip {
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid var(--brand-300, #a6d9bd);
  background: #f6fbf8;
  color: #2f6b4f;
  font-size: 12.5px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.followup-chip:hover {
  background: #e8f5ee;
}

/* 第 304 批：可信度标注 */
.confidence-note {
  margin: 4px 0 6px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--ink-400, #9dada5);
}

.assistant-page {
  display: flex;
  gap: 1rem;
  height: calc(100vh - 140px);
  min-height: 520px;
  /* ⚠️ 第 207 批：必须**明确撑满父级**，不能靠 `width: auto`。
     父级 `main.main-content` 是 flex 容器，本元素是它的 flex 项 ——
     `width: auto` 在 flex 项上会被解析成 **fit-content（收缩到内容宽度）**，
     于是整页宽度随"当前这条回答有多宽"起伏。实测：

       生成中 740px → 生成后 1901px（每 50ms 采样，2.6s 内一路长上去）

     表现就是用户看到的"提问框和回答框大小不统一" ——
     其实是**整个页面容器**被内容顶成了不同宽度，两条气泡的固有宽度不同而已。
     `min-width: 0` 是 flex 项的配套写法：允许它在窄屏下正常收缩而不撑破父级。 */
  width: 100%;
  min-width: 0;
}

/* ── 左侧历史 ───────────────────────────────────────────── */
.assistant-side {
  width: 288px;
  flex: 0 0 288px;
  display: flex;
  flex-direction: column;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  background: #fff;
  overflow: hidden;
}

.assistant-side-head { padding: 0.75rem; border-bottom: 1px solid #f1f3f5; }
.assistant-side-search { padding: 0.6rem 0.75rem; border-bottom: 1px solid #f1f3f5; }
.assistant-side-list { flex: 1; overflow-y: auto; padding: 0.4rem; }
.assistant-side-empty { padding: 1.5rem 0.75rem; text-align: center; color: #9ca3af; font-size: 0.85rem; }
.assistant-side-more { text-align: center; padding: 0.4rem; }

.assistant-side-item {
  position: relative;
  padding: 0.55rem 0.65rem;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.15s;
}
.assistant-side-item:hover { background: #f8f9fa; }
.assistant-side-item.is-active { background: #eef6f0; }

.assistant-side-title {
  display: flex;
  align-items: center;
  gap: 0.35rem;
  font-size: 0.86rem;
  font-weight: 500;
  color: #1f2937;
}
/* ⚠️ 标题必须**自己**是省略号的容器，且给 tag 留出空间。
   第一版把 `text-truncate` 加在 span 上、父级是 flex —— 结果标题被截断后
   日期挤到了同一行，三行信息糊成一片（截图里才看出来）。
   flex 子项要能收缩：`min-width: 0` 是必需的。 */
.assistant-side-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.assistant-side-title :deep(.el-tag) { flex: 0 0 auto; }
.assistant-side-meta { font-size: 0.72rem; color: #9ca3af; margin-top: 0.15rem; }
.assistant-side-preview {
  font-size: 0.75rem;
  color: #6b7280;
  margin-top: 0.2rem;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.assistant-side-del {
  position: absolute;
  top: 0.4rem;
  right: 0.35rem;
  opacity: 0;
  transition: opacity 0.15s;
}
.assistant-side-item:hover .assistant-side-del { opacity: 1; }

/* ── 右侧对话 ───────────────────────────────────────────── */
.assistant-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  background: #fff;
  overflow: hidden;
}

.assistant-main-head {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  padding: 0.75rem 1rem;
  border-bottom: 1px solid #f1f3f5;
}
.assistant-main-title h1 { font-size: 1.02rem; margin: 0; color: #1f2937; }
.assistant-main-title p { font-size: 0.76rem; margin: 0.1rem 0 0; color: #9ca3af; }
.assistant-context { margin-left: auto; font-size: 0.78rem; color: #2f6b4f; }
.assistant-back { display: none; }

.assistant-thread { flex: 1; overflow-y: auto; padding: 1rem; }

.assistant-welcome { text-align: center; padding: 3rem 1rem; color: #6b7280; }
.assistant-welcome-icon { font-size: 2.4rem; color: #b9d4c4; }
.assistant-welcome h2 { font-size: 1.05rem; margin: 0.6rem 0 0.4rem; color: #374151; }
.assistant-welcome p { font-size: 0.85rem; max-width: 34rem; margin: 0 auto; line-height: 1.7; }
.assistant-presets {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  justify-content: center;
  margin-top: 1.1rem;
}

.assistant-msg { margin-bottom: 1.1rem; display: flex; flex-direction: column; }
.assistant-msg.is-user { align-items: flex-end; }
.assistant-msg.is-assistant { align-items: flex-start; }

.assistant-bubble {
  /* ⚠️ 第 203 批：**固定宽度**，不再由内容决定。
     原来是 `display: inline-block; max-width: 78%` —— 那是"收缩到内容宽度"，
     于是一条 13 字的回答占 46%、50 字的占 73%（实测，对话区 462px），
     每条消息宽度都不一样，整屏看着参差不齐。
     现在固定 88%，靠**左右对齐**区分提问与回答（12% 的空档在 462px 下有 55px，
     足够看出方向，又不至于像两块通栏色块）。
     `box-sizing: border-box` 是必需的：否则 width 之外还要加上左右 padding，
     实际渲染会超过 88%。 */
  width: 88%;
  box-sizing: border-box;
  max-width: 100%;
  padding: 0.65rem 0.85rem;
  border-radius: 10px;
  font-size: 0.9rem;
  line-height: 1.75;
  word-break: break-word;
}
/* ⚠️ 第 211 批：`pre-wrap` 放在**段落**上，不放气泡上 ——
   段落内还留着单换行（模型输出的子弹点之间就是单换行），
   靠 `pre-wrap` 显示成换行且**不额外留白**；段落之间的间距由 `+` 规则给。
   原来气泡是 `pre-wrap` 且每行都成一个 `<p>`，段内换行与段落间距**叠加**，
   于是用户看到"每条之间多出一行"。 */
.assistant-bubble p {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
}
/* 段落之间才给间距（相邻兄弟选择器：第一个段落头顶不留白） */
.assistant-bubble p + p { margin-top: 0.6rem; }
.assistant-msg.is-user .assistant-bubble { background: #2f6b4f; color: #fff; }
.assistant-msg.is-assistant .assistant-bubble { background: #f5f7f6; color: #1f2937; }
.assistant-typing { color: #6b7280; font-size: 0.85rem; }

.assistant-disclaimer {
  margin-top: 0.5rem !important;
  font-size: 0.75rem;
  color: #8a6d3b;
  border-top: 1px dashed #e5e7eb;
  padding-top: 0.4rem;
}

.assistant-cites {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.4rem;
  margin-top: 0.4rem;
  /* 与气泡同宽（第 203 批）：原来 78% 是按"气泡最多 78%"定的，
     气泡改成固定 88% 后，引用会比气泡窄一截、左边缘对不齐。 */
  width: 88%;
  box-sizing: border-box;
}
.assistant-cites-label { font-size: 0.72rem; color: #9ca3af; }
.assistant-cite {
  font-size: 0.75rem;
  color: #2f6b4f;
  background: #eef6f0;
  border-radius: 999px;
  padding: 0.1rem 0.55rem;
  text-decoration: none;
}
.assistant-cite:hover { background: #dcece2; }

.assistant-degrade-hint { font-size: 0.75rem; color: #8a6d3b; margin: 0.35rem 0 0; }
.assistant-truncated {
  font-size: 0.75rem;
  color: #b45309;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 6px;
  padding: 0.3rem 0.5rem;
  margin: 0.35rem 0 0;
  max-width: 88%;
}

.assistant-feedback {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem;
  margin-top: 0.45rem;
}
.assistant-feedback-done { font-size: 0.78rem; color: #2f6b4f; }
.assistant-feedback-done em { font-style: normal; color: #8a6d3b; }
.assistant-escalate { margin-left: auto; }
.assistant-escalate-done { font-size: 0.75rem; color: #6b7280; }

.assistant-note {
  margin-top: 0.5rem;
  padding: 0.6rem 0.7rem;
  background: #f9fafb;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  width: 88%;
  box-sizing: border-box;
}
.assistant-note-label { font-size: 0.78rem; color: #4b5563; margin-bottom: 0.35rem; }
.assistant-note-actions { display: flex; justify-content: flex-end; gap: 0.4rem; margin-top: 0.45rem; }

.assistant-composer {
  display: flex;
  align-items: flex-end;
  gap: 0.6rem;
  padding: 0.75rem 1rem;
  border-top: 1px solid #f1f3f5;
}
.assistant-send { flex: 0 0 auto; }

/* ── 第 229 批：图片问答 ─────────────────────────────────────────────
   预览独占一行（它比输入框高，挤在按钮之间会把输入区压扁）；
   气泡里的图限宽 220px，避免手机上一张竖图占满整屏。 */
.assistant-composer { flex-wrap: wrap; }

.assistant-image-preview {
  flex: 0 0 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}

.assistant-image-preview img {
  width: 56px;
  height: 56px;
  object-fit: cover;
  border-radius: 8px;
  border: 1px solid #e5e9ec;
}

.assistant-image-remove {
  width: 24px;
  height: 24px;
  border: none;
  border-radius: 50%;
  background: #f1f3f5;
  color: #7a7a7a;
  cursor: pointer;
  line-height: 1;
}

.assistant-image-hint { font-size: 12px; color: #8d9a92; }

.assistant-file-input { display: none; }

.assistant-pick { flex: 0 0 auto; }

.assistant-msg-image {
  display: block;
  max-width: 220px;
  margin-bottom: 6px;
  border-radius: 10px;
  border: 1px solid #eee;
}

.assistant-msg-image-note {
  margin: 0 0 6px;
  font-size: 12px;
  color: #6c7a71;
}


/* ── 窄屏：列表与对话二选一（不是并排）─────────────── */
@media (max-width: 768px) {
  .assistant-page { height: calc(100vh - 180px); gap: 0; }
  .assistant-side {
    width: 100%;
    flex: 1 1 100%;
    border-radius: 12px;
  }
  .assistant-side.is-hidden-mobile { display: none; }
  .assistant-main.is-hidden-mobile { display: none; }
  .assistant-back { display: inline-flex; }
  /* ⚠️ 第 203 批：气泡改成固定宽度后，这里必须**改 width 而不是 max-width** ——
     原来写的是 `max-width: 92%`，在固定宽度下等于没生效（宽度还是 88%）。
     窄屏本就该让气泡更宽一些。 */
  .assistant-bubble { width: 92%; }
  .assistant-cites, .assistant-note { width: 92%; }
}
</style>
