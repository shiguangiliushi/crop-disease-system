<template>
  <div class="admin-feedback tinted-page">
    <!-- 第 117 批：原来的「返回」按钮已移除（本页现在在管理后台外壳里，左侧栏就是导航） -->

    <!-- 页头（第 29 批：全局 .admin-hero 已升级为深绿实底 + 白色文字） -->
    <header class="admin-hero">
      <div class="admin-hero-main">
        <span class="admin-hero-icon"><i class="fas fa-comment-dots"></i></span>
        <div>
          <h1>{{ t('feedbackAdmin.title') }}</h1>
          <p>
            {{ t('feedbackAdmin.subtitle') }}
          </p>
        </div>
      </div>
      <div class="admin-hero-actions">
        <!--: 第 225 批（P2-8）：按**当前筛选**导出 CSV（后端复用同一套 get_queryset） -->
        <!-- 第 451 批：导出待训练集（zip：manifest.csv + images/），供复训/误判分析 -->
        <el-button plain :loading="exportingTraining" @click="exportTraining">
          <i class="fas fa-box-archive"></i> {{ t('feedbackAdmin.exportTraining') }}
        </el-button>
        <el-button plain :loading="exporting" @click="exportCsv">
          <i class="fas fa-file-csv"></i> {{ t('feedbackAdmin.exportCsv') }}
        </el-button>
        <el-button plain :loading="loading" @click="loadList">
          <i class="fas fa-sync-alt"></i> {{ t('common.refresh') }}
        </el-button>
      </div>
    </header>

    <!-- 筛选 -->
    <div class="filter-bar">
      <!-- 第 88 批：清空下拉也要重查（el-select 的清除不发 change，只发 clear） -->
      <el-select v-model="filters.status" :placeholder="t('feedbackAdmin.statusFilter')" clearable style="width: 140px" @change="handleFilter" @clear="handleFilter">
        <el-option :label="t('feedbackAdmin.statusPending')" value="pending" />
        <el-option :label="t('feedbackAdmin.statusProcessing')" value="processing" />
        <el-option :label="t('feedbackAdmin.statusResolved')" value="resolved" />
      </el-select>
      <el-select v-model="filters.category" :placeholder="t('feedbackAdmin.categoryFilter')" clearable style="width: 150px" @change="handleFilter" @clear="handleFilter">
        <el-option :label="t('feedbackAdmin.catSuggestion')" value="suggestion" />
        <el-option :label="t('feedbackAdmin.catBug')" value="bug" />
        <el-option :label="t('feedbackAdmin.catRecognition')" value="recognition" />
        <el-option :label="t('feedbackAdmin.catOther')" value="other" />
      </el-select>
      <!-- 第 224 批：后端早就支持 is_correct / verify_status / 时间范围，
           前端一直只给"状态 / 类型 / 关键字" —— 想筛"识别错的"或"待确认样本"
           只能自己翻页找。 -->
      <el-select v-model="filters.is_correct" :placeholder="t('feedbackAdmin.filterIsCorrect')" clearable style="width: 130px" @change="handleFilter" @clear="handleFilter">
        <el-option :label="t('feedbackAdmin.isCorrectTrue')" value="true" />
        <el-option :label="t('feedbackAdmin.isCorrectFalse')" value="false" />
      </el-select>
      <el-select v-model="filters.verify_status" :placeholder="t('feedbackAdmin.filterVerifyStatus')" clearable style="width: 140px" @change="handleFilter" @clear="handleFilter">
        <el-option :label="t('feedbackAdmin.verifyPending')" value="pending" />
        <el-option :label="t('feedbackAdmin.verifyConfirmed')" value="confirmed" />
        <el-option :label="t('feedbackAdmin.verifyRejected')" value="rejected" />
      </el-select>
      <el-date-picker
        v-model="dateRange"
        type="daterange"
        value-format="YYYY-MM-DD"
        :start-placeholder="t('feedbackAdmin.dateRange')"
        end-placeholder=" "
        style="width: 240px"
        @change="handleFilter"
      />
      <el-input
        v-model="filters.search"
        :placeholder="t('feedbackAdmin.searchPlaceholder')"
        clearable
        style="width: 260px"
        @clear="handleFilter"
        @keyup.enter="handleFilter"
      >
        <template #prefix><i class="fas fa-search"></i></template>
        <template #append>
          <el-button @click="handleFilter"><i class="fas fa-search"></i></el-button>
        </template>
      </el-input>
      <!-- 第 636 批：清旧账时按最久未处理排序（写进 URL：?ordering=timestamp；后端白名单） -->
      <el-select v-model="ordering" :placeholder="t('feedbackAdmin.sortFilter')" style="width: 128px" @change="handleFilter">
        <el-option :label="t('feedbackAdmin.sortNewest')" value="-timestamp" />
        <el-option :label="t('feedbackAdmin.sortOldest')" value="timestamp" />
      </el-select>
      <span class="total-hint">{{ t('feedbackAdmin.totalHint', { count: total }) }}</span>
    </div>

    <!-- 状态统计（第 28 批：原来整页只有裸标题 + 白卡片，观感"太白"） -->
    <div class="admin-stats">
      <div class="stat-tile">
        <span class="stat-tile-icon"><i class="fas fa-inbox"></i></span>
        <div>
          <div class="stat-tile-value">{{ stats.total }}</div>
          <div class="stat-tile-label">{{ t('feedbackAdmin.statTotal') }}</div>
        </div>
      </div>
      <div
        class="stat-tile stat-tile--pending clickable"
        :class="{ active: filters.status === 'pending' }"
        :title="t('feedbackAdmin.clickToFilter')"
        @click="filterByStatus('pending')"
      >
        <span class="stat-tile-icon"><i class="fas fa-hourglass-half"></i></span>
        <div>
          <div class="stat-tile-value">{{ stats.pending }}</div>
          <div class="stat-tile-label">{{ t('feedbackAdmin.statusPending') }}</div>
        </div>
      </div>
      <div
        class="stat-tile stat-tile--processing clickable"
        :class="{ active: filters.status === 'processing' }"
        :title="t('feedbackAdmin.clickToFilter')"
        @click="filterByStatus('processing')"
      >
        <span class="stat-tile-icon"><i class="fas fa-spinner"></i></span>
        <div>
          <div class="stat-tile-value">{{ stats.processing }}</div>
          <div class="stat-tile-label">{{ t('feedbackAdmin.statusProcessing') }}</div>
        </div>
      </div>
      <div
        class="stat-tile stat-tile--ok clickable"
        :class="{ active: filters.status === 'resolved' }"
        :title="t('feedbackAdmin.clickToFilter')"
        @click="filterByStatus('resolved')"
      >
        <span class="stat-tile-icon"><i class="fas fa-circle-check"></i></span>
        <div>
          <div class="stat-tile-value">{{ stats.resolved }}</div>
          <div class="stat-tile-label">{{ t('feedbackAdmin.statusResolved') }}</div>
        </div>
      </div>
      <!--: 第 224 批：样本池的待确认量 —— 它决定 `export_feedback_dataset` 能导出多少，
           原来这个数字只在 Django 原生 admin 里看得到。 -->
      <div class="stat-tile">
        <span class="stat-tile-icon"><i class="fas fa-microscope"></i></span>
        <div>
          <div class="stat-tile-value">{{ stats.samples_pending }}</div>
          <div class="stat-tile-label">{{ t('feedbackAdmin.statSamplesPending') }}</div>
        </div>
      </div>
    </div>

    <!-- 列表头条（第 29 批：原来列表直接铺在白底上，加一条着色头条 + 状态图例）
         各条反馈本身是独立卡片，所以这里只放一条"头条"，不再套一层白卡片外壳 -->
    <div class="panel-head list-panel-head">
      <span class="panel-icon"><i class="fas fa-comments"></i></span>
      <h3 class="panel-title">{{ t('feedbackAdmin.listTitle') }}</h3>
      <span class="panel-count">{{ t('feedbackAdmin.totalCount', { count: total }) }}</span>
      <div class="panel-head-right">
        <span class="legend"><i class="legend-dot is-pending"></i>{{ t('feedbackAdmin.statusPending') }}</span>
        <span class="legend"><i class="legend-dot is-processing"></i>{{ t('feedbackAdmin.statusProcessing') }}</span>
        <span class="legend"><i class="legend-dot is-resolved"></i>{{ t('feedbackAdmin.statusResolved') }}</span>
      </div>
    </div>

    <!--
      第 138 批：批量操作条
      ------------------------------------------------------------------
      在此之前列表页**没有任何多选** —— 10 条同类反馈要改状态就得点 10 轮弹窗。
      更别扭的是后端 `POST /api/feedback/bulk-status/` 第 100 批就写好了（规则齐全），
      却因为前端没接而成为死接口。这条工具栏就是它的入口。
      只有全权管理员才看得到「批量删除」（不可逆；编辑员即便能看全部反馈也不给）。
    -->
    <div v-if="selectable" class="bulk-bar">
      <el-checkbox
        :model-value="allPageSelected"
        :indeterminate="somePageSelected"
        @change="toggleSelectAllPage"
      >
        {{ t('feedbackAdmin.selectAllPage') }}
      </el-checkbox>
      <span v-if="selectedIds.length" class="bulk-count">
        {{ t('feedbackAdmin.selectedCount', { count: selectedIds.length }) }}
      </span>
      <div class="bulk-actions">
        <el-button
          size="small"
          type="primary"
          :disabled="selectedIds.length === 0"
          @click="openBulkStatus"
        >
          <i class="fas fa-list-check"></i> {{ t('feedbackAdmin.bulkStatusAction') }}
        </el-button>
        <!--: 第 224 批：批量确认/排除样本（逐条成败由后端返回，不整体失败） -->
        <el-button
          size="small"
          plain
          type="success"
          :disabled="selectedIds.length === 0"
          :loading="verifyingId === 'bulk'"
          @click="bulkChangeSamples('confirmed')"
        >
          <i class="fas fa-check-double"></i> {{ t('feedbackAdmin.confirmSample') }}
        </el-button>
        <el-button
          size="small"
          plain
          type="danger"
          :disabled="selectedIds.length === 0"
          :loading="verifyingId === 'bulk'"
          @click="bulkChangeSamples('rejected')"
        >
          <i class="fas fa-ban"></i> {{ t('feedbackAdmin.rejectSample') }}
        </el-button>
        <el-button
          v-if="canDeleteOthers"
          size="small"
          type="danger"
          plain
          :disabled="selectedIds.length === 0"
          :loading="bulkDeleting"
          @click="bulkRemove"
        >
          <i class="fas fa-trash"></i> {{ t('feedbackAdmin.bulkDeleteAction') }}
        </el-button>
        <el-button v-if="selectedIds.length" size="small" text @click="clearSelection">
          {{ t('feedbackAdmin.clearSelection') }}
        </el-button>
      </div>
    </div>

    <el-skeleton v-if="loading" :rows="6" animated />
    <!--: 第 225 批（P2-10）：空态要说清楚"是没数据，还是被筛掉了"，并给一键出路 -->
    <el-empty
      v-else-if="items.length === 0"
      :description="hasActiveFilter ? t('feedbackAdmin.emptyFiltered') : t('feedbackAdmin.empty')"
    >
      <!-- 第 448 批：侧栏角标（待处理）与列表口径不同，空态里直接把"待处理共 N 条"说出来，
           用户就不会以为"角标有数字、列表是 0"是统计坏了。 -->
      <p v-if="stats.pending" class="empty-pending-hint">
        {{ t('feedbackAdmin.emptyPendingHint', { count: stats.pending }) }}
      </p>
      <el-button v-if="hasActiveFilter" size="small" @click="clearFilters">
        {{ t('feedbackAdmin.clearFilters') }}
      </el-button>
    </el-empty>

    <div v-else class="feedback-list">
      <div
        v-for="item in items"
        :key="item.id"
        class="feedback-item"
        :class="`is-${item.status}`"
      >
        <div class="item-head">
          <!-- 第 138 批：多选（只有能操作反馈的人看得到多选框） -->
          <el-checkbox
            v-if="selectable"
            class="item-check"
            :model-value="selectedIds.includes(item.id)"
            @change="toggleSelect(item.id)"
          />
          <!-- 提交人：这就是管理员要看的"用户名字" -->
          <span class="submitter">
            <i class="fas fa-user"></i>
            {{ item.user || t('feedbackAdmin.unknownUser') }}
          </span>
          <el-tag size="small" :type="categoryTagType(item.category)">{{ categoryLabel(item.category) }}</el-tag>
          <el-tag size="small" :type="statusTagType(item.status)" effect="light">{{ statusLabel(item.status) }}</el-tag>
          <span class="item-time">{{ formatTime(item.timestamp) }}</span>
          <div class="item-actions">
            <el-button size="small" type="primary" plain @click="openReply(item)">
              <i class="fas fa-reply"></i> {{ item.admin_reply ? t('feedbackAdmin.editReply') : t('feedbackAdmin.replyAction') }}
            </el-button>
            <!-- 第 635 批：带编号预填问题跳到系统助手（只预填、不自动发送；可改成回复/确认样本） -->
            <el-button
              size="small"
              plain
              :title="t('feedbackAdmin.askAssistantHint')"
              @click="askAssistant(item)"
            >
              <i class="fas fa-comments"></i> {{ t('feedbackAdmin.askAssistant') }}
            </el-button>
            <!--
              第 126 批：删除只给**全权管理员**。
              产品口径：信息编辑员可以看、可以回复，但"删别人的反馈"是不可逆动作，
              不给编辑员（后端 FeedbackView.destroy 也有同一道守卫，见 views.py）。
              前端隐藏只是不画这个按钮；接口那边是 403。
            -->
            <el-button
              v-if="canDeleteOthers"
              size="small"
              text
              type="danger"
              :loading="deletingId === item.id"
              @click="removeItem(item)"
            >
              <i class="fas fa-trash"></i> {{ t('feedbackAdmin.delete') }}
            </el-button>
          </div>
        </div>

        <p class="item-content">{{ localizedField(item, 'suggestion') || t('feedbackAdmin.noText') }}</p>

        <div v-if="item.image_url" class="item-image">
          <el-image
            :src="item.image_url"
            :preview-src-list="[item.image_url]"
            fit="cover"
            preview-teleported
          />
        </div>

        <div v-if="item.disease_name || item.is_correct !== null" class="item-context">
          <i class="fas fa-microscope"></i>
          <!-- 第 79 批：病害名是提交时的中文快照，后端按名字回查百科给出英文名 -->
          <template v-if="item.disease_name">{{ t('feedbackAdmin.detectResult', { name: localizedField(item, 'disease_name') }) }}</template>
          <template v-if="item.confidence !== null && item.confidence !== undefined">
            · {{ t('feedbackAdmin.confidence', { value: (item.confidence * 100).toFixed(1) }) }}
          </template>
          <template v-if="item.is_correct !== null && item.is_correct !== undefined">
            · {{ t('feedbackAdmin.userSays', { verdict: item.is_correct ? t('feedbackAdmin.correct') : t('feedbackAdmin.incorrect') }) }}
          </template>
        </div>

        <!--: ⚠️ 第 224 批：**识别纠错样本的闭环**。
             后端一直下发 verify_status / corrected_pest_name / detection_summary，
             但网页后台一个都没显示，也不能改 —— 管理员只能进 Django 原生 admin 勾选
             "确认/排除"，于是三步闭环（提交 → 人工确认 → 导出训练集）断在中间，
            且断在网页之外。 -->
        <div v-if="item.is_trainable" class="item-sample">
          <el-tag size="small" :type="verifyTagType(item.verify_status)" effect="light">
            {{ t('feedbackAdmin.sampleLabel') }}：{{ verifyLabel(item.verify_status) }}
          </el-tag>
          <span v-if="item.corrected_pest_name" class="sample-corrected">
            {{ t('feedbackAdmin.correctedTo', { name: item.corrected_pest_name }) }}
          </span>
          <span v-if="item.detection_info || item.detection_summary" class="sample-summary">
            <i class="fas fa-link"></i> {{ formatDetection(item) }}
          </span>
          <RouterLink
            v-if="item.detection_id"
            :to="{ path: '/history', query: { record: item.detection_id } }"
            class="sample-link"
          >
            {{ t('feedbackAdmin.viewDetection') }} <i class="fas fa-arrow-up-right-from-square"></i>
          </RouterLink>
          <span class="sample-actions">
            <el-button
              size="small"
              type="success"
              plain
              :loading="verifyingId === item.id"
              :disabled="item.verify_status === 'confirmed'"
              @click="changeSample(item, 'confirmed')"
            >{{ t('feedbackAdmin.confirmSample') }}</el-button>
            <el-button
              size="small"
              type="danger"
              plain
              :loading="verifyingId === item.id"
              :disabled="item.verify_status === 'rejected'"
              @click="changeSample(item, 'rejected')"
            >{{ t('feedbackAdmin.rejectSample') }}</el-button>
            <el-button
              v-if="item.verify_status !== 'pending'"
              size="small"
              text
              :loading="verifyingId === item.id"
              @click="changeSample(item, 'pending')"
            >{{ t('feedbackAdmin.resetSample') }}</el-button>
          </span>
        </div>

        <!--: 第 225 批（P2-7）：管理员要能看见联系方式，否则这个字段白填 -->
        <div v-if="item.contact" class="item-contact">
          <i class="fas fa-address-book"></i> {{ item.contact }}
        </div>

        <div v-if="item.admin_reply" class="item-reply">
          <strong><i class="fas fa-reply-all"></i> {{ t('feedbackAdmin.adminReply') }}</strong>
          <p>{{ localizedField(item, 'admin_reply') }}</p>
          <span v-if="item.handled_at" class="reply-time">{{ t('feedbackAdmin.handledAt', { time: formatTime(item.handled_at) }) }}</span>
        </div>
      </div>
    </div>

    <!-- 分页（第 89 批：原来是"加载更多"按钮 —— 反馈一多就得一直往下拉，
         拉到第 30 条之后想回到前面只能重新往下拉。改成真分页：
         可以跳页、可以改每页条数，删掉当前页最后一条会自动退到上一页。 -->
    <div v-if="total > 0" class="pagination-wrap">
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :page-sizes="[10, 20, 50]"
        layout="total, sizes, prev, pager, next, jumper"
        :total="total"
        background
        @size-change="handleSizeChange"
        @current-change="loadList"
      />
    </div>

    <!-- 回复 / 处理 -->
    <el-dialog v-model="replyVisible" :title="t('feedbackAdmin.replyTitle')" width="520px" :close-on-click-modal="false">
      <el-form label-width="80px" @submit.prevent>
        <el-form-item :label="t('feedbackAdmin.submitter')">
          <el-input :model-value="current?.user || t('feedbackAdmin.unknownUser')" disabled />
        </el-form-item>
        <!--: 第 225 批（P2-7）：追问细节要靠它 -->
        <el-form-item v-if="current?.contact" :label="t('feedback.contact')">
          <el-input :model-value="current.contact" disabled />
        </el-form-item>
        <el-form-item :label="t('feedbackAdmin.originalContent')">
          <el-input :model-value="localizedField(current, 'suggestion') || t('feedbackAdmin.noText')" type="textarea" :rows="3" disabled />
        </el-form-item>
        <!--: 第 224 批：弹窗里补上**截图与识别摘要** ——
             原来只有"提交人 + 原文 + 状态 + 回复框"，管理员想核对"用户说识别错了，
             到底是哪张图、当时判成了什么"，得关掉弹窗回到卡片上看。 -->
        <el-form-item v-if="current?.image_url" :label="t('feedbackAdmin.screenshot')">
          <el-image
            :src="current.image_url"
            :preview-src-list="[current.image_url]"
            fit="contain"
            preview-teleported
            style="max-height: 160px"
          />
        </el-form-item>
        <el-form-item v-if="current?.detection_summary || current?.corrected_pest_name"
                      :label="t('feedbackAdmin.sampleLabel')">
          <div class="reply-context">
            <span v-if="current?.detection_info || current?.detection_summary">{{ formatDetection(current) }}</span>
            <span v-if="current?.corrected_pest_name" class="sample-corrected">
              {{ t('feedbackAdmin.correctedTo', { name: current.corrected_pest_name }) }}
            </span>
            <RouterLink
              v-if="current?.detection_id"
              :to="{ path: '/history', query: { record: current.detection_id } }"
              class="sample-link"
              @click="replyVisible = false"
            >{{ t('feedbackAdmin.viewDetection') }}</RouterLink>
          </div>
        </el-form-item>
        <el-form-item :label="t('feedbackAdmin.statusFilter')">
          <el-radio-group v-model="replyForm.status">
            <!-- Element Plus 2.6+：value 是绑定值，插槽是显示文案 -->
            <el-radio-button value="pending">{{ t('feedbackAdmin.statusPending') }}</el-radio-button>
            <el-radio-button value="processing">{{ t('feedbackAdmin.statusProcessing') }}</el-radio-button>
            <el-radio-button value="resolved">{{ t('feedbackAdmin.statusResolved') }}</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <!--: 第 225 批（P2-9）：常用回复模板。同类问题一天回十遍，不该回回重打。 -->
        <el-form-item :label="t('feedbackAdmin.replyTemplates')">
          <div class="reply-templates">
            <el-button
              v-for="tpl in replyTemplates"
              :key="tpl.key"
              size="small"
              text
              @click="applyTemplate(tpl.key)"
            >{{ tpl.label }}</el-button>
          </div>
        </el-form-item>
        <el-form-item :label="t('feedbackAdmin.replyContent')">
          <el-input
            v-model="replyForm.admin_reply"
            type="textarea"
            :rows="4"
            maxlength="500"
            show-word-limit
            :placeholder="t('feedbackAdmin.replyPlaceholder')"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="replyVisible = false">{{ t('common.cancel') }}</el-button>
        <el-button type="primary" :loading="replying" @click="submitReply">{{ t('profile.save') }}</el-button>
      </template>
    </el-dialog>

    <!--
      批量流转状态（第 138 批）
      ------------------------------------------------------------------
      与单条回复同一条规则：**标记「已处理」必须填回复内容**（后端也是 400）。
      所以这里把"回复内容"做成必填条件而不是可选装饰 —— 否则用户会看到
      "已处理"却没有任何交代，那比不处理还糟。
    -->
    <el-dialog
      v-model="bulkStatusVisible"
      :title="t('feedbackAdmin.bulkStatusTitle', { count: selectedIds.length })"
      width="520px"
      :close-on-click-modal="false"
    >
      <el-form label-position="top">
        <el-form-item :label="t('feedbackAdmin.statusFilter')">
          <el-radio-group v-model="bulkStatusForm.status">
            <el-radio-button value="pending">{{ t('feedbackAdmin.statusPending') }}</el-radio-button>
            <el-radio-button value="processing">{{ t('feedbackAdmin.statusProcessing') }}</el-radio-button>
            <el-radio-button value="resolved">{{ t('feedbackAdmin.statusResolved') }}</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item
          :label="t('feedbackAdmin.replyContent')"
          :required="bulkStatusForm.status === 'resolved'"
        >
          <el-input
            v-model="bulkStatusForm.admin_reply"
            type="textarea"
            :rows="4"
            maxlength="500"
            show-word-limit
            :placeholder="bulkStatusForm.status === 'resolved'
              ? t('feedbackAdmin.bulkReplyRequired')
              : t('feedbackAdmin.bulkReplyOptional')"
          />
          <p class="field-hint">{{ t('feedbackAdmin.bulkReplyHint') }}</p>
          <!-- 回复不是"只写给自己看"：提交后这些用户会收到站内通知 -->
          <p v-if="bulkStatusForm.status === 'resolved' && bulkStatusForm.admin_reply.trim()"
             class="field-hint is-warn">
            {{ t('feedbackAdmin.bulkNotifyHint', { users: selectedUserCount, count: selectedIds.length }) }}
          </p>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="bulkStatusVisible = false">{{ t('common.cancel') }}</el-button>
        <el-button
          type="primary"
          :loading="bulkStatusSubmitting"
          :disabled="bulkStatusForm.status === 'resolved' && !bulkStatusForm.admin_reply.trim()"
          @click="submitBulkStatus"
        >
          {{ t('feedbackAdmin.bulkStatusSubmit') }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
/**
 * 管理端「意见反馈管理」（第 27 批新增）
 *
 * 解决两个实际问题：
 *  1. 管理板块里此前**没有任何反馈入口**（只有新闻管理 / 病害百科维护）；
 *  2. 反馈列表里**看不到提交人**，管理员无法知道是谁提的。
 *
 * 后端：GET /feedback/（管理员返回全部，支持 category/status/search 筛选）
 *      POST /feedback/{id}/reply/（管理员回复并流转状态）
 */
import { computed, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { exportFeedbackCsv, exportTrainingSet, fetchFeedbackStats, verifyFeedbackSample, bulkVerifyFeedbackSamples, fetchMyFeedback, replyFeedback, deleteFeedback, bulkDeleteFeedback, bulkUpdateFeedbackStatus } from '@/api/feedback';
import { formatApiError } from '@/api/http';
import { formatTime } from '@/utils/date';
import { useI18n } from '@/i18n';  // 第 67 批：多语言
import { useLocalized } from '@/utils/localized';  // 第 79 批：病害名等内容数据
import { useQueryState } from '@/composables/useQueryState';  // 第 98 批：筛选/分页进 URL
import { useAuthStore } from '@/stores/auth';  // 第 126 批：按能力决定"删除"按钮是否显示
import { useRouter } from 'vue-router';
import { feedbackAssistantRoute } from '@/utils/feedbackAssistant';  // 第 635 批：反馈卡「问助手」预填

export default {
  name: 'AdminFeedbackView',
  setup() {
    const { t, locale } = useI18n();  // 必须在 setup 内取，模板才能拿到（locale：第 226 批）
    const { localizedField } = useLocalized();  // 第 79 批：病害名（中文快照 → 英文）
    const authStore = useAuthStore();
    const router = useRouter();

    /** 第 635 批：把这条反馈交给助手 —— 问题里带明确编号（目标来自原话），只预填不自动提交 */
    const askAssistant = (item) => {
      const target = feedbackAssistantRoute(item);
      if (target) router.push(target).catch(() => {});
    };

    /**
     * 能不能删除反馈（第 126 批）
     *
     * 产品口径：信息编辑员可以看、可以回复，但**不能删别人的反馈**（不可逆动作）。
     * 判断用 `isAdmin`（= 三项能力齐全，即全权管理员），与后端
     * `FeedbackView.destroy` 里的 `is_full_admin()` 守卫同一口径。
     * 自己提交的反馈仍然可以撤回 —— 但这一页是管理端列表（不区分提交人），
     * 所以这里按最严的来：非全权管理员不显示删除按钮。
     */
    const canDeleteOthers = computed(() => Boolean(authStore.isAdmin));
    const items = ref([]);
    // 选中的行（当前页）——批量操作的"影响预览"要靠它算涉及人数
    const selectedRows = computed(() => items.value.filter((row) => selectedIds.value.includes(row.id)));
    const selectedUserCount = computed(
      () => new Set(selectedRows.value.map((row) => row.user).filter(Boolean)).size,
    );
    const total = ref(0);
    const loading = ref(false);
    const page = ref(1);
    // 第 89 批：每页条数改成响应式（原来是常量 10，分页器要能改它）
    const pageSize = ref(10);
    const deletingId = ref(null);

    // -- 多选与批量操作（第 138 批）----------------------------------------
    /**
     * 谁能多选：能操作反馈的人（有 feedback 模块）—— 与后端批量接口的
     * `IsFeedbackEditor` 同一口径。普通用户看到的是自己的反馈列表，
     * 给他多选没有意义（他既不能改状态也没有批量接口权限）。
     */
    const selectable = computed(() => authStore.hasContentModule?.('feedback')
      || authStore.hasCapability?.('content'));

    const selectedIds = ref([]);
    const bulkStatusVisible = ref(false);
    const bulkStatusSubmitting = ref(false);
    const bulkDeleting = ref(false);
    const bulkStatusForm = ref({ status: 'processing', admin_reply: '' });

    const allPageSelected = computed(() => (
      items.value.length > 0 && items.value.every((item) => selectedIds.value.includes(item.id))
    ));
    const somePageSelected = computed(() => (
      selectedIds.value.length > 0 && !allPageSelected.value
    ));

    const toggleSelect = (id) => {
      const index = selectedIds.value.indexOf(id);
      if (index === -1) selectedIds.value.push(id);
      else selectedIds.value.splice(index, 1);
    };

    /** 全选/取消全选**本页**（不是全库 —— 跨页选择会让人误删看不见的东西） */
    const toggleSelectAllPage = () => {
      selectedIds.value = allPageSelected.value ? [] : items.value.map((item) => item.id);
    };

    const clearSelection = () => { selectedIds.value = []; };

    // ⚠️ 「翻页/换筛选时清空选择」的那个 watch **不能写在这里** ——
    //    它的取值函数会立刻读 `filters.value`，而 `const filters = ref(...)` 在下面才声明，
    //    于是抛 `Cannot access 'filters' before initialization`（TDZ）。
    //    这个错误被 Vue 在组件内部捕获、只在界面上弹红条，**不会**变成 pageerror，
    //    所以第一版端到端脚本（只看 pageerror）还是绿的 —— 是截图里那三条红提示才暴露出来。
    //    现在它挪到 `filters` 声明之后。

    // ── 第 224 批：识别纠错样本的确认/排除 ──────────────────────────────
    const verifyingId = ref(null);

    const verifyLabel = (value) => ({
      pending: t('feedbackAdmin.verifyPending'),
      confirmed: t('feedbackAdmin.verifyConfirmed'),
      rejected: t('feedbackAdmin.verifyRejected'),
    }[value] || t('feedbackAdmin.verifyPending'));

    const verifyTagType = (value) => ({
      pending: 'warning', confirmed: 'success', rejected: 'info',
    }[value] || 'warning');

    /** 单条：确认 / 排除 / 改回待确认 */
    const changeSample = async (item, nextStatus) => {
      verifyingId.value = item.id;
      try {
        const updated = await verifyFeedbackSample(item.id, nextStatus);
        item.verify_status = updated?.verify_status || nextStatus;
        ElMessage.success(nextStatus === 'confirmed'
          ? t('feedbackAdmin.sampleConfirmed')
          : nextStatus === 'rejected'
            ? t('feedbackAdmin.sampleRejected')
            : t('feedbackAdmin.verifyPending'));
        //: 卡片上的状态变了，待确认样本数也要跟着变
        fetchStats();
      } catch (error) {
        ElMessage.error(formatApiError(error, t('feedbackAdmin.sampleFailed')));
      } finally {
        verifyingId.value = null;
      }
    };

    /** 批量：整体不失败，逐条成败由后端返回 */
    const bulkChangeSamples = async (nextStatus) => {
      if (!selectedIds.value.length) return;
      const count = selectedIds.value.length;
      try {
        await ElMessageBox.confirm(
          nextStatus === 'confirmed'
            ? t('feedbackAdmin.bulkConfirmSampleHint', { count })
            : t('feedbackAdmin.bulkRejectSampleHint', { count }),
          nextStatus === 'confirmed'
            ? t('feedbackAdmin.confirmSample')
            : t('feedbackAdmin.rejectSample'),
          {
            type: 'warning',
            confirmButtonText: t('common.confirm'),
            cancelButtonText: t('common.cancel'),
          },
        );
      } catch {
        return;   // 取消
      }
      verifyingId.value = 'bulk';
      try {
        const result = await bulkVerifyFeedbackSamples(selectedIds.value, nextStatus);
        const ok = result?.succeeded ?? 0;
        const failed = result?.failed ?? 0;
        if (failed) {
          ElMessage.warning(`${t('feedbackAdmin.sampleFailed')}：${ok}/${ok + failed}`);
        } else {
          ElMessage.success(nextStatus === 'confirmed'
            ? t('feedbackAdmin.sampleConfirmed')
            : t('feedbackAdmin.sampleRejected'));
        }
        await loadList();
      } catch (error) {
        ElMessage.error(formatApiError(error, t('feedbackAdmin.sampleFailed')));
      } finally {
        verifyingId.value = null;
      }
    };

    // ═══ 第 225 批（P2-8 / P2-9 / P2-10）═════════════════════════════════
    const exporting = ref(false);
    //: 第 451 批：待训练集导出（独立 loading，避免和 CSV 导出互相禁用）
    const exportingTraining = ref(false);

    /** 有没有生效中的筛选 —— 空态要能区分"本来就没数据"和"被筛掉了" */
    /**
     * 关联识别摘要（第 226 批）：`时间 · 结论 · 置信度`
     *
     * 优先用结构化的 `detection_info` 按当前语言拼（英文界面取 `result_en`）；
     * 老数据没有这个字段时回落到后端拼好的 `detection_summary`（中文）。
     */
    const formatDetection = (item) => {
      const info = item?.detection_info;
      if (!info) return item?.detection_summary || '';
      const useEn = String(locale.value || '').toLowerCase().startsWith('en');
      const result = (useEn && info.result_en) ? info.result_en : info.result;
      const when = info.timestamp ? formatTime(info.timestamp) : '';
      const conf = (info.confidence === null || info.confidence === undefined)
        ? '—'
        : `${Math.round(info.confidence * 100)}%`;
      return [when, result, conf].filter(Boolean).join(' · ');
    };

    const hasActiveFilter = computed(() => Boolean(
      filters.value.status || filters.value.category || filters.value.search.trim()
      || filters.value.is_correct || filters.value.verify_status
      || filters.value.date_from || filters.value.date_to
      || ordering.value === 'timestamp',
    ));

    const clearFilters = () => {
      filters.value = {
        status: '', category: '', search: '',
        is_correct: '', verify_status: '', date_from: '', date_to: '',
      };
      dateRange.value = [];
      ordering.value = '-timestamp';
      page.value = 1;
      handleFilter();
    };

    /** 导出 CSV：**导出的是筛出来的那些**，不是全量（后端复用同一套查询） */
    const exportCsv = async () => {
      exporting.value = true;
      try {
        const response = await exportFeedbackCsv(buildFilterParams());
        const blob = new Blob([response.data], { type: 'text/csv;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `feedback-${new Date().toISOString().slice(0, 10).replace(/-/g, '')}.csv`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(url);
        // 第 272 批：把**导出条数**说出来 —— 只下载个文件、不知道导了多少条，
        // 管理员没法判断"筛出来的对不对"（导出的是当前筛选结果，不是全量）。
        ElMessage.success(t('feedbackAdmin.exportedCount', { count: total.value }));
      } catch (error) {
        ElMessage.error(formatApiError(error, t('feedbackAdmin.exportFailed')));
      } finally {
        exporting.value = false;
      }
    };

    /**
     * 导出待训练集（第 451 批）
     *
     * 与 CSV 导出的区别：这个导的是**可训练的样本**（用户纠错 + 管理员确认），
     * 产物是 zip（图片 + manifest），不是当前筛选的列表。所以它**不跟随筛选**，
     * 只按「样本状态」可选 —— 免得管理员以为"导出的是我筛出来的那些"。
     */
    const exportTraining = async () => {
      exportingTraining.value = true;
      try {
        const response = await exportTrainingSet({ verify_status: 'confirmed' });
        const blob = new Blob([response.data], { type: 'application/zip' });
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `training-set-${new Date().toISOString().slice(0, 10).replace(/-/g, '')}.zip`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(url);
        ElMessage.success(t('feedbackAdmin.exportTrainingOk'));
      } catch (error) {
        ElMessage.error(formatApiError(error, t('feedbackAdmin.exportFailed')));
      } finally {
        exportingTraining.value = false;
      }
    };

    /** 常用回复模板（P2-9）：同类问题一天回十遍，不该回回重打 */
    const replyTemplates = computed(() => [
      { key: 'recorded', label: t('feedbackAdmin.tplRecorded') },
      { key: 'willFix', label: t('feedbackAdmin.tplWillFix') },
      { key: 'thanks', label: t('feedbackAdmin.tplThanks') },
    ]);

    const TEMPLATE_TEXT = {
      recorded: 'feedbackAdmin.tplTextRecorded',
      willFix: 'feedbackAdmin.tplTextWillFix',
      thanks: 'feedbackAdmin.tplTextThanks',
    };

    const applyTemplate = (key) => {
      const text = t(TEMPLATE_TEXT[key] || '');
      if (text && text !== TEMPLATE_TEXT[key]) {
        replyForm.value.admin_reply = text;
      }
    };

    const openBulkStatus = () => {
      bulkStatusForm.value = { status: 'processing', admin_reply: '' };
      bulkStatusVisible.value = true;
    };

    /** 把"成功 N 条 / 失败 M 条"说清楚（逐条成败，不能只报总数） */
    const reportBulkResult = (data, okKey, failKey) => {
      if (!data || data.failed === 0) {
        ElMessage.success(t(okKey, { count: data?.succeeded ?? 0 }));
        return;
      }
      ElMessage.warning(t(failKey, { ok: data.succeeded, failed: data.failed }));
    };

    const submitBulkStatus = async () => {
      const form = bulkStatusForm.value;
      if (form.status === 'resolved' && !form.admin_reply.trim()) {
        ElMessage.warning(t('feedbackAdmin.bulkReplyRequired'));
        return;
      }
      bulkStatusSubmitting.value = true;
      try {
        const data = await bulkUpdateFeedbackStatus(
          selectedIds.value, form.status, form.admin_reply.trim(),
        );
        reportBulkResult(data, 'feedbackAdmin.bulkStatusOk', 'feedbackAdmin.bulkStatusPartial');
        bulkStatusVisible.value = false;
        clearSelection();
        await Promise.all([loadList(), fetchStats()]);
      } catch (error) {
        ElMessage.error(formatApiError(error, t('feedbackAdmin.bulkStatusFailed')));
      } finally {
        bulkStatusSubmitting.value = false;
      }
    };

    /** 批量删除反馈；删除会改变统计口径，所以成功后列表与统计页签要一起重取 */
    const bulkRemove = async () => {
      const count = selectedIds.value.length;
      try {
        await ElMessageBox.confirm(
          t('feedbackAdmin.bulkDeleteConfirm', { count, users: selectedUserCount.value }),
          t('feedbackAdmin.bulkDeleteAction'),
          {
            type: 'warning',
            confirmButtonText: t('feedbackAdmin.bulkDeleteAction'),
            cancelButtonText: t('common.cancel'),
          },
        );
      } catch {
        return;   // 用户点了取消
      }
      bulkDeleting.value = true;
      try {
        const data = await bulkDeleteFeedback(selectedIds.value);
        reportBulkResult(data, 'feedbackAdmin.bulkDeleteOk', 'feedbackAdmin.bulkDeletePartial');
        clearSelection();
        await Promise.all([loadList(), fetchStats()]);
      } catch (error) {
        ElMessage.error(formatApiError(error, t('feedbackAdmin.bulkDeleteFailed')));
      } finally {
        bulkDeleting.value = false;
      }
    };

    const filters = ref({
      status: '',
      category: '',
      search: '',
      //: 第 224 批：后端早就支持这三个筛选，前端一直没接
      is_correct: '',
      verify_status: '',
      date_from: '',
      date_to: '',
    });
    //: 第 636 批：反馈排序（`-timestamp` 最新优先 / `timestamp` 最久优先）—— 写进 URL
    const ordering = ref('-timestamp');
    //: 日期区间的 UI 模型 → 拆成 date_from / date_to 两个查询参数。
    //: ⚠️ 必须用 watch 同步：`el-date-picker` 的 daterange 值是个数组，
    //: 直接绑到两个查询参数上做不到；而且 `@change` 只在交互时触发，
    //: 清空、URL 回填这些路径不会走它。
    const dateRange = ref([]);
    watch(dateRange, (range) => {
      filters.value.date_from = Array.isArray(range) && range[0] ? range[0] : '';
      filters.value.date_to = Array.isArray(range) && range[1] ? range[1] : '';
    });

    /** 翻页/换筛选时清空选择：选中的是"上一屏的东西"，留着容易误操作
     *  ⚠️ 必须放在 `filters` 声明**之后**（取值函数会立刻读它，写在前面就是 TDZ 报错） */
    watch([page, pageSize, () => filters.value.status, () => filters.value.category,
      () => filters.value.search], () => { clearSelection(); });

    const replyVisible = ref(false);
    const replying = ref(false);
    const current = ref(null);
    const replyForm = ref({ status: 'processing', admin_reply: '' });

    const categoryTagType = (category) => ({
      suggestion: 'success',
      bug: 'danger',
      recognition: 'warning',
      other: 'info',
    }[category] || 'info');

    const statusTagType = (status) => ({
      pending: 'info',
      processing: 'warning',
      resolved: 'success',
    }[status] || 'info');

    // 后端返回的中文 category_display/status_display 用前端映射覆盖，切换语言时跟着变
    const categoryLabel = (category) => ({
      suggestion: t('feedbackAdmin.catSuggestion'),
      bug: t('feedbackAdmin.catBug'),
      recognition: t('feedbackAdmin.catRecognition'),
      other: t('feedbackAdmin.catOther'),
    }[category] || category);

    const statusLabel = (status) => ({
      pending: t('feedbackAdmin.statusPending'),
      processing: t('feedbackAdmin.statusProcessing'),
      resolved: t('feedbackAdmin.statusResolved'),
    }[status] || status);

    // 状态统计小卡（第 28 批）：各用一次 page_size=1 的请求拿 count
    const stats = ref({ total: 0, pending: 0, processing: 0, resolved: 0, samples_pending: 0 });

    const fetchStats = async () => {
      try {
        //: ⚠️ 第 224 批：改成一个 `stats` 接口，**并且带上当前筛选**。
        //: 原来是 4 个 `page_size=1` 的并发请求，且一个筛选参数都不带 ——
        //: 切了类型/关键字之后数字仍是全量，和下面的列表对不上（最容易被误读）。
        const data = await fetchFeedbackStats(buildFilterParams());
        stats.value = {
          total: data?.total || 0,
          pending: data?.pending || 0,
          processing: data?.processing || 0,
          resolved: data?.resolved || 0,
          samples_pending: data?.samples_pending || 0,
        };
      } catch (error) {
        console.warn('获取反馈统计失败:', error);
      }
    };

    /** 只含筛选条件（不含分页）—— 统计接口与列表共用同一套口径 */
    const buildFilterParams = () => {
      const params = {};
      if (filters.value.status) params.status = filters.value.status;
      if (filters.value.category) params.category = filters.value.category;
      if (filters.value.search.trim()) params.search = filters.value.search.trim();
      if (filters.value.is_correct) params.is_correct = filters.value.is_correct;
      if (filters.value.verify_status) params.verify_status = filters.value.verify_status;
      if (filters.value.date_from) params.date_from = filters.value.date_from;
      if (filters.value.date_to) params.date_to = filters.value.date_to;
      return params;
    };

    const buildParams = () => ({
      page: page.value,
      page_size: pageSize.value,
      //: 默认最新不放进 URL/参数；最久优先传 ordering=timestamp（后端只认这个白名单值）
      ...(ordering.value === 'timestamp' ? { ordering: 'timestamp' } : {}),
      ...buildFilterParams(),
    });

    /**
     * 拉取列表（第 89 批：由"追加"改为**分页替换**）
     *
     * 原来 loadList(reset) 支持 reset=false 做"加载更多"的追加；现在改成真分页，
     * 每次只取当前页并整体替换 —— 第 3 页的内容不会还留在列表里。
     */
    const loadList = async () => {
      loading.value = true;
      try {
        const data = await fetchMyFeedback(buildParams());
        items.value = Array.isArray(data?.results) ? data.results : [];
        total.value = data?.count ?? items.value.length;
        fetchStats();
      } catch (error) {
        console.error('获取反馈列表失败:', error);
        items.value = [];
        total.value = 0;
        ElMessage.error(formatApiError(error, t('feedback.loadFailed')));
      } finally {
        loading.value = false;
      }
    };

    // ========================================================================
    // 第 98 批：筛选与分页写进 URL（与用户管理页同一套 composable）
    // ------------------------------------------------------------------------
    // 处理反馈时经常要"筛出待处理的，逐条看完再回来继续" —— 之前一旦点进某条
    // 或刷新页面，筛选就没了，得重新筛。现在条件在地址栏里，刷新/后退/分享都还在。
    // ========================================================================
    const filterRef = (key) => ({
      get value() { return filters.value[key]; },
      set value(next) { filters.value[key] = next ?? ''; },
    });

    const { isReady: queryReady } = useQueryState({
      fields: {
        page: { ref: page, type: 'int', default: 1 },
        page_size: { ref: pageSize, type: 'int', default: 10 },
        status: { ref: filterRef('status'), type: 'string', default: '' },
        category: { ref: filterRef('category'), type: 'string', default: '' },
        search: { ref: filterRef('search'), type: 'string', default: '' },
        ordering: { ref: ordering, type: 'string', default: '-timestamp' },
      },
      onExternalChange: () => loadList(),
    });

    /**
     * 第 271 批：统计卡点击筛选（再点一次清空）。
     * ⚠️ `filters` 是 `ref`，不是普通对象 —— 上一版写成 `filters.status = status`
     * 等于给 ref 对象加了个没用的属性，筛选没变、URL 也没变（实测表格直接变空）。
     */
    const filterByStatus = (status) => {
      filters.value.status = filters.value.status === status ? '' : status;
      handleFilter();
    };

    const handleFilter = () => {
      page.value = 1;
      loadList();
    };

    /**
     * 改每页条数时回到第 1 页。
     * 否则"在第 5 页把每页条数改成 50"会让 page 越界，后端分页直接 404（页面空白）。
     */
    const handleSizeChange = () => {
      page.value = 1;
      loadList();
    };

    const openReply = (item) => {
      current.value = item;
      replyForm.value = {
        status: item.status || 'processing',
        admin_reply: item.admin_reply || '',
      };
      replyVisible.value = true;
    };

    const submitReply = async () => {
      if (!current.value) return;
      if (replyForm.value.status === 'resolved' && !replyForm.value.admin_reply.trim()) {
        ElMessage.warning(t('feedbackAdmin.replyRequiredForResolved'));
        return;
      }

      replying.value = true;
      try {
        const updated = await replyFeedback(current.value.id, {
          status: replyForm.value.status,
          admin_reply: replyForm.value.admin_reply.trim(),
        });
        // 就地更新，避免整页刷新丢失滚动位置
        const index = items.value.findIndex((row) => row.id === current.value.id);
        if (index !== -1 && updated) items.value[index] = updated;
        ElMessage.success(t('msg.saveOk'));
        replyVisible.value = false;
      } catch (error) {
        console.error('保存回复失败:', error);
        ElMessage.error(formatApiError(error, t('msg.savingFailedRetry')));
      } finally {
        replying.value = false;
      }
    };

    const removeItem = async (item) => {
      try {
        await ElMessageBox.confirm(
          t('feedbackAdmin.deleteConfirm', { user: item.user || t('feedbackAdmin.unknownUser') }),
          t('msg.notice'),
          { confirmButtonText: t('msg.delete'), cancelButtonText: t('msg.cancel'), type: 'warning' },
        );
      } catch {
        return;
      }

      deletingId.value = item.id;
      try {
        await deleteFeedback(item.id);
        ElMessage.success(t('msg.deleteOk'));
        // 第 89 批：原来一句 loadList() 会回到第 1 页，管理员的翻页位置就丢了；
        // 现在留在当前页，只在"删掉的是本页最后一条"时退一页，避免停在空白页。
        if (items.value.length === 1 && page.value > 1) page.value -= 1;
        await loadList();
      } catch (error) {
        console.error('删除反馈失败:', error);
        ElMessage.error(formatApiError(error, t('msg.deleteFailedRetry')));
      } finally {
        deletingId.value = null;
      }
    };

    // 第 98 批：等 URL 参数应用完再加载（避免"带参数打开链接"时先按默认值查一次）
    watch(queryReady, (ready) => {
      if (ready) {
        loadList();
        fetchStats();
      }
    }, { immediate: true });

    return {
      selectedUserCount,

      filterByStatus,
      //: 第 224 批：样本确认/排除 + 日期区间 + 统计联动
      dateRange, verifyingId, verifyLabel, verifyTagType, changeSample, bulkChangeSamples,
      exporting, exportCsv, exportingTraining, exportTraining, hasActiveFilter, clearFilters, replyTemplates, applyTemplate,
      formatDetection,
      t,
      items,
      stats,
      total,
      loading,
      page,          // 第 89 批：分页
      pageSize,      // 第 89 批：分页
      deletingId,
      canDeleteOthers,   // 第 126 批：删除按钮只给全权管理员
      filters,
      ordering,
      replyVisible,
      replying,
      current,
      replyForm,
      categoryTagType,
      statusTagType,
      categoryLabel,
      statusLabel,
      localizedField,
      formatTime,
      loadList,
      handleFilter,
      handleSizeChange,  // 第 89 批：分页
      openReply,
      askAssistant,
      submitReply,
      removeItem,
      // 第 138 批：多选与批量操作
      selectable,
      selectedIds,
      allPageSelected,
      somePageSelected,
      toggleSelect,
      toggleSelectAllPage,
      clearSelection,
      bulkStatusVisible,
      bulkStatusSubmitting,
      bulkStatusForm,
      openBulkStatus,
      submitBulkStatus,
      bulkDeleting,
      bulkRemove,
    };
  },
};
</script>

<style scoped>
/* 第 271 批：可点筛选的统计卡 */
.stat-tile.clickable {
  cursor: pointer;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.stat-tile.clickable:hover {
  border-color: var(--brand-400, #7cc29a);
}

.stat-tile.active {
  border-color: var(--brand-500, #3d9a68);
  box-shadow: 0 0 0 2px rgba(61, 154, 104, 0.15);
}

.admin-feedback {
  max-width: 1040px;
  margin: 0 auto;
  /* 第 29 批：整页套 .tinted-page（浅绿工作区底），这里保留工作区内边距 */
  padding: 22px 22px 34px;
}

/* 说明（第 29 批）：页头 / 头条 / 统计卡都改用主题里的公用块，
   原来这里是一段近白的 .page-header，整页观感"太白"。 */

/* 第 117 批：删掉了 `.admin-feedback > .back-button` 的间距规则（返回按钮已随管理后台外壳一起移除） */

/* 列表头条与下方卡片之间留一点间距 */
.list-panel-head {
  margin-bottom: 14px;
  border: 1px solid var(--brand-200, #bfe3cd);
  border-radius: var(--radius, 14px);
  box-shadow: var(--shadow-xs, 0 1px 2px rgba(19, 58, 41, 0.05));
}

/* 状态图例：让"左侧色条"的含义一眼可读 */
.legend {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--ink-600, #566b60);
}

.legend-dot {
  width: 9px;
  height: 9px;
  border-radius: 3px;
  display: inline-block;
}

.legend-dot.is-pending {
  background: var(--warning, #d9922f);
}

.legend-dot.is-processing {
  background: var(--info, #3d7ea6);
}

.legend-dot.is-resolved {
  background: var(--brand-500, #3d9a68);
}

.filter-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 12px 14px;
  margin-bottom: 16px;
  /* 第 28 批：纯白改成极浅绿底，和统计卡/列表形成层次 */
  background: linear-gradient(180deg, #ffffff, #eef8f2);
  border: 1px solid var(--brand-200, #bfe3cd);
  border-radius: 12px;
  box-shadow: 0 1px 2px rgba(19, 58, 41, 0.05);
}

.total-hint {
  margin-left: auto;
  font-size: 13px;
  color: var(--ink-500, #7a8699);
}

.feedback-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.feedback-item {
  padding: 14px 16px 14px 18px;
  /* 第 29 批：纯白改成极浅绿渐变（首尾都带色，卡片不再是"白纸"） */
  background: linear-gradient(180deg, #e8f6ee, #fbfefc);
  border: 1px solid var(--brand-200, #bfe3cd);
  border-radius: 12px;
  box-shadow: 0 1px 2px rgba(19, 58, 41, 0.04);
  transition: box-shadow 0.2s ease, transform 0.2s ease;
}

.feedback-item:hover {
  box-shadow: 0 8px 20px rgba(19, 58, 41, 0.08);
  transform: translateY(-1px);
}

/* 按处理状态给左侧色条 + 轻微底色，一眼区分"待处理/处理中/已处理" */
.feedback-item.is-pending {
  border-left: 4px solid var(--warning, #d9922f);
  background: linear-gradient(180deg, #fdf3e2, #fffcf6);
}

.feedback-item.is-processing {
  border-left: 4px solid var(--info, #3d7ea6);
  background: linear-gradient(180deg, #e9f2fc, #f9fcff);
}

.feedback-item.is-resolved {
  border-left: 4px solid var(--brand-500, #3d9a68);
  background: linear-gradient(180deg, #ddf3e7, #f8fdfa);
}

.item-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.submitter {
  font-size: 14px;
  font-weight: 700;
  color: var(--brand-800, #245c3d);
}

.item-time {
  font-size: 12px;
  color: var(--ink-400, #9aa4b2);
}

.item-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 6px;
}

.item-content {
  margin: 10px 0 0;
  font-size: 14px;
  line-height: 1.75;
  color: var(--ink-700, #374151);
  white-space: pre-wrap;
}

.item-image {
  margin-top: 10px;
}

.item-image :deep(.el-image) {
  width: 120px;
  height: 90px;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid #eef0f3;
}

.item-context {
  margin-top: 8px;
  font-size: 12px;
  color: var(--ink-500, #7a8699);
}

.item-reply {
  margin-top: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--brand-50, #eef7f1);
  border: 1px solid var(--brand-100, #d8ecdf);
}

.item-reply strong {
  display: block;
  margin-bottom: 4px;
  font-size: 13px;
  color: var(--brand-800, #245c3d);
}

.item-reply p {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--ink-700, #374151);
  white-space: pre-wrap;
}

.reply-time {
  display: block;
  margin-top: 6px;
  font-size: 12px;
  color: var(--ink-400, #9aa4b2);
}

/* 第 138 批：批量操作工具条与卡片多选框 */
.bulk-bar {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  margin: 0 0 12px;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--ink-50);
}

.bulk-count {
  font-size: 13px;
  font-weight: 600;
  color: var(--brand-700, #1c6b4b);
}

.bulk-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
}

.item-check {
  margin-right: 4px;
}

/* 第 89 批：原来的"加载更多"按钮已换成真分页（见模板里的 el-pagination） */
.pagination-wrap {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}
/* 第 448 批：空态里的"待处理共 N 条"提示 */
.empty-pending-hint {
  margin: 0 0 10px;
  font-size: 12.5px;
  color: var(--ink-400, #8a8f98);
}

</style>
