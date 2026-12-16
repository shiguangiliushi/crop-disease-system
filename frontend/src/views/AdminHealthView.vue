<template>
  <div class="health-page tinted-page">
    <header class="admin-hero">
      <div class="admin-hero-main">
        <span class="admin-hero-icon"><i class="fas fa-heart-pulse"></i></span>
        <div>
          <h1>{{ t('health.title') }}</h1>
          <p>{{ t('health.subtitle') }}</p>
        </div>
      </div>
      <div class="admin-hero-actions">
        <el-button plain :loading="loading" @click="load">
          <i class="fas fa-sync-alt"></i> {{ t('common.refresh') }}
        </el-button>
      </div>
    </header>

    <!-- 第 554 批：定时任务断档（只报能从数据验证的两项）——放在最上面，
         因为"备份/快照停了"是安静的故障，不能等人滚到面板底部才发现 -->
    <el-alert
      v-if="taskStaleBanner"
      type="error"
      :closable="false"
      show-icon
      class="task-stale-banner"
    >
      <template #title><b>{{ t('health.taskStaleTitle') }}</b></template>
      <p class="line">{{ taskStaleBanner }}</p>
      <p class="line">{{ t('health.taskStaleHint') }}</p>
    </el-alert>

    <!-- 总体状态：一屏先回答"现在有没有事" -->
    <el-alert
      v-if="!loading && data"
      :type="alertType"
      :closable="false"
      show-icon
      class="overall"
    >
      <template #title>
        <b>{{ overallTitle }}</b>
        <span v-if="data.problems.length"> ｜ {{ t('health.problemCount', { count: data.problems.length }) }}</span>
        <span v-if="data.warnings.length"> ｜ {{ t('health.warningCount', { count: data.warnings.length }) }}</span>
      </template>
      <div v-if="data.problems.length || data.warnings.length" class="overall-list">
        <p v-for="(item, index) in data.problems" :key="`p${index}`" class="line line--fail">
          <i class="fas fa-circle-xmark"></i> {{ item }}
        </p>
        <p v-for="(item, index) in data.warnings" :key="`w${index}`" class="line line--warn">
          <i class="fas fa-triangle-exclamation"></i> {{ item }}
        </p>
      </div>
    </el-alert>

    <!-- 数据量概览 -->
    <div v-if="data" class="admin-stats">
      <div class="stat-tile">
        <span class="stat-tile-icon"><i class="fas fa-users"></i></span>
        <div>
          <div class="stat-tile-value">{{ data.counts.users }}</div>
          <div class="stat-tile-label">{{ t('health.statUsers', { active: data.counts.active_users }) }}</div>
        </div>
      </div>
      <div class="stat-tile">
        <span class="stat-tile-icon"><i class="fas fa-comments"></i></span>
        <div>
          <div class="stat-tile-value">{{ data.counts.posts }}</div>
          <div class="stat-tile-label">{{ t('health.statPosts', { comments: data.counts.comments }) }}</div>
        </div>
      </div>
      <div class="stat-tile">
        <span class="stat-tile-icon"><i class="fas fa-camera"></i></span>
        <div>
          <div class="stat-tile-value">{{ data.counts.detections }}</div>
          <div class="stat-tile-label">{{ t('health.statDetections') }}</div>
        </div>
      </div>
      <div class="stat-tile">
        <span class="stat-tile-icon"><i class="fas fa-lightbulb"></i></span>
        <div>
          <div class="stat-tile-value">{{ data.counts.feedback }}</div>
          <div class="stat-tile-label">
            {{ t('health.statFeedback', { pending: data.counts.feedback_pending }) }}
          </div>
        </div>
      </div>
      <div class="stat-tile">
        <span class="stat-tile-icon"><i class="fas fa-hard-drive"></i></span>
        <div>
          <div class="stat-tile-value">{{ data.media.mb }} MB</div>
          <div class="stat-tile-label">{{ t('health.statMedia', { files: data.media.files }) }}</div>
        </div>
      </div>
    </div>

    <!--
      最近 14 天的健康快照（第 158 批）
      ----------------------------------------------------------------
      环境类故障是**安静**的：定时任务挂了、备份没跑成，没人会来报错。
      所以每天记一条快照 —— "最新备份是 3 天前"和"这 14 天一直在跑"
      是两种完全不同的安心程度。缺的那天也会画成灰色（那本身就是信息：任务没跑）。
    -->
    <section v-if="data && data.history" class="panel-card">
      <h3 class="panel-title">
        {{ t('health.trendTitle', { days: data.history.window }) }}
        <span class="panel-count">
          {{ t('health.trendRecorded', { recorded: data.history.recorded_days, days: data.history.window }) }}
        </span>
      </h3>
      <div class="trend">
        <div
          v-for="day in data.history.days"
          :key="day.date"
          class="trend-cell"
          :class="dayClass(day)"
          :title="trendTitle(day)"
        >
          <span class="trend-dot"></span>
          <span class="trend-day">{{ day.date.slice(5) }}</span>
        </div>
      </div>
      <p class="field-hint">{{ t('health.trendHint') }}</p>
    </section>

    <!-- 分节检查结果（就是 check_env 的输出） -->
    <section v-for="section in sections" :key="section.title" class="panel-card">
      <h3 class="panel-title">
        {{ section.title }}
        <span class="panel-count">
          {{ t('health.sectionCount', { ok: countOf(section, 'ok'), total: section.items.length }) }}
        </span>
      </h3>
      <ul class="check-list">
        <li v-for="(item, index) in section.items" :key="index" :class="`check-item check-item--${item.level}`">
          <i :class="iconOf(item.level)"></i>
          <span>{{ item.text }}</span>
        </li>
      </ul>
    </section>

    <!-- 运行时与路径（排查问题时要抄给别人的信息） -->
    <section v-if="data" class="panel-card">
      <h3 class="panel-title">{{ t('health.runtimeTitle') }}</h3>
      <el-descriptions :column="2" border size="small">
        <el-descriptions-item :label="t('health.runtimeDebug')">
          <el-tag :type="data.runtime.debug ? 'warning' : 'success'" size="small" effect="light">
            {{ data.runtime.debug ? t('health.debugOn') : t('health.debugOff') }}
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item :label="t('health.runtimeVersions')">
          Python {{ data.runtime.python }} · Django {{ data.runtime.django }}
        </el-descriptions-item>
        <el-descriptions-item :label="t('health.runtimeDatabase')">{{ data.runtime.database }}</el-descriptions-item>
        <el-descriptions-item :label="t('health.runtimeCache')">{{ data.runtime.cache }}</el-descriptions-item>
        <el-descriptions-item :label="t('health.runtimeMedia')" :span="2">
          <code>{{ data.runtime.media_root }}</code>
        </el-descriptions-item>
        <el-descriptions-item :label="t('health.runtimeBackup')" :span="2">
          <code>{{ data.runtime.backup_root }}</code>
        </el-descriptions-item>
      </el-descriptions>
      <p class="field-hint">{{ t('health.runtimeHint') }}</p>
    </section>
    <!-- 第 252 批：模型信息（管理端内部页，暂未接 i18n） -->
    <section v-if="data && data.model" class="panel-card model-info">
      <h3 class="panel-title">
        模型信息
        <span class="panel-count">YOLOv8n · {{ data.model.model }}</span>
      </h3>

      <el-descriptions :column="3" border size="small">
        <el-descriptions-item label="mAP@0.5">
          <strong>{{ (data.model.map50 * 100).toFixed(1) }}%</strong>
        </el-descriptions-item>
        <el-descriptions-item label="Precision">{{ (data.model.precision * 100).toFixed(0) }}%</el-descriptions-item>
        <el-descriptions-item label="Recall">{{ (data.model.recall * 100).toFixed(0) }}%</el-descriptions-item>
        <el-descriptions-item label="输入尺寸">{{ data.model.image_size }}px</el-descriptions-item>
        <el-descriptions-item label="权重体积">
          {{ (data.model.weights_size_bytes / 1024 / 1024).toFixed(1) }} MB
        </el-descriptions-item>
        <el-descriptions-item label="训练条件">{{ data.model.trained_on }}</el-descriptions-item>

        <!-- 第 449 批：模型**运行状态**（与上面的训练指标分开看） -->
        <el-descriptions-item :label="t('health.modelClasses')">
          {{ data.model.classes ?? '—' }}
        </el-descriptions-item>
        <el-descriptions-item :label="t('health.modelLoaded')">
          <el-tag v-if="data.model.loaded === true" size="small" type="success" effect="light">
            {{ t('health.modelLoadedYes') }}
          </el-tag>
          <el-tag v-else-if="data.model.loaded === false" size="small" type="info" effect="plain">
            {{ t('health.modelLoadedNo') }}
          </el-tag>
          <span v-else>—</span>
        </el-descriptions-item>
        <el-descriptions-item :label="t('health.modelWarmUp')">
          {{ data.model.warm_up_at
            ? formatTime(data.model.warm_up_at)
            : t('health.modelWarmUpNever') }}
          <span v-if="data.model.load_seconds" class="model-load-cost">
            {{ t('health.modelLoadCost', { seconds: data.model.load_seconds }) }}
          </span>
        </el-descriptions-item>
      </el-descriptions>

      <div class="model-note">
        ⚠️ 以上为<strong>训练期记录</strong>（验证集 {{ data.model.val_images.toLocaleString() }} 张），
        不是运行时实时计算 —— 仓库里没有检测标注与训练产物，无法重算 mAP；换模型后必须同步更新。
      </div>

      <div class="model-figures">
        <figure v-for="fig in data.model.figures" :key="fig.key">
          <img :src="'/model/' + fig.file" :alt="fig.label" loading="lazy" />
          <figcaption>{{ fig.label }}</figcaption>
        </figure>
      </div>

      <template v-if="data.model_runtime">
        <h4 class="model-subtitle">近 {{ data.model_runtime.days }} 天真实使用</h4>
        <el-descriptions :column="4" border size="small">
          <el-descriptions-item label="识别量">{{ data.model_runtime.total }}</el-descriptions-item>
          <el-descriptions-item label="平均置信度">
            {{ (data.model_runtime.avg_confidence * 100).toFixed(1) }}%
          </el-descriptions-item>
          <el-descriptions-item label="用户反馈准确率">
            {{ data.model_runtime.feedback.accuracy === null
              ? '—'
              : (data.model_runtime.feedback.accuracy * 100).toFixed(1) + '%' }}
          </el-descriptions-item>
          <el-descriptions-item label="准确 / 不准确">
            {{ data.model_runtime.feedback.accurate }} / {{ data.model_runtime.feedback.inaccurate }}
          </el-descriptions-item>
        </el-descriptions>

        <div v-if="data.model_runtime.top_diseases.length" class="model-top">
          <span class="model-top-label">识别最多：</span>
          <el-tag
            v-for="row in data.model_runtime.top_diseases"
            :key="row.name"
            size="small"
            effect="plain"
          >{{ row.name }} × {{ row.count }}</el-tag>
        </div>
      </template>
    </section>

    <!-- 第 448 批：数据一致性对账（同一指标在各处口径不同时的并排说明） -->
    <section v-if="consistency" class="panel-card">
      <h3 class="panel-title">
        <span>{{ t('health.consistencyTitle') }}</span>
        <span class="panel-count" :class="consistency.ok ? 'is-ok' : 'is-warn'">
          {{ consistency.ok ? t('health.consistencyOk') : t('health.consistencyMismatch') }}
        </span>
      </h3>
      <div v-for="check in consistency.checks" :key="check.key" class="check-row">
        <div class="check-head">
          <i :class="check.consistent ? 'fas fa-circle-check check-ok' : 'fas fa-triangle-exclamation check-warn'"></i>
          <strong class="check-label">{{ check.label }}</strong>
          <span v-for="v in check.values" :key="v.source" class="check-value">
            {{ v.source }} <b>{{ v.value }}</b>
          </span>
        </div>
        <div v-if="!check.consistent" class="check-note">{{ check.note }}</div>
      </div>
    </section>

    <!-- 第 452 批：识别质量（按周）—— 未收录率 / 低置信率 / 纠错率 -->
    <section v-if="quality" class="panel-card">
      <h3 class="panel-title">
        <span>{{ t('health.qualityTitle') }}</span>
        <span class="panel-count">
          {{ t('health.qualityTotals', {
            total: quality.totals.detections,
            unmatched: rateText(quality.totals.unmatched_rate),
            low: rateText(quality.totals.low_confidence_rate),
            correction: rateText(quality.totals.correction_rate),
          }) }}
        </span>
      </h3>
      <el-table :data="quality.weeks" size="small" max-height="320">
        <el-table-column :label="t('health.qualityColWeek')" min-width="168">
          <template #default="{ row }">
            <span class="quality-week">{{ row.start }} ~ {{ row.end }}</span>
            <el-tag v-if="row.is_current" size="small" type="success" effect="plain"
                    class="quality-current">{{ t('health.qualityThisWeek') }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="t('health.qualityColDetections')" prop="detections" width="90" />
        <el-table-column :label="t('health.qualityColUnmatched')" width="130">
          <template #default="{ row }">
            {{ rateText(row.unmatched_rate) }}
            <span class="quality-sub">{{ row.unmatched }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="t('health.qualityColLowConf')" width="130">
          <template #default="{ row }">
            {{ rateText(row.low_confidence_rate) }}
            <span class="quality-sub">{{ row.low_confidence }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="t('health.qualityColCorrection')" width="130">
          <template #default="{ row }">
            {{ rateText(row.correction_rate) }}
            <span class="quality-sub">{{ row.feedback_wrong }}/{{ row.feedback }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="t('health.qualityColSamples')" prop="samples_confirmed" width="110" />
      </el-table>
      <p class="quality-note">
        <i class="bi bi-info-circle"></i> {{ t('health.qualityNote', { value: quality.default_threshold }) }}
      </p>
    </section>

    <!-- 第 450 批：置信度阈值（39 类，可在线调整；只影响"低置信"标记，不丢结果） -->
    <section v-if="thresholdData" class="panel-card">
      <h3 class="panel-title">
        <span>{{ t('health.thresholdTitle') }}</span>
        <span class="panel-count">{{ t('health.thresholdHint', { value: thresholdData.default }) }}</span>
      </h3>
      <div class="threshold-actions">
        <el-button type="primary" size="small" :loading="thresholdSaving" @click="saveThresholdsNow">
          {{ t('health.thresholdSave') }}
        </el-button>
        <span class="threshold-tip">{{ t('health.thresholdTip') }}</span>
      </div>
      <el-table :data="thresholdData.items" size="small" max-height="340" class="threshold-table">
        <el-table-column :label="t('health.thresholdColClass')" prop="label" min-width="220">
          <template #default="{ row }">
            <!-- 第 453 批：主行显示中文词条名（认得出是哪个病），副行保留模型原始类名 -->
            <div class="threshold-label">{{ row.label }}</div>
            <div class="threshold-class">{{ row.label_en || row.identifier }}</div>
            <el-tag v-if="row.is_custom" size="small" type="warning" effect="plain" class="threshold-custom">
              {{ t('health.thresholdCustom') }}
            </el-tag>
            <el-tag v-if="row.orphan" size="small" type="info" effect="plain" class="threshold-custom">
              {{ t('health.thresholdOrphan') }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="t('health.thresholdColValue')" width="170">
          <template #default="{ row }">
            <el-input-number
              v-model="thresholdDraft[row.identifier]"
              :min="0" :max="1" :step="0.05" :precision="2"
              size="small" controls-position="right" style="width: 118px"
            />
          </template>
        </el-table-column>
        <el-table-column :label="t('health.thresholdColReset')" width="110">
          <template #default="{ row }">
            <el-button size="small" link @click="resetThreshold(row.identifier)">
              {{ t('health.thresholdReset') }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <!-- 第 448 批：定时任务状态（容器读不到宿主机 crontab，只报能验证的） -->
    <section v-if="taskStatus" class="panel-card">
      <h3 class="panel-title">
        <span>{{ t('health.taskTitle') }}</span>
        <span class="panel-count">{{ t('health.taskScheduleHint') }}</span>
      </h3>
      <el-alert
        v-if="taskStatus.snapshot.stale"
        type="warning"
        :closable="false"
        show-icon
        class="task-alert"
        :title="t('health.taskSnapshotStale', { days: taskStatus.snapshot.gap_days })"
      />
      <div class="task-summary">
        <span>
          {{ t('health.taskSnapshotLast', {
            date: taskStatus.snapshot.last_date || '—',
            days: taskStatus.snapshot.days_in_window,
          }) }}
        </span>
        <span>{{ t('health.taskSnapshotMissing', { count: taskStatus.snapshot.missing_dates.length }) }}</span>
        <span>
          {{ taskStatus.backup.last_name
            ? t('health.taskBackupLast', { name: taskStatus.backup.last_name })
            : t('health.taskBackupNone') }}
        </span>
        <!-- 第 554 批：以前只说"最近一份叫什么"，不说它多久之前 —— 备份挂了也看不出来 -->
        <span v-if="taskStatus.backup.age_hours !== null && taskStatus.backup.age_hours !== undefined">
          {{ t('health.taskBackupAge', { hours: taskStatus.backup.age_hours }) }}
        </span>
      </div>
      <div class="task-grid">
        <div v-for="task in taskStatus.tasks" :key="task.key" class="task-row">
          <span class="task-label">{{ task.label }}</span>
          <code class="task-cron">{{ task.schedule }}</code>
          <span class="task-last">
            {{ task.last_run ? formatTime(task.last_run) : t('health.taskNotTracked') }}
            <!-- 第 554 批：能验证的两项过期时单独标红（`stale` 为 null = 这项没法从数据判断） -->
            <el-tag v-if="task.stale" size="small" type="danger" effect="plain">
              {{ t('health.taskStaleTag') }}
            </el-tag>
          </span>
        </div>
      </div>
    </section>
  </div>
</template>

<script>
/**
 * 管理端「系统健康」（第 157 批）
 *
 * ## 为什么要有这一页
 *
 * 后端早就有 `manage.py check_env`，能查出这些**安静的故障**：
 * 依赖缺了、迁移没跑、模型文件没了、media 不可写、注销到期任务没挂、**备份过期**。
 * 但它只有命令行 —— 也就是说**只有会 SSH 上服务器的人看得见**。
 * 其中"备份挂了没人知道"最要命：等到真出事那天才发现没有可用的备份。
 *
 * 这一页把同一套检查搬到界面上，外加数据量概览与运行时信息。
 *
 * ## 它**不重写**检查
 *
 * 后端 `AdminHealthView` 直接调 `check_env --json`（第 157 批给那个命令加了
 * `--json` 与结构化 `results`）。前端只是把结果画出来 ——
 * 所以**命令行与界面永远说的是同一件事**，不会出现"界面说好、命令行说坏"。
 *
 * ## 权限：仅全权管理员
 *
 * 它会暴露服务器路径、依赖版本、是否开了 HTTPS 等部署细节，
 * 与「操作日志」同档（内容编辑员看不到，直连接口 403）。
 */
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchConsistency, fetchQualityMetrics, fetchSystemHealth, fetchTaskStatus, fetchThresholds, saveThresholds } from '@/api/health';
import { formatApiError } from '@/api/http';
import { useI18n } from '@/i18n';
import { formatTime } from '@/utils/date';

export default {
  name: 'AdminHealthView',
  setup() {
    const { t } = useI18n();
    const loading = ref(false);
    const data = ref(null);

    //: 第 448 批：数据一致性对账 + 定时任务状态（都只读、都只给全权管理员）。
    //: 单独 try/catch —— 这两个接口挂了不该让整页健康数据白屏。
    const consistency = ref(null);
    const taskStatus = ref(null);

    //: 第 450 批：置信度阈值（39 类，可在线调整；只影响 low_confidence 标记）
    const thresholdData = ref(null);
    const thresholdDraft = ref({});
    const thresholdSaving = ref(false);

    const loadThresholds = async () => {
      try {
        const data = await fetchThresholds();
        thresholdData.value = data;
        thresholdDraft.value = Object.fromEntries(
          (data.items || []).map((item) => [item.identifier, item.min_confidence]),
        );
      } catch {
        //: 没有权限（内容编辑员）时静默 —— 整页健康数据照常显示
        thresholdData.value = null;
      }
    };

    const saveThresholdsNow = async () => {
      if (!thresholdData.value) return;
      thresholdSaving.value = true;
      try {
        const items = Object.entries(thresholdDraft.value).map(([identifier, value]) => ({
          identifier, min_confidence: Number(value),
        }));
        const data = await saveThresholds(items);
        thresholdData.value = data;
        ElMessage.success(t('health.thresholdSaved', { count: data.changed || 0 }));
        await loadThresholds();
      } catch (error) {
        ElMessage.error(formatApiError(error, t('health.thresholdSaveFailed')));
      } finally {
        thresholdSaving.value = false;
      }
    };

    const resetThreshold = (identifier) => {
      if (!thresholdData.value) return;
      thresholdDraft.value = {
        ...thresholdDraft.value,
        [identifier]: thresholdData.value.default,
      };
    };

    //: 第 452 批：识别质量（按周）—— 未收录率 / 低置信率 / 纠错率
    const quality = ref(null);

    const loadQuality = async () => {
      try {
        quality.value = await fetchQualityMetrics(8);
      } catch {
        quality.value = null;
      }
    };

    /** 比例显示：\`null\` 表示"这一周没有样本"，显示「—」而不是 0% */
    const rateText = (value) => (value === null || value === undefined
      ? '—'
      : `${(value * 100).toFixed(1)}%`);

    const loadExtras = async () => {
      const [cons, tasks] = await Promise.allSettled([
        fetchConsistency(), fetchTaskStatus(), loadThresholds(), loadQuality(),
      ]);
      consistency.value = cons.status === 'fulfilled' ? cons.value : null;
      taskStatus.value = tasks.status === 'fulfilled' ? tasks.value : null;
    };

    const load = async () => {
      loading.value = true;
      try {
        const [health] = await Promise.all([fetchSystemHealth(), loadExtras()]);
        data.value = health;
      } catch (error) {
        ElMessage.error(formatApiError(error, t('health.loadFailed')));
      } finally {
        loading.value = false;
      }
    };

    const sections = computed(() => data.value?.sections || []);

    const alertType = computed(() => {
      const level = data.value?.level;
      if (level === 'fail') return 'error';
      if (level === 'warn') return 'warning';
      return 'success';
    });

    const overallTitle = computed(() => {
      const level = data.value?.level;
      if (level === 'fail') return t('health.overallFail');
      if (level === 'warn') return t('health.overallWarn');
      return t('health.overallOk');
    });

    /** 快照格子的状态：没记录 = 灰（说明那天定时任务没跑） */
    const dayClass = (day) => {
      if (!day.recorded) return 'trend-cell--missing';
      if (day.level === 'fail') return 'trend-cell--fail';
      if (day.level === 'warn') return 'trend-cell--warn';
      return 'trend-cell--ok';
    };

    /** 悬停提示：日期 + 等级 + 问题/提示数（有要点就附上） */
    const trendTitle = (day) => {
      if (!day.recorded) return t('health.trendMissing', { date: day.date });
      const base = t('health.trendCell', {
        date: day.date, problems: day.problem_count, warnings: day.warning_count,
      });
      return day.notes ? `${base}\n${day.notes}` : base;
    };

    const iconOf = (level) => ({
      ok: 'fas fa-circle-check',
      warn: 'fas fa-triangle-exclamation',
      fail: 'fas fa-circle-xmark',
    }[level] || 'fas fa-circle-info');

    const countOf = (section, level) => section.items.filter((i) => i.level === level).length;

    /**
     * 第 554 批：定时任务断档横幅。
     *
     * 只有"能从数据验证"的两项会被标记（健康快照 / 数据备份）——其余任务在宿主机
     * crontab 里，容器读不到，不假装知道。任务悄悄停了是典型的"安静的故障"：
     * 管理员不会天天滚到面板底部数日期，所以把结论顶到页首。
     */
    const taskStaleBanner = computed(() => {
      const status = taskStatus.value;
      if (!status?.summary?.stale_count) return '';
      const labels = new Map((status.tasks || []).map((row) => [row.key, row.label]));
      const names = (status.summary.stale_keys || []).map((key) => labels.get(key) || key);
      return t('health.taskStaleBody', { items: names.join(' / ') });
    });

    onMounted(load);

    return {
      t, loading, data, sections, alertType, overallTitle, iconOf, countOf, load,
      consistency, taskStatus, formatTime, taskStaleBanner,
      thresholdData, thresholdDraft, thresholdSaving, saveThresholdsNow, resetThreshold,
      quality, rateText,
      dayClass, trendTitle,
    };
  },
};
</script>

<style scoped>
/* 第 252 批：模型信息卡片 */
.model-note {
  margin: 12px 0;
  padding: 10px 14px;
  border-radius: 10px;
  background: #fff8e6;
  color: #8a6d1f;
  font-size: 12.5px;
  line-height: 1.7;
}

.model-figures {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 14px;
  margin: 14px 0;
}

.model-figures figure {
  margin: 0;
  text-align: center;
}

.model-figures img {
  width: 100%;
  border-radius: 10px;
  border: 1px solid var(--border, #e2ebe5);
  background: #fff;
}

.model-figures figcaption {
  margin-top: 6px;
  font-size: 12px;
  color: var(--ink-500, #78897f);
}

.model-subtitle {
  margin: 18px 0 10px;
  font-size: 14px;
  color: var(--ink-700, #2f4238);
}

.model-top {
  margin-top: 12px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.model-top-label {
  font-size: 12.5px;
  color: var(--ink-500, #78897f);
}

.overall {
  margin-bottom: 14px;
}

/* 第 554 批：定时任务断档横幅（页首、红底，别再往下滚才看见） */
.task-stale-banner {
  margin-bottom: 14px;
}

.task-stale-banner .line {
  margin: 2px 0 0;
  font-size: 12.5px;
}

.overall-list {
  margin-top: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.line {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
}

.line--fail {
  color: var(--el-color-danger);
}

.line--warn {
  color: var(--el-color-warning);
}

.panel-card {
  margin-bottom: 14px;
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: #fff;
}

.panel-title {
  margin: 0 0 10px;
  font-size: 14px;
  font-weight: 600;
  color: var(--ink-800);
  display: flex;
  align-items: center;
  gap: 10px;
}

.panel-count {
  font-size: 12px;
  font-weight: 400;
  color: var(--ink-400, #9dada5);
}

.check-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.check-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 13px;
  line-height: 1.6;
}

.check-item i {
  margin-top: 3px;
}

.check-item--ok i {
  color: var(--el-color-success);
}

.check-item--warn {
  color: var(--el-color-warning);
}

.check-item--fail {
  color: var(--el-color-danger);
}

.trend {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.trend-cell {
  flex: 1 1 46px;
  min-width: 46px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 6px 2px;
  border-radius: 8px;
  background: var(--ink-50);
}

.trend-dot {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: var(--ink-300, #c9d5cd);
}

.trend-day {
  font-size: 11px;
  color: var(--ink-400, #9dada5);
}

.trend-cell--ok .trend-dot { background: var(--el-color-success); }
.trend-cell--warn .trend-dot { background: var(--el-color-warning); }
.trend-cell--fail .trend-dot { background: var(--el-color-danger); }
.trend-cell--missing { background: repeating-linear-gradient(45deg, #f6f8f6, #f6f8f6 4px, #eef2ef 4px, #eef2ef 8px); }

.field-hint {
  margin: 10px 0 0;
  font-size: 12px;
  color: var(--ink-400, #9dada5);
}
/* 第 448 批：一致性对账 + 任务状态 */
.check-row {
  padding: 8px 0;
  border-bottom: 1px dashed var(--ink-100, #eceff3);
}
.check-row:last-child {
  border-bottom: 0;
}
.check-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 13px;
}
.check-label {
  min-width: 92px;
}
.check-value {
  color: var(--ink-500, #667085);
}
.check-ok {
  color: #12b76a;
}
.check-warn {
  color: #f79009;
}
.check-note {
  margin-top: 4px;
  font-size: 12px;
  color: var(--ink-400, #8a8f98);
}
.panel-count.is-ok {
  color: #12b76a;
}
.panel-count.is-warn {
  color: #f79009;
}
.task-alert {
  margin: 8px 0;
}
.task-summary {
  display: flex;
  gap: 18px;
  flex-wrap: wrap;
  font-size: 13px;
  color: var(--ink-500, #667085);
  margin-bottom: 8px;
}
.task-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 6px 18px;
}
.task-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-size: 12.5px;
}
.task-label {
  min-width: 96px;
  color: var(--ink-600, #475467);
}
.task-cron {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11.5px;
  color: var(--ink-400, #98a2b3);
}
.task-last {
  margin-left: auto;
  color: var(--ink-500, #667085);
}

/* 第 449 批：模型加载耗时小字 */
.model-load-cost {
  margin-left: 6px;
  font-size: 12px;
  color: var(--ink-400, #98a2b3);
}

/* 第 450 批：置信度阈值面板 */
.threshold-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 6px 0 10px;
}
.threshold-tip {
  font-size: 12px;
  color: var(--ink-400, #98a2b3);
}
.threshold-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink-800, #1f2937);
}
.threshold-class {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11.5px;
  color: var(--ink-400, #98a2b3);
}
.threshold-custom {
  margin-left: 8px;
}

/* 第 452 批：识别质量面板 */
.quality-week {
  font-variant-numeric: tabular-nums;
}
.quality-current {
  margin-left: 6px;
}
.quality-sub {
  margin-left: 6px;
  font-size: 11.5px;
  color: var(--ink-400, #98a2b3);
}
.quality-note {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--ink-400, #98a2b3);
}

</style>
