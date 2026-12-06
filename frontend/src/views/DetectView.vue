<template>
  <div class="detect-page">

    <!-- 第 439 批：游客试用条（登录用户不显示） -->
    <GuestTrialBar kind="detect" />

    <!-- 1. 初始上传界面 -->
    <div v-if="!isDetecting && !detectionResult">
      <div class="upload-card" :class="{ 'is-shaking': shaking }">
        <header class="upload-head">
          <h2>{{ t('detect.uploadTitle') }}</h2>
          <p>{{ t('detect.uploadHint') }}</p>
        </header>

        <!-- 第 513 批：把"仅供参考"提到**上传前** —— 原来只有出结果后的一行提示，
             用户在上传时并不知道这是 AI 推断而非正式诊断。 -->
        <ReferenceNote text-key="disclaimer.detect" tone="warn" />

        <div
          class="drop-zone"
          :class="{ 'is-dragging': isDragging, 'has-preview': !!previewUrl }"
          @click="triggerFileInput"
          @dragover.prevent="onDragOver"
          @dragleave.prevent="onDragLeave"
          @drop.prevent="onDrop"
        >
          <template v-if="!previewUrl">
            <span class="drop-icon"><i class="bi bi-cloud-arrow-up-fill"></i></span>
            <p class="drop-title">{{ t('detect.dropTitle') }}</p>
            <p class="drop-hint">{{ t('detect.dropHint') }}</p>
          </template>
          <img v-else :src="previewUrl" class="drop-preview" :alt="t('detect.previewAlt')" />
        </div>

        <input
          type="file"
          ref="fileInput"
          @change="onFileSelected"
          class="d-none"
          accept="image/*"
        >
        <!-- 第 74 批：手机端"直接拍照"入口。
             capture="environment" 让手机浏览器直接调用后置摄像头，
             而不是先弹"文件浏览 → 再去相册找刚才拍的照片"。 -->
        <input
          type="file"
          ref="cameraInput"
          @change="onFileSelected"
          class="d-none"
          accept="image/*"
          capture="environment"
        >

        <!-- 拍摄 / 相册 双入口：保留原有拖拽框与按钮，只在其上方增加两个大按钮 -->
        <div class="upload-entries">
          <button type="button" class="entry-btn is-primary" @click="openCamera">
            <i class="bi bi-camera-fill"></i>
            <span>{{ t('detect.takePhoto') }}</span>
          </button>
          <button type="button" class="entry-btn" @click="openGallery">
            <i class="bi bi-images"></i>
            <span>{{ t('detect.fromGallery') }}</span>
          </button>
        </div>

        <!-- 第 75 批：页面内取景拍照（拍完直接进下面的预览与识别流程） -->
        <CameraCapture
          v-model:visible="cameraVisible"
          @captured="onCameraCaptured"
          @fallback="onCameraFallback"
        />

        <!-- ⚠️ 第 214 批：**识别前先选作物**（可选，默认"自动判断"）。
             实测 380 张真实图片有 2.5% 把作物认错（同科混淆，如马铃薯晚疫病→番茄晚疫病），
             选一下就能把匹配限定在该作物的词条内。
             ⚠️ 默认**空**而不是强制选：强制会挡住"我不知道这是什么作物"的用户 ——
             而那批人恰恰最需要识别。这是帮忙，不是门槛。 -->
        <div v-if="cropOptions.length" class="crop-picker">
          <label class="crop-picker-label" for="detect-crop">
            <i class="bi bi-flower1"></i> {{ t('detect.cropLabel') }}
          </label>
          <select id="detect-crop" v-model="cropType" class="crop-picker-select">
            <option value="">{{ t('detect.cropAuto') }}</option>
            <option v-for="crop in cropOptions" :key="crop" :value="crop">{{ crop }}</option>
          </select>
          <span class="crop-picker-hint">{{ t('detect.cropHint') }}</span>
        </div>

        <div class="upload-actions">
          <button
            class="btn btn-primary btn-lg"
            @click="detectDisease"
            :disabled="!selectedFile"
          >
            <i class="bi bi-search me-2"></i>{{ t('detect.start') }}
          </button>
          <button
            class="btn btn-outline-secondary btn-lg"
            @click="resetPreview"
            v-if="selectedFile"
          >
            <i class="bi bi-x-lg me-1"></i>{{ t('detect.clear') }}
          </button>
        </div>
      </div>

      <!-- 第 31 批：上传区下面是整屏空白，这里补一块真正有用的信息 -->
      <!-- 第 58 批：卡片内容改成脚本里的 computed（用 t() 生成），随语言切换 -->
      <PageExtras
        icon="fas fa-camera-retro"
        :title="t('detect.guideTitle')"
        :subtitle="t('detect.guideSubtitle')"
        :items="guideItems"
      />
    </div>

    <!-- 2. 正在识别 -->
    <div v-else-if="isDetecting" class="detecting">
      <!-- 第 240 批：扫描线 + 遮罩（纯 CSS，只在 detecting 渲染；不改变识别逻辑） -->
      <div v-if="previewUrl" class="scan-wrap">
      <div class="scan-stage">
        <img :src="previewUrl" class="scan-photo" :alt="t('detect.previewAlt')" />
        <div class="scan-tint" aria-hidden="true"></div>
        <div class="scan-line" aria-hidden="true"></div>
        <div class="scan-caption">
          <span class="scan-dot" aria-hidden="true"></span>
          {{ statusMessage || t('detect.analyzing') }}
        </div>
      </div>
      </div>

      <div class="detect-progress">
        <div
          class="detect-progress-bar"
          role="progressbar"
          :style="{ width: progress + '%' }"
          :aria-valuenow="progress"
          aria-valuemin="0"
          aria-valuemax="100"
        >
          <span>{{ Math.floor(Math.min(progress, 99)) }}%</span>
        </div>
      </div>

      <div class="detecting-status">
        <span class="detecting-spinner" role="status" aria-hidden="true"></span>
        <h4>{{ statusMessage }}</h4>
      </div>
      <p class="detecting-detail">{{ statusDetail }}</p>
    </div>

    <!-- 3. 结果展示 -->
    <div v-else-if="detectionResult && detectionResult.diseases" class="results-container">
      <div class="results-header">
        <h3>{{ t('detect.resultBadge') }}</h3>
        <div class="results-actions">
          <!--
            第 167 批：一键发帖求助。
            这是这个论坛最该被用起来的场景：农户识别出「苹果黑星病」，想问问大家怎么治 ——
            在此之前他得**记住病名 → 切到发帖页 → 手打一遍**，还要自己把照片传上去。
            现在点一下就把病名、识别图片、症状带进发帖页，他补两句就能发。
          -->
          <!-- 第 330 批：窄屏下把"发帖求助 / 下载报告"收进「…」，
               主操作只留「重新识别」—— 实测 375px 时这三个按钮各占一行。 -->
          <button
            v-if="filteredDiseases.length && !detectionResult.healthy"
            @click="askInForum(filteredDiseases[0])"
            class="btn btn-outline-success action-secondary"
            :title="t('detect.askForumHint')"
          >
            <i class="bi bi-people me-1"></i>{{ t('detect.askForum') }}
          </button>
          <button @click="downloadReport" class="btn btn-success action-secondary">
            <i class="bi bi-download me-1"></i>{{ t('detect.downloadReport') }}
          </button>
          <button @click="resetDetection" class="btn btn-primary">
            <i class="bi bi-arrow-repeat me-1"></i>{{ t('detect.retry') }}
          </button>

          <!-- 窄屏下替代上面两个次要按钮 -->
          <el-dropdown class="action-more" trigger="click" @command="onMoreAction">
            <button class="btn btn-outline-secondary" type="button">
              <i class="bi bi-three-dots"></i>
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item
                  v-if="filteredDiseases.length && !detectionResult.healthy"
                  command="ask"
                >
                  <i class="bi bi-people me-2"></i>{{ t('detect.askForum') }}
                </el-dropdown-item>
                <el-dropdown-item command="report">
                  <i class="bi bi-download me-2"></i>{{ t('detect.downloadReport') }}
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </div>

      <!-- #7 健康叶片：绿色提示条（此前会显示英文 "Healthy Plant"） -->
      <div v-if="detectionResult.healthy" class="healthy-banner">
        <span class="healthy-icon"><i class="bi bi-check-circle-fill"></i></span>
        <div>
          <strong>{{ t('detect.healthyTitle') }}</strong>
          <p>{{ t('detect.healthyDesc') }}</p>
        </div>
      </div>

      <!-- ⚠️ 第 214 批：**作物选错了**。
           比"答案是另一种作物的病"更早、更明确地告诉用户问题出在哪 ——
           否则用户看到的只是一串英文类名，完全无从判断是自己选错了。
           这里**不隐藏识别结果**：模型对病害的判断仍然展示，只是加一条纠正提示。 -->
      <div v-if="cropMismatch" class="crop-mismatch-banner">
        <span class="crop-mismatch-icon"><i class="bi bi-exclamation-triangle-fill"></i></span>
        <div>
          <strong>{{ t('detect.cropMismatchTitle', { selected: cropMismatch.selected }) }}</strong>
          <p v-if="cropMismatch.detected_crop">
            {{ t('detect.cropMismatchHint', {
              detected: cropMismatch.detected_crop,
              selected: cropMismatch.selected,
            }) }}
          </p>
          <p v-else>{{ t('detect.cropMismatchNoCrop') }}</p>
        </div>
      </div>

      <!-- 上部分：图片对比 -->
      <div class="row g-4 mb-4">
        <!-- 左栏：原始图片 -->
        <div class="col-md-6">
          <div class="card h-100 result-media-card">
            <div class="card-header">
              <h5 class="mb-0"><i class="bi bi-image me-2"></i>{{ t('detect.originalImage') }}</h5>
            </div>
            <div class="card-body d-flex flex-column">
              <div v-if="!detectionResult.originalImage" class="alert alert-warning mb-0">
                {{ t('detect.imageLoading') }}
              </div>
              <div v-else class="text-center flex-grow-1 d-flex flex-column">
                <img
                  :src="detectionResult.originalImage"
                  class="img-fluid rounded mb-3 mx-auto"
                  style="max-height: 350px; width: 100%; object-fit: contain;"
                  :alt="t('detect.originalImage')"
                  @error="handleImageError"
                  @load="handleImageLoad"
                >
              </div>
            </div>
          </div>
        </div>

        <!-- 右栏：标注图片 -->
        <div class="col-md-6">
          <div class="card h-100 result-media-card">
            <div class="card-header">
              <h5 class="mb-0"><i class="bi bi-bounding-box me-2"></i>{{ t('detect.detectionResult') }}</h5>
            </div>
            <div class="card-body d-flex flex-column">
              <div v-if="!detectionResult.annotatedImage" class="alert alert-info mb-0">
                {{ t('common.generating', { target: t('detect.detectionResult') }) }}
              </div>
              <div v-else class="text-center flex-grow-1 d-flex flex-column">
                <img
                  :src="detectionResult.annotatedImage || detectionResult.originalImage"
                  class="img-fluid rounded mb-3 mx-auto"
                  style="max-height: 350px; width: 100%; object-fit: contain;"
                  :alt="t('detect.detectionResult')"
                  @error="handleImageError"
                >
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 539 批：逐叶结果（两段式）。主标签用检测器判定 —— 它在同分布样本上训练；
           分类器判定降为参考，并注明两者不一致时的取舍理由。 -->
      <!-- 第 587 批：逐叶与整图结论不一致时**明说**，而不是让两个相反结论并排挂着 -->
      <el-alert
        v-if="consistencyConflict"
        type="warning"
        show-icon
        :closable="false"
        class="consistency-alert"
      >
        <template #title>{{ t('detect.consistencyTitle') }}</template>
        <span class="consistency-desc">
          {{
            t('detect.consistencyDesc', {
              leaf: consistencyConflict.leaf_disease || consistencyConflict.leaf_identifier,
              leafConf: Math.round((consistencyConflict.leaf_confidence || 0) * 100),
              image: consistencyConflict.image_disease || consistencyConflict.image_identifier,
              imageConf: Math.round((consistencyConflict.image_confidence || 0) * 100),
            })
          }}
        </span>
      </el-alert>

      <div v-if="detectionResult.leaves && detectionResult.leaves.length" class="card mb-4 leaves-card">
        <div class="card-header">
          <h5 class="mb-0">
            <i class="bi bi-grid-3x3-gap me-2"></i>
            {{ t('detect.leavesTitle', { count: detectionResult.leaves.length }) }}
          </h5>
        </div>
        <div class="card-body">
          <!-- 第 577 批：图片质量提示（只建议重拍，不阻止识别、也不改结论） -->
        <el-alert
          v-if="qualityHint"
          type="warning"
          :closable="false"
          show-icon
          class="quality-alert"
          :title="t('detect.qualityTitle')"
          :description="qualityHint"
        />

        <p v-if="detectionResult.leavesSummary && detectionResult.leavesSummary.top" class="leaves-conclusion">
            <i class="bi bi-check2-circle"></i>
            {{ t('detect.leavesConclusion', {
              disease: detectionResult.leavesSummary.top.disease || detectionResult.leavesSummary.top.identifier,
              count: detectionResult.leavesSummary.top.count,
              conf: Math.round((detectionResult.leavesSummary.top.avg_confidence || 0) * 100),
            }) }}
          </p>
          <p class="leaves-hint">
            <i class="bi bi-info-circle"></i> {{ t('detect.leavesHint') }}
          </p>
          <ul class="leaves-list">
            <li v-for="(leaf, index) in detectionResult.leaves" :key="index" class="leaf-row">
              <span class="leaf-index">#{{ index + 1 }}</span>
              <span class="leaf-main">
                {{ leaf.detector_disease || leaf.detector_identifier || t('detect.leafUnknown') }}
                <em>({{ Math.round((leaf.detector_confidence || 0) * 100) }}%)</em>
              </span>
              <!-- 分类器默认关闭（裁图上 top-3 命中 0/8）；为空时整行不显示 -->
              <span v-if="leaf.identifier || leaf.disease" class="leaf-sub">
                {{ t('detect.leafClassifierSays') }}
                <strong>{{ leaf.disease || leaf.identifier }}</strong>
                <em>({{ Math.round((leaf.confidence || 0) * 100) }}%)</em>
              </span>
            </li>
          </ul>
        </div>
      </div>

      <!-- 下部分：病害信息 -->
      <div class="card mb-4 result-detail-card">
        <div class="card-header">
          <h5 class="mb-0">
            <i class="bi bi-info-circle me-2"></i>{{ t('detect.diseaseDetail') }}
            <span v-if="detectionResult.leaves && detectionResult.leaves.length" class="whole-image-ref">
              {{ t('detect.wholeImageRef') }}
            </span>
          </h5>
        </div>
        <div class="card-body">
          <div
            v-for="(disease, index) in filteredDiseases"
            :key="disease.id"
            class="result-enter"
            :style="{ animationDelay: Math.min(index, 6) * 70 + 'ms' }"
          >
            <div class="row">
              <div class="col-md-12">
                <!-- 第 586 批：结论区做成一个"结果头"——
                     病名最大、置信度靠右、下面一句话说清"该怎么办"，
                     原来三者混在普通文本流里，眼睛没有落点 -->
                <div class="result-head">
                  <div class="result-head-main">
                    <span class="result-head-label">{{ t('detect.resultLabel') }}</span>
                    <h4 class="detect-disease-name">{{ localizedField(disease, 'name') }}</h4>
                  </div>
                  <!-- #8 置信度说人话：数字徽章之外给出可读判断，并说明仅供参考 -->
                  <span class="confidence-chip" :class="`is-${confidenceLevel(disease.confidence)}`">
                    <i class="bi" :class="confidenceIcon(disease.confidence)"></i>
                    {{ confidenceText(disease.confidence) }}
                    <em>{{ (disease.confidence * 100).toFixed(0) }}%</em>
                  </span>
                </div>

                <p class="confidence-note">
                  <i class="bi bi-info-circle"></i> {{ t('detect.confidenceHint') }}
                </p>

                <!-- 第 450 批：该病害配置了复核阈值且本次低于它 —— 结果照常给出，
                     但明确提示"先人工核对再决定用药"（农业场景答错药是事故）。 -->
                <p v-if="disease.low_confidence" class="low-confidence-note">
                  <i class="bi bi-exclamation-triangle-fill"></i>
                  {{ t('detect.lowConfidenceNote', {
                    threshold: Math.round((disease.threshold || 0) * 100),
                  }) }}
                </p>

                <!-- 第 194 批：追问入口。
                     放在"置信度说明"之后、"症状"之前 —— 这是用户看完识别结论、
                     自然产生"那怎么办"的位置；再往下放就会被长正文淹没。
                     未登录时不显示：助手接口需要登录（会话与限流都挂在用户上）。 -->
                <div v-if="isLoggedIn" class="ask-assistant-entry">
                  <div class="ask-assistant-text">
                    <strong>{{ t('assistant.emptyTitle') }}</strong>
                    <span>{{ t('assistant.emptyDesc') }}</span>
                  </div>
          <!-- 第 242 批：你可能还想问（带上病害名，点一下直接去助手提问） -->
          <div class="ask-suggestions">
            <span class="ask-suggestions-title">{{ t('assistant.suggestTitle') }}</span>
            <button
              v-for="item in assistantSuggestions"
              :key="item.key"
              type="button"
              class="ask-suggestion-chip"
              @click="askAssistantQuestion(item.text)"
            >{{ item.label }}</button>
          </div>
                  <el-button type="primary" plain @click="openAssistant(disease)">
                    <i class="bi bi-chat-dots me-1"></i>{{ t('assistant.open') }}
                  </el-button>
                </div>

                <!-- 第 586 批：症状与防治并排（≥992px），手机上仍上下堆叠。
                     原来两段长文纵向排，一屏只能看到"症状"，防治要滚很远。 -->
                <div class="result-sections">
                  <section class="result-section">
                    <h5 class="result-section-title">
                      <i class="bi bi-exclamation-triangle"></i> {{ t('detect.symptoms') }}
                    </h5>
                    <p>{{ localizedField(disease, 'symptoms') || t('detect.noSymptoms') }}</p>
                  </section>

                  <section class="result-section">
                    <h5 class="result-section-title">
                      <i class="bi bi-shield-check"></i> {{ t('detect.prevention') }}
                    </h5>
                    <div v-html="formatPreventionText(localizedField(disease, 'prevention') || t('detect.noPrevention'))"></div>
                  </section>
                </div>

                <div class="mt-4 pt-3 border-top">
                  <h6 class="text-muted mb-3">{{ t('detect.feedbackAsk') }}</h6>
                  <div class="d-flex flex-column gap-2">
                    <div class="btn-group" role="group">
                      <button
                        @click="handleFeedback(disease, true)"
                        class="btn btn-outline-success"
                        :class="{ 
                          'active': disease.user_feedback === true,
                          'btn-success text-white': disease.user_feedback === true
                        }"
                        :disabled="disease.feedbackLoading"
                      >
                        <span v-if="disease.feedbackLoading && disease.user_feedback === true" class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>
                        <i v-else class="bi bi-check-lg me-1"></i>
                        <span>{{ t('detect.feedbackAccurate') }}</span>
                        <span v-if="disease.feedbackSent && disease.user_feedback === true" class="ms-2">
                          <i class="bi bi-check-circle"></i>
                        </span>
                      </button>
                      <button
                        @click="handleFeedback(disease, false)"
                        class="btn btn-outline-danger"
                        :class="{ 
                          'active': disease.user_feedback === false,
                          'btn-danger text-white': disease.user_feedback === false
                        }"
                        :disabled="disease.feedbackLoading"
                      >
                        <span v-if="disease.feedbackLoading && disease.user_feedback === false" class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>
                        <i v-else class="bi bi-x-lg me-1"></i>
                        <span>{{ t('detect.feedbackInaccurate') }}</span>
                        <span v-if="disease.feedbackSent && disease.user_feedback === false" class="ms-2">
                          <i class="bi bi-check-circle"></i>
                        </span>
                      </button>
                    </div>

                    <!-- 不{{ t('detect.feedbackAccurate') }}时的建议输入框 -->
                    <div v-if="disease.showSuggestionInput" class="mt-2 animate__animated animate__fadeIn">
                      <!-- 第 91 批：先问"正确的病害是哪一种"。
                           这是把纠错变成训练样本的关键一步 —— 只说"错了"而不说"对的是什么"，
                           对模型没有增量信息。可选（不选也能提交），但选了就进样本池。 -->
                      <div class="mb-2">
                        <label class="form-label small text-muted mb-1" :for="`correct-pest-${disease.id ?? ''}`">
                          {{ t('detect.feedbackCorrectLabel') }}
                        </label>
                        <select
                          :id="`correct-pest-${disease.id ?? ''}`"
                          v-model="disease.correctedPestId"
                          class="form-select form-select-sm"
                          :disabled="disease.feedbackLoading || pestOptionsLoading"
                        >
                          <option :value="null">{{ t('detect.feedbackCorrectUnknown') }}</option>
                          <option v-for="pest in pestOptions" :key="pest.id" :value="pest.id">
                            {{ pest.name }}
                          </option>
                        </select>
                        <div class="form-text">{{ t('detect.feedbackCorrectHint') }}</div>
                      </div>
                      <div class="form-floating">
                        <textarea
                          v-model="disease.suggestionText"
                          class="form-control"
                          :placeholder="t('detect.feedbackPlaceholder')"
                          style="height: 100px"
                          :disabled="disease.feedbackLoading"
                        ></textarea>
                        <label>{{ t('detect.feedbackPlaceholder') }}</label>
                      </div>
                      <div class="d-flex justify-content-end gap-2 mt-2">
                        <button
                          @click="disease.showSuggestionInput = false"
                          class="btn btn-sm btn-outline-secondary"
                          :disabled="disease.feedbackLoading"
                        >
                          {{ t('common.cancel') }}
                        </button>
                        <button
                          @click="submitFeedback(disease, false)"
                          class="btn btn-sm btn-primary"
                          :disabled="disease.feedbackLoading"
                        >
                          <span v-if="disease.feedbackLoading" class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>
                          <span>{{ t('detect.submitFeedback') }}</span>
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 第 194 批：追问抽屉。用 v-model:visible 显式控制，
         不让它跟着别的状态意外弹出；pest_identifier 让后端把该病害直接置顶。 -->
    <AskAssistantDrawer
      v-model:visible="assistantVisible"
      :disease-name="assistantDiseaseName"
      :pest-identifier="assistantPestIdentifier"
    />

  </div>
</template>

<script setup>
import ReferenceNote from '@/components/ReferenceNote.vue'
import { ref, computed, onMounted, watch } from 'vue';
import { useToast } from 'vue-toast-notification';
import axios from 'axios';
import api from '@/utils/axios';  // 使用自定义的 axios 实例
import 'vue-toast-notification/dist/theme-sugar.css';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/stores/auth';
// 第 31 批：页面底部"识别流程与拍摄建议"补充信息区
import PageExtras from '@/components/PageExtras.vue';
// 第 439 批：游客试用条（免登录剩余次数）
import GuestTrialBar from '@/components/GuestTrialBar.vue';
// 第 50 批：离线识别（断网时图片入本地队列，联网后自动补传）
import { compressImage } from '@/utils/imageCompress';  // 第 165 批：与论坛/新闻共用同一份压缩
import { mediaOrigin } from '@/utils/mediaUrl';        // 第 432 批：图片只拼媒体 origin（不吃 /api）
import { enqueueOfflineImage, isBrowserOnline } from '@/utils/offlineSync';
import { getOfflineQueue } from '@/utils/offlineStorage';
import { locale, useI18n } from '@/i18n';  // 第 58 批：多语言
import { useLocalized } from '@/utils/localized';  // 第 72 批：内容数据多语言（病害名/症状/防治）
import { downloadDetectionReportPdf } from '@/utils/pdfReport';  // 第 73 批：#13 报告统一为 PDF
// 第 75 批：应用内拍照（实时取景 + 快门 + 前后摄像头切换）
import CameraCapture from '@/components/CameraCapture.vue';
import { hasInAppCamera } from '@/utils/camera';
// 第 194 批：智能回答助手的追问抽屉（识别结果页入口）
import AskAssistantDrawer from '@/components/AskAssistantDrawer.vue';
// 第 91 批：识别纠错要选"正确是哪一种"，否则反馈成不了训练样本
import { fetchPestOptions } from '@/api/content';
// 第 214 批：识别前选作物 —— 复用日历的作物接口（与百科同源，不会"下拉有、库里没有"）
import { fetchCalendarCrops } from '@/api/calendar';

const { t } = useI18n();
const { localizedField } = useLocalized();

// 第 58 批：底部"识别流程与拍摄建议"卡片（原来写死在模板的内联数组里，无法随语言切换）
const guideItems = computed(() => [
  { icon: 'fas fa-camera', title: t('detect.guideStep1'), text: t('detect.guideStep1Desc') },
  { icon: 'fas fa-magnifying-glass-chart', title: t('detect.guideStep2'), text: t('detect.guideStep2Desc') },
  {
    icon: 'fas fa-shield-halved',
    title: t('detect.guideStep3'),
    text: t('detect.guideStep3Desc'),
    more: t('detect.guideStep3Link'),
    to: '/pests',
  },
  {
    icon: 'fas fa-clock-rotate-left',
    title: t('detect.guideStep4'),
    text: t('detect.guideStep4Desc'),
    more: t('detect.guideStep4Link'),
    to: '/history',
  },
]);

const $toast = useToast();
const router = useRouter();
const authStore = useAuthStore();
const fileInput = ref(null);
const cameraInput = ref(null);
const previewUrl = ref('');
const isDragging = ref(false);
const isDetecting = ref(false);
// 第 240 批：动效至少可见一次的计时（见 finally 里的说明）
let detectStartedAt = 0;
const MIN_SCAN_VISIBLE_MS = 1100;
const detectionResult = ref(null);

/**
 * 质量提示文案（577 批）。
 *
 * verdict 为 ok、或后端关掉（enabled=false）时返回空串 → 不渲染提示条。
 * 提示**不影响识别结论**，只说明这张图可能拍得不好、建议重拍。
 */
const qualityHint = computed(() => {
  const quality = detectionResult.value?.quality;
  if (!quality || quality.enabled === false) return '';
  const hints = Array.isArray(quality.hints) ? quality.hints : [];
  if (!hints.length || quality.verdict === 'ok') return '';
  return hints.map((code) => t(`detect.quality.${code}`)).join('；');
});

// 第 194 批：追问抽屉的状态。三样都跟着"当前这条识别结果"走 ——
// 换一张图重新识别后，抽屉里问的必须是新病害，不能把上一个病害的标识带过去。
const assistantVisible = ref(false);
const assistantDisease = ref(null);

/** 登录状态决定追问入口是否显示（助手接口需要登录：会话与限流挂在用户上） */
const isLoggedIn = computed(() => !!authStore.isAuthenticated);

const assistantDiseaseName = computed(() => {
  const disease = assistantDisease.value;
  return disease ? localizedField(disease, 'name') : '';
});

/** 识别结果直连的标识：后端据此把该病害直接置顶（见 assistant/retriever.py） */
const assistantPestIdentifier = computed(() => {
  const disease = assistantDisease.value;
  if (!disease) return '';
  return disease.english_identifier || disease.identifier || '';
});

/** 打开追问抽屉。`disease` 就是结果卡片里那一条。 */
/** 第 242 批：基于当前病害名生成三个"你可能还想问"，点了直接去问答页提问 */
const assistantSuggestions = computed(() => {
  // ⚠️ 不能用 `assistantDiseaseName`：它只有在**打开助手抽屉后**才有值（由 openAssistant 设置），
  // 而推荐问题要在结果页刚渲染时就出现 —— 所以直接取当前结果的第一条病害。
  const primary = filteredDiseases.value[0] || {};
  const name = (locale.value === 'en' ? primary.name_en || primary.name : primary.name) || '';
  if (!name) return [];
  return [
    { key: 'symptoms', label: t('assistant.askSymptoms', { name }), text: t('assistant.askSymptoms', { name }) },
    { key: 'prevent', label: t('assistant.askPrevent', { name }), text: t('assistant.askPrevent', { name }) },
    { key: 'chemical', label: t('assistant.askChemical', { name }), text: t('assistant.askChemical', { name }) },
  ];
});

const askAssistantQuestion = (question) => {
  if (!question) return;
  router.push({ path: '/assistant', query: { q: question } });
};

const openAssistant = (disease) => {
  assistantDisease.value = disease || null;
  assistantVisible.value = true;
};

// 重新识别后关掉抽屉并清掉旧病害：否则抽屉里会继续问上一张图的结果
watch(detectionResult, (value) => {
  if (!value) {
    assistantVisible.value = false;
    assistantDisease.value = null;
  }
});

const selectedFile = ref(null);
const progress = ref(0);
const statusMessage = ref('');
// 第 240 批：失败抖动（纯视觉，520ms 自动复位；不改错误处理）
const shaking = ref(false);
let shakeTimer = null;
function pulseShake() {
  shaking.value = true;
  clearTimeout(shakeTimer);
  shakeTimer = setTimeout(() => { shaking.value = false; }, 520);
}
const statusDetail = ref('');

/* ----------------------------------------------------------------------------
 * 第 214 批：**识别前先选作物**（可选，默认"不确定/自动判断"）
 * ----------------------------------------------------------------------------
 * 为什么加：系统此前完全靠类名自己推断作物，而实测 380 张真实图片有
 * **2.5% 把作物认错**（`Potato___Late_blight` → `Tomato___Late_blight` conf=0.998，
 * 同科作物混淆）。用户先选作物，等于把这条信息从"猜"变成"已知"，
 * 后端据此把匹配**限定在该作物的词条里**（`pest_lookup.find_pest_info(crop_hint=…)`）。
 *
 * ⚠️ 默认是**空**（自动判断），不是某个作物：
 * 强制选择会把"我不知道这是什么作物"的用户挡在门外 —— 那些人多半是最需要识别的。
 * 这个下拉是**帮忙**，不是门槛。
 * -------------------------------------------------------------------------- */
const cropType = ref('');
const cropOptions = ref([]);
const cropMismatch = ref(null);

const loadCropOptions = async () => {
  try {
    //: 复用日历的作物接口（`/api/calendar/crops/`）—— 它本来就是"病害百科里真实存在的作物"，
    //: 与识别要匹配的作物集合**同源**，不会出现"下拉里有、库里没有"的错位。
    const data = await fetchCalendarCrops();
    const list = Array.isArray(data) ? data : (data?.crops || []);
    cropOptions.value = list.filter(Boolean);
  } catch {
    //: 拿不到列表就不显示下拉 —— 宁可没有这个便利，也不要给一个空/错的下拉
    cropOptions.value = [];
  }
};

/* ----------------------------------------------------------------------------
 * 第 74 批：识别结果跨刷新保留
 * ----------------------------------------------------------------------------
 * 原实现把结果只放在内存 ref 里。农户的典型动作是：识别完 → 切到相册/微信
 * 对照 → 再切回来。手机浏览器在后台常会回收标签页，回来时页面重新加载、
 * 结果就没了，得重新拍一次。而重新拍的条件（光线、病叶）往往已经变了。
 *
 * 这里把结果存进 sessionStorage（关掉标签页即失效，不会长期占用空间），
 * 页面加载时恢复。图片用服务器返回的地址，不存 base64，避免把存储撑满。
 * -------------------------------------------------------------------------- */
const RESULT_STORAGE_KEY = 'detect_last_result';

const persistResult = (result) => {
  try {
    if (!result) {
      sessionStorage.removeItem(RESULT_STORAGE_KEY);
      return;
    }
    // 只挑必要字段：结果对象里带了 _rawData(含 base64 标注图)，不能整包存
    sessionStorage.setItem(
      RESULT_STORAGE_KEY,
      JSON.stringify({
        diseases: result.diseases,
        originalImage: result.originalImage,
        annotatedImage: result.annotatedImage,
        historyId: result.historyId,
        timestamp: result.timestamp,
        healthy: result.healthy,
        savedAt: Date.now(),
      }),
    );
  } catch (error) {
    // 存储不可用（隐私模式/超配额）不影响识别主流程
    console.warn('[detect] 结果持久化失败:', error?.message || error);
  }
};

const restoreResult = () => {
  try {
    const raw = sessionStorage.getItem(RESULT_STORAGE_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw);
    // 超过 2 小时的结果不再恢复：田间情况可能已变，避免用户误当成本次结果
    if (!saved?.diseases?.length || Date.now() - (saved.savedAt || 0) > 2 * 60 * 60 * 1000) {
      sessionStorage.removeItem(RESULT_STORAGE_KEY);
      return;
    }
    detectionResult.value = saved;
    $toast.info(t('detect.resultRestored'), { duration: 4000 });
  } catch (error) {
    console.warn('[detect] 结果恢复失败:', error?.message || error);
  }
};

// 触发文件选择
const triggerFileInput = () => {
  fileInput.value?.click();
};

// 第 74 批：手机端两个入口 —— 直接拍照 / 从相册选
// 第 75 批：「拍照」改为**页面内拍照**（getUserMedia 实时取景 + 快门），
// 只有当前环境拿不到摄像头时（局域网 http / 浏览器不支持 / 权限被拒）
// 才回退到 `<input capture>` 唤起系统相机 —— 回退路径保留，不是可选项：
// 农户用手机访问 http://192.168.x.x:5173 时浏览器根本不暴露 mediaDevices。
const cameraVisible = ref(false);

// ---------------------------------------------------------------------------
// 第 91 批：识别纠错要能选"正确病害"
// ---------------------------------------------------------------------------
// 为什么值得多一个下拉：反馈里只有"对/错"时，负反馈**只能计数**；
// 一旦带上"正确答案是番茄晚疫病"，这条反馈就成了一个可训练样本
// （后端 Feedback.corrected_pest + verify_status，导出见
//   manage.py export_feedback_dataset）。下拉不选也能提交，不阻塞用户。
const pestOptions = ref([]);
const pestOptionsLoading = ref(false);

const loadPestOptions = async () => {
  if (pestOptions.value.length || pestOptionsLoading.value) return;
  pestOptionsLoading.value = true;
  try {
    pestOptions.value = await fetchPestOptions();
  } catch (error) {
    // 拉不到就只是没有下拉可选项，不影响识别与反馈本身
    console.warn('加载病害列表失败（纠错下拉将不可用）:', error);
  } finally {
    pestOptionsLoading.value = false;
  }
};

const openCamera = () => {
  if (hasInAppCamera()) {
    cameraVisible.value = true;
    return;
  }
  $toast.info(t(window.isSecureContext ? 'camera.unsupported' : 'camera.insecure'), { duration: 4000 });
  cameraInput.value?.click();
};

const openGallery = () => fileInput.value?.click();

/** 页面内拍到的照片：复用原有压缩/校验/预览流程 */
/**
 * 页面内取景失败时的降级（第 334 批）
 *
 * `CameraCapture` 在 `getUserMedia` 不可用（http 下、iOS 老版本、权限被拒）时
 * emit 一个 i18n key；这里把它提示出来，然后**自动打开系统文件选择器** ——
 * 否则用户看到"打不开相机"就卡住了。
 */
const onCameraFallback = (reasonKey) => {
  ElMessage.warning(t(reasonKey || 'camera.unsupported'));
  cameraVisible.value = false;
  // 延迟一拍再触发 input：等弹层关闭动画结束，避免 iOS 忽略 click
  setTimeout(() => galleryInput.value?.click(), 120);
};

const onCameraCaptured = (file) => {
  handleFile(file);
};

/*
 * 第 165 批：压缩逻辑已提取到 `@/utils/imageCompress`（论坛配图、新闻配图、编辑器插图也用它）。
 * 原来这段是本页私有的，于是别的上传入口**没有压缩** —— 农户拍一张 6MB 的照片发帖，
 * 只会得到"图片太大了（上限 5 MB）"。
 * UPLOAD_LIMIT 仍在本页用（选图时的即时校验）。
 */
const UPLOAD_LIMIT = 5 * 1024 * 1024;

/**
 * 一键发帖求助（第 167 批）
 * ------------------------------------------------------------------
 * 识别出病害之后最常见的下一步就是"问问别人怎么治"。以前农户得：
 *   记住病名 → 切到发帖页 → 手打一遍 → 再自己把照片传一次。
 * 现在把这三样（病名 / 识别图片地址 / 症状）塞进路由 query，
 * 由发帖页预填成一段草稿，农户补两句就能发。
 *
 * 为什么带"图片地址"而不是文件：识别结果里的图**已经在服务器上**（`/media/...`），
 * 正文口径是 HTML，直接写进 `<img src>` 即可 —— 不必重新上传一遍。
 */
const askInForum = (disease) => {
  if (!disease) return;
  const name = localizedField(disease, 'name') || '';
  const imageUrl = detectionResult.value?.annotatedImage
    || detectionResult.value?.originalImage
    || '';
  // 第 168 批：把病害词条 id 也带过去 —— 发帖页据此预选成标签，
  // "识别 → 求助"发出来的帖子天然归到该病害的讨论里（可按病害聚合）。
  const pestId = disease.id || disease.pest_id || disease.pestId || '';
  router.push({
    name: 'new-post',
    query: {
      ask: name,
      pest: pestId,
      image: imageUrl,
      symptoms: String(localizedField(disease, 'symptoms') || '').slice(0, 200),
    },
  });
};

// 处理文件选择
const onFileSelected = (event) => {
  const file = event.target.files[0];
  if (file) {
    handleFile(file);
  }
};

// 处理拖放
const onDragOver = () => {
  isDragging.value = true;
};

const onDragLeave = () => {
  isDragging.value = false;
};

const onDrop = (event) => {
  isDragging.value = false;
  const file = event.dataTransfer.files[0];
  if (file) {
    handleFile(file);
  }
};

// 处理文件（第 74 批：先本地压缩再使用；提示语走 i18n）
const handleFile = async (file) => {
  if (!file) return;

  // 检查文件类型
  if (!file.type.match('image.*')) {
    $toast.error(t('msg.imageOnly'));
    return;
  }

  // 超大原图先压缩；压缩后仍超限才拒绝
  const compressed = await compressImage(file);
  if (compressed.size > UPLOAD_LIMIT) {
    $toast.error(t('msg.imageTooLarge5'));
    return;
  }

  selectedFile.value = compressed;

  // 创建预览
  const reader = new FileReader();
  reader.onload = (e) => {
    previewUrl.value = e.target.result;
  };
  reader.readAsDataURL(compressed);
};

// 重置预览
const resetPreview = () => {
  previewUrl.value = '';
  selectedFile.value = null;
  if (fileInput.value) {
    fileInput.value.value = '';
  }
  if (cameraInput.value) {
    cameraInput.value.value = '';
  }
};

// 图片加载处理
const handleImageError = (event) => {
  console.error('图片加载失败:', event);
  $toast.error(t('detect.imageLoadFailed'));
};

// 图片加载成功
const handleImageLoad = () => {
};

// 识别结果列表（第 73 批：删除了此前的"作物类型筛选"死代码 ——
// 它依赖一个界面上不存在的作物选择器，且后端结果里也没有作物字段，
// 所以原来的 filter 条件恒为 true，属于永不生效的逻辑）
const filteredDiseases = computed(() => detectionResult.value?.diseases || []);

/* ---- #8 置信度"说人话"：数字之外给出可读判断 ---- */
const CONFIDENCE_KEYS = {
  high: 'detect.confidenceHigh',
  medium: 'detect.confidenceMedium',
  low: 'detect.confidenceLow',
};

const CONFIDENCE_ICONS = {
  high: 'bi-check-circle-fill',
  medium: 'bi-question-circle-fill',
  low: 'bi-exclamation-triangle-fill',
};

const confidenceLevel = (value) => {
  const pct = (value || 0) * 100;
  if (pct >= 70) return 'high';
  if (pct >= 40) return 'medium';
  return 'low';
};

const confidenceText = (value) => t(CONFIDENCE_KEYS[confidenceLevel(value)]);
const confidenceIcon = (value) => CONFIDENCE_ICONS[confidenceLevel(value)];

// 更新进度和状态
const updateProgress = (value, message, detail = '') => {
  progress.value = value;
  statusMessage.value = message;
  if (detail) statusDetail.value = detail;
};

// 进度上限：上传阶段展示真实的已上传字节占比（映射到 0~90%），
// 上传完成后进入服务端识别阶段，用定时器平滑推进到 99%。
// 说明：原代码写的是 `const progressInterval = simulateProgress()`，
// 但 simulateProgress 只是自增一次并返回 undefined，既没有动画，
// clearInterval(undefined) 也清不掉任何东西，相关提示文案从未出现过。
const UPLOAD_PROGRESS_MAX = 90;
const ANALYSIS_PROGRESS_MAX = 99;

// 识别请求的超时（第 159 批）：
// 服务端要跑一次模型推理，CPU 上实测 9~45 秒 —— 旧实例默认 30 秒不够，
// 于是"服务端算完了、前端已经放弃"，用户还被告知是网络问题。
// 这里给到 3 分钟（真正断网时不会等这么久：浏览器会立刻报错）。
const DETECT_TIMEOUT_MS = 180000;
let progressTimer = null;

const stopProgressTimer = () => {
  if (progressTimer) {
    clearInterval(progressTimer);
    progressTimer = null;
  }
};

// 服务端识别阶段的进度动画（识别耗时无法预估，最多推进到 99%）
const startProgressTimer = () => {
  stopProgressTimer();

  progressTimer = setInterval(() => {
    if (progress.value >= ANALYSIS_PROGRESS_MAX) return;

    let increment;
    if (progress.value < 40) {
      increment = Math.random() * 6 + 3;
    } else if (progress.value < 80) {
      increment = Math.random() * 3 + 1.5;
    } else {
      increment = Math.random() * 1 + 0.5;
    }

    progress.value = Math.min(progress.value + increment, ANALYSIS_PROGRESS_MAX);

    if (progress.value < 50) {
      statusMessage.value = t('detect.matching');
      statusDetail.value = t('detect.matchingDetail');
    } else {
      statusMessage.value = t('detect.generating');
      statusDetail.value = t('detect.generatingDetail');
    }
  }, 350);
};

/**
 * 第 50 批：把当前选中的图片存入离线队列
 * 场景：断网、或联网时请求因网络原因失败（服务端 500 之类的业务错误不该进队列）。
 */
const queueForOffline = async () => {
  isDetecting.value = false;
  stopProgressTimer();
  try {
    await enqueueOfflineImage(selectedFile.value);
    const counts = await getOfflineQueue().count();
    window.dispatchEvent(new Event('offline-queue-changed'));
    $toast.success(t('detect.queuedOffline', { count: counts.pending }));
  } catch (error) {
    console.error('[offline] 入队失败:', error);
    $toast.error(t('detect.offlineSaveFailed'));
  }
};

//病害识别
const detectDisease = async () => {
  if (!selectedFile.value) {
    $toast.error(t('detect.selectFirst'));
    return;
  }

  // 第 50 批：离线时不做无意义的请求，直接进本地队列
  if (!isBrowserOnline()) {
    await queueForOffline();
    return;
  }

  isDetecting.value = true;
  detectStartedAt = Date.now();
  progress.value = 0;
  statusMessage.value = t('detect.uploading');
  statusDetail.value = t('detect.uploadingDetail');
  stopProgressTimer();

  const formData = new FormData();
  formData.append('image', selectedFile.value);
  //: 第 214 批：选了作物就带上，让后端把匹配**限定在该作物内**。
  //: 不选则**不带这个字段**，后端行为与改动前完全一致（自动判断）——
  //: 这样"不想选"的用户体验零变化，是纯增量。
  if (cropType.value) formData.append('crop_type', cropType.value);
  //: 每次识别前先清掉上一次的"作物不匹配"提示，避免串台
  cropMismatch.value = null;

  try {
    // 检查是否已登录
    if (!authStore.isAuthenticated) {
      $toast.error(t('msg.loginRequired'));
      await router.push('/login');
      return;
    }

    // 发送识别请求
    //
    // ⚠️ 第 159 批：这里必须**单独放宽超时**。
    // `@/utils/axios`（本页仍在用的旧实例）默认 30 秒，而识别要在服务端跑模型：
    // 在 CPU 上实测 9~45 秒不等（取决于机器与那台服务器加载的权重）——
    // 一旦超过 30 秒，前端会先放弃，用户看到的是"网络错误/已存入离线队列"，
    // 而**服务端其实算完了**（白白浪费一次推理，用户还得再点一次）。
    const response = await api({
      method: 'post',
      url: '/detect/',
      data: formData,
      timeout: DETECT_TIMEOUT_MS,
      headers: {
        'Content-Type': 'multipart/form-data',
        'X-CSRFToken': getCookie('csrftoken')
      },
      withCredentials: true,
      onUploadProgress: (progressEvent) => {
        const total = progressEvent.total || 0;
        const percentCompleted = total ? Math.round((progressEvent.loaded * 100) / total) : 0;

        // 上传阶段占 0~90%，展示真实上传进度
        const scaled = Math.min(UPLOAD_PROGRESS_MAX, Math.round((percentCompleted / 100) * UPLOAD_PROGRESS_MAX));
        if (scaled > progress.value) {
          updateProgress(scaled, t('detect.uploadingPhoto'), t('detect.uploadingPhotoDesc'));
        }

        // 上传完成 → 进入服务端识别阶段
        if (percentCompleted >= 100) {
          updateProgress(UPLOAD_PROGRESS_MAX, t('detect.matching'), t('detect.matchingDetail'));
          startProgressTimer();
        }
      }
    });



    // 检查响应格式 - 现在支持两种格式：
    // 1. 直接返回检测数据: { detection: {...}, history_id: 123 }
    // 2. 包装在 status/data 中: { status: 'success', data: { detection: {...}, history_id: 123 } }

    let responseData = response.data;

    // 如果响应是包装格式，提取data
    if (responseData.status === 'success' && responseData.data) {
      responseData = responseData.data;
    }

    // 确保有检测数据
    if (!responseData.detection) {
      console.error('返回的数据中缺少检测结果:', responseData);
      throw new Error(t('msg.invalidResponse'));
    }

    const detectionData = responseData.detection;

    //: 第 214 批：作物约束对不上时后端会回传 `{selected, detected_crop}`。
    //: 这不是错误、不该打断识别 —— 它只是要**明确告诉用户"你选错了"**，
    //: 否则用户会看到一条跨作物的答案（实测：选"葡萄"、图是苹果病时，
    //: 病名位置显示的是一串英文类名，完全看不出发生了什么）。
    cropMismatch.value = detectionData.crop_mismatch || null;

    // 处理图片URL
    const getFullUrl = (url) => {
      if (!url) return '';
      if (url.startsWith('http')) return url;

      // 规范化路径分隔符，将反斜杠替换为正斜杠
      const normalizedUrl = url.replace(/\\/g, '/');

      // 添加基础URL
      // ⚠️ 第 432 批：只拼**媒体 origin**（去掉 `/api`）。接口基地址与媒体前缀不是一回事，
      //    拼成 `…/api/media/…` 只会 404；生产下 origin 为空 → 同源相对路径。
      const base = mediaOrigin();
      const path = normalizedUrl.startsWith('/') ? normalizedUrl : `/${normalizedUrl}`;

      return `${base}${path}`;
    };

    // 构建结果对象（第 72 批：同时带上英文内容，英文界面下不再回落到中文）
    detectionResult.value = {
      diseases: [{
        name: detectionData.disease || t('detect.unknownDisease'),
        name_en: detectionData.disease_en || '',
        confidence: detectionData.confidence || 0,
        // 第 194 批：把病害标识也带进结果对象。
        // ⚠️ 这是"追问抽屉"能精确回答的前提 —— 助手接口靠 `pest_identifier` 把该病害
        //    直接置顶（见 backend/api/assistant/retriever.py 的"识别结果直连"）。
        //    漏了它不会报错，只是抽屉每次都答"词条未收录"（用户问"这个病打什么药"
        //    在词条正文里匹配不到任何东西）—— 实测就是这个现象，靠 e2e 日志才发现。
        english_identifier: detectionData.english_identifier || detectionData.identifier || '',
        // 使用后端返回的症状和防治建议，如果没有则显示默认值
        symptoms: detectionData.symptoms || detectionData.description || '',
        symptoms_en: detectionData.symptoms_en || detectionData.description_en || '',
        prevention: detectionData.prevention || detectionData.suggestions || '',
        prevention_en: detectionData.prevention_en || '',
        // 保留原始数据，方便调试
        _rawData: detectionData
      }],
      originalImage: getFullUrl(detectionData.original_image || detectionData.image_url || ''),
      annotatedImage: getFullUrl(detectionData.annotated_image || detectionData.annotated_image_url || ''),
      // 539 批：两段式的逐叶结果（无检测模型时为空数组）
      leaves: Array.isArray(detectionData.leaves) ? detectionData.leaves : [],
      // 552 批：多叶图的一句话结论（后端按叶片数 + 置信度汇总）
      leavesSummary: detectionData.leaves_summary || { total: 0, top: null, items: [] },
      // 577 批：上传图质量预检（只提示、不拦截；后端关掉时为空对象）
      quality: detectionData.quality || null,
      // 587 批：逐叶与整图结论是否一致。前端**显式拷贝**——这个对象是手工组装的，
      // 漏一个字段不会报错，只会让提示条永远不出现（第一次就是这样漏掉的）。
      consistency: detectionData.consistency || null,
      historyId: responseData.history_id,
      // 报告里的"检测时间"要用识别发生的时刻，不能用导出时刻
      timestamp: detectionData.timestamp || responseData.timestamp || new Date().toISOString(),
      // #7 健康叶片：后端无检出时返回 identifier='healthy_plant'，
      // 此前会走到"查库失败"分支、界面显示英文 "Healthy Plant"。
      // 这里单独标记出来，由模板渲染绿色"叶片大概率健康"提示。
      healthy:
        detectionData.status === 'healthy' ||
        detectionData.identifier === 'healthy_plant' ||
        /healthy/i.test(detectionData.identifier || ''),
    };

    // 第 74 批：结果落库到 sessionStorage，刷新/后台回收后可恢复
    persistResult(detectionResult.value);

    // 调试信息

    // 打印调试信息


    // 为每个病害添加反馈状态
    detectionResult.value.diseases = detectionResult.value.diseases.map(disease => ({
      ...disease,
      showSuggestionInput: false,
      feedbackSent: false,
      suggestion: '',
      // 第 91 批：识别不正确时，用户选择的"正确病害"（决定这条反馈能不能当训练样本）
      correctedPestId: null,
    }));

    $toast.success(t('detect.done'));

  } catch (error) {
    console.error('识别失败:', error);

    // 第 439 批：游客试用。402 = 今天的试用次数用完（后端也给了一句人话，
    // 这里只负责把顶部的"还剩几次"刷新成真实值，别让人看着 3 次却一直失败）。
    if (authStore.isGuest) {
      authStore.refreshQuota();
      // ⚠️ 状态码有两种读法：@/utils/axios 包成了 `error.status`，
      // 而 @/api/http 直接抛原始 axios 错误（在 `error.response.status`）。
      if ((error?.status ?? error?.response?.status) === 402) {
        // 优先用后端那句话（它已经写明"注册后可继续"），别把 402 的原生 message 抛给用户
        $toast.error(
          error?.data?.message || error?.response?.data?.message || t('guest.exhausted'),
        );
        return;
      }
    }

    // 第 159 批：**超时**要单独拎出来。
    // axios 的超时（`ECONNABORTED`）没有 `response`，于是原来落进了下面的"网络类失败"分支 →
    // 图片被悄悄塞进离线队列，用户看到"已存到离线队列，联网后自动识别"——
    // 可他明明连着网，只是服务端还在跑模型。这里改成明确提示，并且**不入队**。
    if (error?.code === 'ECONNABORTED') {
      console.warn('[detect] 识别请求超时（服务端仍在计算，结果不会返回给本次请求）');
      $toast.error(t('detect.timeout'));
      return;
    }

    // 第 50 批：网络类失败（拿不到 response，或明确是断网）→ 进离线队列，
    // 而不是让用户"白拍一张"。业务错误（400/413/500 等有 response 的）仍按普通错误提示。
    const isNetworkError = !error?.response || error?.code === 'ERR_NETWORK' || !isBrowserOnline();
    if (isNetworkError && selectedFile.value) {
      await queueForOffline();
      return;
    }

    // #11 错误提示人话化：后端 4xx 的 detail 是面向用户的短句（如"未检测到图片文件"），
    // 直接展示；503 用本地化文案（"识别服务暂时不可用"）；
    // 其余 5xx / 无响应属于服务端故障，技术细节留在控制台，
    // 界面只给农户能行动的那句话（重拍一张），不要把 Python 异常抛给用户。
    const status = error?.response?.status;
    const serverDetail = error?.response?.data?.detail || error?.response?.data?.error;
    const isUserFacing = status && status >= 400 && status < 500 && serverDetail;

    if (!isUserFacing) {
      console.error('[detect] 识别失败（已对用户隐藏技术细节）:', {
        status,
        detail: serverDetail,
        message: error?.message,
      });
    }

    if (status === 503) {
      $toast.error(t('detect.serviceUnavailable'));
    } else {
      $toast.error(isUserFacing ? serverDetail : t('detect.detectFailed'));
    }

    // 如果未授权，跳转到登录页
    if (error.response?.status === 401) {
      await router.push('/login');
    }
  } finally {
    // 第 240 批：**让扫描线至少完整扫过一遍**。
    // 本地 YOLO 只要 0.3~0.8 秒，detecting 一帧就结束 → 扫描线等于没做（用户实测"看不到"）。
    // 代价是结果最多晚 1.1 秒出现；只影响"看见动效"，不影响识别结果本身。
    const elapsed = Date.now() - detectStartedAt;
    if (elapsed < MIN_SCAN_VISIBLE_MS) {
      await new Promise((resolve) => setTimeout(resolve, MIN_SCAN_VISIBLE_MS - elapsed));
    }
    isDetecting.value = false;
    stopProgressTimer();
    progress.value = 0;
    // 第 439 批：游客识别成功 → 立刻刷新"还剩几次"（顶部试用条）
    if (authStore.isGuest) authStore.refreshQuota();
  }
};

// 处理用户反馈点击
const handleFeedback = (disease, isCorrect) => {
  // 如果正在加载中，不处理点击
  if (disease.feedbackLoading) return;
  
  // 如果点击的是当前已选中的按钮，不处理
  if (disease.user_feedback === isCorrect) return;
  
  // 更新反馈状态
  disease.user_feedback = isCorrect;
  disease.feedbackSent = false;
  
  // 如果选择"准确"，直接提交反馈
  if (isCorrect) {
    submitFeedback(disease, isCorrect);
  } else {
    // 如果选择"不准确"，显示建议输入框
    disease.showSuggestionInput = true;
    // 初始化建议文本
    if (disease.suggestionText === undefined) {
      disease.suggestionText = '';
    }
  }
};

// 提交反馈到后端
const submitFeedback = async (disease, isCorrect = false) => {
  if (!detectionResult.value) {
    $toast.error(t('detect.nothingToSubmit'));
    return;
  }

  // 设置加载状态
  disease.feedbackLoading = true;
  disease.showSuggestionInput = false;

  try {
    // 获取CSRF token
    const csrftoken = getCookie('csrftoken');
    if (!csrftoken) {
      console.warn('未找到CSRF token，请求可能被拒绝');
    }

    // 创建FormData对象
    const formData = new FormData();

    // 获取病害名称
    // 第 79 批：这里的文案会作为**反馈数据**存进库（feedback.disease_name / suggestion），
    // 所以必须按当前界面语言写入，否则英文用户提交的反馈在后台仍是中文。
    const diseaseName =
      detectionResult.value.diseases?.[0]?.name
      || detectionResult.value.disease_name
      || t('detect.unknownDisease');

    // 添加表单字段
    // 第 26 批：标明这是"识别纠错"类反馈，避免在「意见反馈」页/后台里被当成功能建议
    formData.append('category', 'recognition');
    formData.append('disease_name', diseaseName);
    formData.append('is_correct', isCorrect);
    
    // 添加建议文本
    const suggestionText = isCorrect
      ? t('detect.feedbackCorrect')
      : (disease.suggestionText || t('detect.feedbackIncorrect'));
    formData.append('suggestion', suggestionText);

    // 添加检测记录ID
    if (detectionResult.value?.id) {
      formData.append('detection_id', detectionResult.value.id);
    }

    // 第 91 批：用户选了"正确病害"就带上 —— 后端据此把这条反馈标记成可训练样本
    // （Feedback.corrected_pest）。不选也不影响提交，只是进不了数据集。
    if (!isCorrect && disease.correctedPestId) {
      formData.append('corrected_pest_id', disease.correctedPestId);
    }

    // 添加图片文件（如果有）
    if (selectedFile.value) {
      formData.append('image', selectedFile.value);
    }


    // 发送multipart/form-data请求
    // 使用axios实例，确保已经配置了baseURL
    await axios.post('/feedback/', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
        'X-CSRFToken': csrftoken || ''
      },
      withCredentials: true
    });

    $toast.success(t('detect.feedbackThanks'));

    // 更新UI状态
    disease.feedbackSent = true;
    disease.showSuggestionInput = false;
    
    // 更新disease对象的状态
    disease.user_feedback = isCorrect;
    if (!isCorrect) {
      disease.suggestionText = disease.suggestionText || t('detect.feedbackIncorrect');
    }

    // 更新detectionResult中的反馈状态
    if (detectionResult.value && detectionResult.value.diseases) {
      const updatedDiseases = detectionResult.value.diseases.map(d => {
        if (d.name === disease?.name) {
          return { ...d, feedbackSent: true, showSuggestionInput: false };
        }
        return d;
      });
      detectionResult.value = { ...detectionResult.value, diseases: updatedDiseases };
    }
    if (detectionResult.value) {
      detectionResult.value.hasFeedback = true;
    }

  } catch (error) {
    console.error('提交反馈失败:', error);
    
    // 恢复状态
    disease.feedbackSent = false;
    
    let errorMessage = t('msg.operationFailedRetry');
    
    if (error.response) {
      // 请求已发出，但服务器响应的状态码不在 2xx 范围内
      console.error('错误响应数据:', error.response.data);
      console.error('错误状态码:', error.response.status);
      console.error('错误头部:', error.response.headers);
      
      errorMessage = error.response.data?.detail || error.response.statusText || errorMessage;
      
      // 如果是因为未授权，可能需要重新登录
      if (error.response.status === 401) {
        await router.push('/login');
      }
    } else if (error.request) {
      // 请求已发出但没有收到响应
      console.error('请求已发出但没有响应:', error.request);
      errorMessage = t('msg.cannotConnect');
    } else {
      // 其他错误
      console.error('请求配置错误:', error.message);
      errorMessage = error.message || errorMessage;
    }
    
    $toast.error(errorMessage);
    pulseShake(); // 第 240 批：卡片轻微抖动
    
    // 如果是"不准确"的反馈，重新显示输入框
    if (!isCorrect) {
      disease.showSuggestionInput = true;
    }
  }
};

// 辅助函数：获取CSRF token
function getCookie(name) {
  let cookieValue = null;
  if (document.cookie && document.cookie !== '') {
    const cookies = document.cookie.split(';');
    for (let i = 0; i < cookies.length; i++) {
      const cookie = cookies[i].trim();
      if (cookie.substring(0, name.length + 1) === (name + '=')) {
        cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
        break;
      }
    }
  }
  return cookieValue;
}

// 重置识别
const resetDetection = () => {
  detectionResult.value = null;
  isDetecting.value = false;
  progress.value = 0;
  statusMessage.value = t('detect.preparing');
  statusDetail.value = t('detect.initializing');
  persistResult(null);
  resetPreview();
};

// 下载报告
// #13 报告统一为 PDF：原来这里自己拼一段 HTML 再下载 .html 文件，
// 而历史记录页早已有 PDF 导出（utils/pdfReport.js），同一系统两种格式。
// 现在改为复用同一套 PDF 实现，并把防治方法转成结构化列表，
// 让 PDF 里按「农业防治 / 化学防治 / …」分类展示，而不是一坨文本。
const buildMethodsFromText = (text) => {  if (!text) return [];
  const CATEGORY_MATCHERS = [
    { re: /^(农业防治|栽培防治|Cultural[^\u4e00-\u9fff:：]*)/i, category: 'AGRICULTURAL' },
    { re: /^(化学防治|药剂防治|Chemical[^\u4e00-\u9fff:：]*)/i, category: 'CHEMICAL' },
    { re: /^(生态防治|Ecological[^\u4e00-\u9fff:：]*)/i, category: 'ECOLOGICAL' },
    { re: /^(物理防治|Physical[^\u4e00-\u9fff:：]*)/i, category: 'PHYSICAL' },
    { re: /^(监测预警|Monitoring[^\u4e00-\u9fff:：]*)/i, category: 'MONITORING' },
  ];

  return String(text)
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      for (const { re, category } of CATEGORY_MATCHERS) {
        if (re.test(line)) {
          const measure = line.replace(re, '').replace(/^[\s:：、.]+/, '').trim();
          return { category, measure: measure || line };
        }
      }
      return { category: 'AGRICULTURAL', measure: line };
    })
    .filter((m) => m.measure);
};

const downloadReport = async () => {
  if (!detectionResult.value) return;

  $toast.info(t('detect.downloading'));
  try {
    const disease = filteredDiseases.value[0] || {};

    // 组装成 pdfReport 认识的记录形状（与历史记录页同一套字段）
    const record = {
      id: detectionResult.value.historyId,
      confidence: disease.confidence,
      timestamp: detectionResult.value.timestamp,
      pest_info: {
        name: disease.name,
        name_en: disease.name_en,
        crop_type: disease.cropType || disease.crop_type,
        crop_type_en: disease.crop_type_en,
        english_identifier: disease.english_identifier || disease.identifier,
        symptoms: disease.symptoms,
        symptoms_en: disease.symptoms_en,
        prevention_methods: buildMethodsFromText(disease.prevention),
      },
      // PDF 在防治方法为空时回落到这段纯文本
      prevention: localizedField(disease, 'prevention'),
    };

    const fileName = await downloadDetectionReportPdf(record, {
      imageUrl: detectionResult.value.originalImage,
      annotatedImageUrl: detectionResult.value.annotatedImage,
    });

    $toast.success(t('detect.reportOk', { name: fileName }));
  } catch (error) {
    console.error('生成报告时出错:', error);
    $toast.error(t('detect.reportFailed'));
  }
};

// 格式化防治建议文本，处理换行符
const formatPreventionText = (text) => {
  if (!text) return t('detect.noPrevention');

  // 首先将文本按换行符分割成数组
  const lines = text.split('\n').filter(line => line.trim() !== '');

  // 如果只有一行，直接返回
  if (lines.length === 1) return text;

  // 多行文本，添加有序列表
  return lines.map((line) => {
    const trimmed = line.trim();
    // 如果行以数字加句点开头，保持原样
    if (/^\d+\./.test(trimmed)) {
      return trimmed;
    }
    // 否则添加项目符号
    return `• ${trimmed}`;
  }).join('<br>');
};

/* 第 74 批：进入页面时恢复上次的识别结果（刷新 / 后台标签被回收后的兜底）。
   注意组件被 <keep-alive include="DetectView"> 缓存，onMounted 只在首次挂载触发，
   因此这里不会在站内来回切换时重复弹提示。 */
const consistencyConflict = computed(() => {
  const c = detectionResult.value?.consistency;
  if (!c || c.agree !== false) return null;
  return c;
});

onMounted(() => {
  restoreResult();
  // 第 91 批：纠错下拉的候选列表（只在需要时才用，提前拉好避免用户点开等）
  loadPestOptions();
  // 第 214 批：作物下拉的候选（失败就不显示这个下拉，不阻塞识别）
  loadCropOptions();
});
</script>

<style scoped>
/* 539 批：逐叶结果列表 */
.quality-alert {
  margin: 8px 0;
}

.leaves-conclusion {
  font-weight: 600;
  color: #2e7d32;
  margin-bottom: 0.35rem;
}
.whole-image-ref {
  font-size: 0.75rem;
  font-weight: 400;
  color: #6c757d;
  border: 1px solid #dee2e6;
  border-radius: 0.75rem;
  padding: 0.05rem 0.45rem;
  margin-left: 0.5rem;
  vertical-align: middle;
}
.leaves-card .leaves-hint {
  font-size: 0.85rem;
  color: #6c757d;
  margin-bottom: 0.75rem;
}
.leaves-list {
  list-style: none;
  padding: 0;
  margin: 0;
}
.leaf-row {
  display: flex;
  gap: 0.75rem;
  align-items: baseline;
  flex-wrap: wrap;
  padding: 0.5rem 0;
  border-bottom: 1px dashed #e5e7eb;
}
.leaf-row:last-child {
  border-bottom: none;
}
.leaf-index {
  font-weight: 600;
  color: #2e7d32;
  min-width: 2rem;
}
.leaf-main {
  font-weight: 600;
}
.leaf-sub {
  font-size: 0.85rem;
  color: #6c757d;
}

/* 第 330 批：窄屏用「…」收次要操作 */
.action-more { display: none; }

@media (max-width: 600px) {
  .action-secondary { display: none; }
  .action-more { display: inline-flex; }
}

.disease-result {
  font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif;
}

.section-title {
  color: #333;
  margin-bottom: 0.75rem;
  font-size: 1.1rem;
}

/* ══ 第 214 批：识别前选作物 ══════════════════════════════════════════════ */
.crop-picker {
  display: flex;
  flex-wrap: wrap;              /* 窄屏自动换行，不做横向滚动 */
  align-items: center;
  gap: 0.5rem 0.75rem;
  margin: 0.75rem 0;
  padding: 0.6rem 0.85rem;
  background: #f8faf9;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
}

.crop-picker-label {
  font-size: 0.9rem;
  font-weight: 500;
  color: #1f2937;
  margin: 0;
  white-space: nowrap;
}

.crop-picker-select {
  /* 触控目标不小于 40px（页面既有的字号/触控提档规则一致） */
  min-height: 40px;
  padding: 0.3rem 0.6rem;
  font-size: 0.9rem;
  color: #1f2937;
  background: #fff;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  max-width: 100%;
}

.crop-picker-select:focus {
  outline: 2px solid #2f6b4f;
  outline-offset: 1px;
}

.crop-picker-hint {
  font-size: 0.78rem;
  color: #6b7280;
  flex: 1 1 12rem;
}

/* ══ 第 214 批：作物选错的提示（琥珀色，与"健康"绿条、"降级"棕黄都区分开）══ */
.crop-mismatch-banner {
  display: flex;
  align-items: flex-start;
  gap: 0.75rem;
  margin-bottom: 1rem;
  padding: 0.85rem 1rem;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-left: 4px solid #d97706;
  border-radius: 10px;
}

.crop-mismatch-icon {
  color: #d97706;
  font-size: 1.15rem;
  line-height: 1.4;
  flex: none;
}

.crop-mismatch-banner strong {
  display: block;
  color: #92400e;
  font-size: 0.95rem;
  margin-bottom: 0.15rem;
}

.crop-mismatch-banner p {
  margin: 0;
  font-size: 0.85rem;
  color: #78350f;
  line-height: 1.6;
}

.symptoms-content, .solutions-content {
  background-color: #f8f9fa;
  border-left: 4px solid #0d6efd;
  padding: 1rem;
  margin-bottom: 1.5rem;
}

.solutions-content {
  border-left-color: #198754;
}

.card {
  box-shadow: 0 0.5rem 1rem rgba(0, 0, 0, 0.1);
  border: none;
  border-radius: 0.5rem;
}

.card-body {
  padding: 1.5rem;
}

.btn-outline-success, .btn-outline-danger {
  min-width: 80px;
}

.badge {
  font-weight: 500;
  padding: 0.5em 0.8em;
  border-radius: 0.5rem;
}

textarea.form-control {
  border-radius: 0.375rem;
  border: 1px solid #dee2e6;
  resize: vertical;
  min-height: 100px;
}

.img-fluid {
  max-width: 100%;
  height: auto;
  border-radius: 0.375rem;
}

.disease-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-bottom: 0.75rem;
  border-bottom: 1px solid #eee;
}

.disease-name {
  color: #2c3e50;
  font-weight: 600;
  margin: 0;
}

.confidence-badge .badge {
  font-size: 0.85rem;
  font-weight: 500;
  padding: 0.35em 0.65em;
}

.section-title {
  color: #495057;
  font-weight: 600;
  margin-bottom: 0.75rem;
  display: flex;
  align-items: center;
}

.symptoms-content {
  background-color: #f8f9fa;
  border-left: 4px solid #ffc107;
  font-size: 0.95rem;
  line-height: 1.6;
}

.solutions-list {
  background-color: #f8f9fa;
  border-radius: 0.5rem;
  padding: 1rem;
}

.solution-item {
  padding: 0.5rem 0;
  display: flex;
  align-items: flex-start;
  border-bottom: 1px dashed #dee2e6;
}

.solution-item:last-child {
  border-bottom: none;
}

.solution-item i {
  margin-top: 0.2rem;
  flex-shrink: 0;
}

.solution-text {
  flex-grow: 1;
  line-height: 1.5;
}

/* 响应式调整 */
@media (max-width: 768px) {
  .disease-header {
    flex-direction: column;
    align-items: flex-start;
    gap: 0.5rem;
  }

  .confidence-badge {
    width: 100%;
  }
}

/* ================= 现代化覆写（设计变量见 assets/theme.css） ================= */
.detect-page {
  width: 100%;
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 24px 48px;
  box-sizing: border-box;
}

/* ---------------- 上传卡片 ---------------- */
.upload-card {
  padding: 40px;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--surface);
  box-shadow: var(--shadow-md);
}

.upload-head {
  margin-bottom: 26px;
  text-align: center;
}

.upload-head h2 {
  margin: 0 0 8px;
  font-size: 24px;
  font-weight: 800;
  color: var(--ink-900);
}

.upload-head p {
  margin: 0;
  font-size: 13.5px;
  color: var(--ink-500);
}

.drop-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 260px;
  padding: 40px 24px;
  border: 2px dashed var(--border-strong);
  border-radius: var(--radius-lg);
  background: var(--surface-muted);
  cursor: pointer;
  transition: border-color var(--dur) var(--ease), background-color var(--dur) var(--ease),
    box-shadow var(--dur) var(--ease);
}

/* 第 585 批：手机上上传区 260px 太高，把「开始识别」挤出首屏；
   触摸屏也没有"拖拽"这一说，文案已同步改成"点击选择" */
@media (max-width: 640px) {
  .drop-zone {
    min-height: 180px;
    padding: 24px 16px;
  }
}

.drop-zone:hover {
  border-color: var(--brand-400);
  background: var(--brand-50);
}

.drop-zone.is-dragging {
  border-color: var(--brand-500);
  background: var(--brand-50);
  box-shadow: var(--shadow-focus);
}

.drop-zone.has-preview {
  padding: 12px;
  border-style: solid;
  background: var(--surface);
}

.drop-icon {
  margin-bottom: 16px;
  font-size: 54px;
  line-height: 1;
  color: var(--brand-400);
}

.drop-title {
  margin: 0 0 6px;
  font-size: 15.5px;
  font-weight: 600;
  color: var(--ink-700);
}

.drop-hint {
  margin: 0;
  font-size: 13px;
  color: var(--ink-400);
}

.drop-preview {
  display: block;
  max-width: 100%;
  max-height: 320px;
  border-radius: var(--radius);
}

.upload-actions {
  display: flex;
  justify-content: center;
  gap: 14px;
  flex-wrap: wrap;
  margin-top: 26px;
}

/* ---------------- 识别中 ---------------- */
.detecting {
  padding: 56px 32px;
  text-align: center;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
}

/* ============================================================================
   第 240 批：识别等待动效（纯 CSS，零功能改动）
   ----------------------------------------------------------------------------
   原则：
     · 只用 transform / opacity（走合成层，不触发重排）；
     · 扫描线只在 isDetecting 期间渲染，识别结束即移除（不改结果展示时机）；
     · 尊重 prefers-reduced-motion（系统开了"减少动态效果"就降级为静态）。
   ========================================================================== */
.scan-wrap {
  text-align: center;
}

/* 宽度跟着图片走：容器用 inline-block + img 定高，就不会出现 object-fit 的黑边 */
.scan-stage {
  position: relative;
  display: inline-block;
  overflow: hidden;
  border-radius: 16px;
  margin-bottom: 20px;
  background: #0f1f17;
  box-shadow: 0 10px 28px rgba(15, 31, 23, 0.18);
}

.scan-photo {
  display: block;
  max-height: 380px;
  width: auto;
  max-width: 100%;
  opacity: 0.92;
}

.scan-tint {
  position: absolute;
  inset: 0;
  background: linear-gradient(180deg, rgba(15, 31, 23, 0.35), rgba(15, 31, 23, 0.1));
  animation: scan-breathe 2.4s ease-in-out infinite;
  pointer-events: none;
}

.scan-line {
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
  height: 3px;
  background: linear-gradient(90deg, transparent, #7ee2b8 20%, #b9f4d8 50%, #7ee2b8 80%, transparent);
  box-shadow: 0 0 14px rgba(126, 226, 184, 0.85);
  animation: scan-sweep 1.4s cubic-bezier(0.5, 0, 0.5, 1) infinite;
  pointer-events: none;
}

.scan-caption {
  position: absolute;
  left: 50%;
  bottom: 14px;
  transform: translateX(-50%);
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  border-radius: 999px;
  background: rgba(15, 31, 23, 0.72);
  color: #e9f7ef;
  font-size: 13px;
  white-space: nowrap;
  backdrop-filter: blur(4px);
}

.scan-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #7ee2b8;
  animation: scan-pulse 1.2s ease-in-out infinite;
}

@keyframes scan-sweep {
  0% { top: 0; opacity: 0; }
  12% { opacity: 1; }
  88% { opacity: 1; }
  100% { top: 100%; opacity: 0; }
}

@keyframes scan-breathe {
  0%, 100% { opacity: 0.55; }
  50% { opacity: 0.25; }
}

@keyframes scan-pulse {
  0%, 100% { transform: scale(1); opacity: 0.7; }
  50% { transform: scale(1.5); opacity: 1; }
}

/* 结果出现：整体上移淡入（v-if 重新挂载即自动播放） */
.results-container {
  animation: result-fade-up 0.32s cubic-bezier(0.22, 0.8, 0.3, 1) both;
}

/* 病害卡片依次出现（延迟由模板的 animation-delay 控制） */
.result-enter {
  animation: result-fade-up 0.3s cubic-bezier(0.22, 0.8, 0.3, 1) both;
}

@keyframes result-fade-up {
  from { opacity: 0; transform: translateY(10px); }
  to { opacity: 1; transform: translateY(0); }
}

/* 失败：上传卡片轻微左右抖动 */
@keyframes shake-x {
  0%, 100% { transform: translateX(0); }
  20% { transform: translateX(-4px); }
  40% { transform: translateX(4px); }
  60% { transform: translateX(-3px); }
  80% { transform: translateX(2px); }
}

.upload-card.is-shaking {
  animation: shake-x 0.5s ease-in-out;
}

/* 移动端：线更细、更慢 */
@media (max-width: 768px) {
  .scan-line { height: 2px; animation-duration: 1.8s; }
  .scan-caption { font-size: 12px; padding: 6px 12px; }
}

/* 系统开启"减少动态效果"：全部降级 */
@media (prefers-reduced-motion: reduce) {
  .scan-tint,
  .scan-line,
  .scan-dot,
  .results-container,
  .result-enter,
  .upload-card.is-shaking {
    animation: none !important;
  }
}

.detect-progress {
  height: 12px;
  margin-bottom: 26px;
  border-radius: var(--radius-pill);
  background: var(--ink-100);
  overflow: hidden;
}

.detect-progress-bar {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  height: 100%;
  padding-right: 10px;
  border-radius: var(--radius-pill);
  background: var(--gradient-brand);
  color: #fff;
  font-size: 11.5px;
  font-weight: 700;
  transition: width 0.35s var(--ease);
}

.detecting-status {
  display: inline-flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

.detecting-status h4 {
  margin: 0;
  font-size: 17px;
  font-weight: 700;
  color: var(--ink-800);
}

.detecting-spinner {
  width: 20px;
  height: 20px;
  border: 3px solid var(--brand-100);
  border-top-color: var(--brand-600);
  border-radius: 50%;
  animation: detect-spin 0.9s linear infinite;
}

@keyframes detect-spin {
  to {
    transform: rotate(360deg);
  }
}

.detecting-detail {
  margin: 0;
  font-size: 13.5px;
  color: var(--ink-500);
}

/* ---------------- 结果区 ---------------- */
.results-container {
  width: 100%;
}

.results-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 22px;
}

.results-header h3 {
  margin: 0;
  font-size: 22px;
  font-weight: 800;
  color: var(--ink-900);
}

.results-actions {
  display: flex;
  gap: 10px;
}

.result-media-card .card-header,
.result-detail-card .card-header {
  padding: 14px 20px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}

.result-media-card .card-header h5,
.result-detail-card .card-header h5 {
  font-size: 15px;
  font-weight: 700;
  color: var(--ink-800);
}

.result-media-card .card-body {
  padding: 18px;
}

.result-media-card img {
  max-height: 340px;
  object-fit: contain;
  border-radius: var(--radius);
}

/* 病害详情排版 */
.result-detail-card .card-body {
  padding: 26px 24px;
}

.result-detail-card h4 {
  font-size: 20px;
  font-weight: 800;
  color: var(--ink-900);
}

.result-detail-card h5 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--border);
  font-size: 15.5px;
  font-weight: 700;
  color: var(--brand-700);
}

.result-detail-card h5 i {
  color: var(--brand-500);
}

.result-detail-card p {
  font-size: 14px;
  line-height: 1.9;
  color: var(--ink-700);
}

.result-detail-card .badge {
  padding: 8px 16px;
  border-radius: var(--radius-pill);
  background: var(--gradient-brand);
  font-size: 13px;
}

/* ---------------- 响应式 ---------------- */
@media (max-width: 768px) {
  .detect-page {
    padding: 0 16px 32px;
  }

  .upload-card {
    padding: 22px 18px;
  }

  .upload-head h2 {
    font-size: 19px;
  }

  .drop-zone {
    min-height: 200px;
    padding: 26px 16px;
  }

  .detecting {
    padding: 36px 20px;
  }
}

/* ============================================================================
 * 第 73 批新增：#7 健康叶片提示条 / #8 置信度可读化 / #23 字号与触控提档
 * ========================================================================== */

/* 健康叶片：绿色肯定式表达，而不是"没查到病害"的失败感 */
.healthy-banner {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  margin-bottom: 20px;
  padding: 16px 20px;
  border: 1px solid var(--brand-200, #bfe3cd);
  border-left: 5px solid var(--brand-500, #3d9a68);
  border-radius: var(--radius, 14px);
  background: linear-gradient(180deg, #e8f6ee, #fbfefc);
}

.healthy-banner .healthy-icon {
  flex: none;
  font-size: 26px;
  color: var(--brand-600, #2a7f53);
  line-height: 1.2;
}

.healthy-banner strong {
  display: block;
  font-size: var(--font-size-title-sm, 18px);
  color: var(--brand-800, #194f37);
}

.healthy-banner p {
  margin: 4px 0 0;
  font-size: var(--font-size-base, 16px);
  line-height: 1.7;
  color: var(--ink-600, #566b60);
}

/* 病名：田间一眼要看清（#23 关键信息 ≥22px） */
.detect-disease-name {
  font-size: var(--font-size-key, 24px);
  font-weight: 800;
  color: var(--ink-900, #14231c);
}

/* ----------------------------------------------------------------------------
 * 第 74 批：拍摄 / 相册 双入口
 * ----------------------------------------------------------------------------
 * 农户最自然的动作是举手机对着叶子拍。原来只有一个虚线拖拽框（点击后弹
 * "文件浏览"），手机端还得先拍照存相册再翻回来找。这里在不删原拖拽框的
 * 前提下，于其上方加两个大按钮：左"拍照"直接调后置摄像头，右"从相册选"。
 * 触控目标 ≥48px，田间单手可点。
 * -------------------------------------------------------------------------- */
.upload-entries {
  display: flex;
  gap: 12px;
  margin: 18px 0 4px;
}

.entry-btn {
  flex: 1 1 0;
  min-height: 48px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 12px 16px;
  border: 1px solid var(--border-strong, #d3dfd8);
  border-radius: var(--radius-pill, 999px);
  background: var(--surface, #fff);
  color: var(--ink-700, #3a4d43);
  font-size: var(--font-size-base, 16px);
  font-weight: 700;
  cursor: pointer;
  transition: transform var(--dur, 0.24s) var(--ease, ease),
    box-shadow var(--dur, 0.24s) var(--ease, ease),
    border-color var(--dur, 0.24s) var(--ease, ease);
}

.entry-btn i {
  font-size: 19px;
}

.entry-btn:hover {
  transform: translateY(-1px);
  border-color: var(--brand-400, #5fb088);
  color: var(--brand-700, #1f6343);
  background: var(--brand-50, #f1f9f4);
  box-shadow: var(--shadow-sm, 0 2px 8px rgba(19, 58, 41, 0.06));
}

/* 「拍照」是主路径：绿色实底，视觉上引导农户先点这里 */
.entry-btn.is-primary {
  border-color: transparent;
  background: var(--gradient-brand, linear-gradient(135deg, #3d9a68, #1f6343));
  color: #fff;
  box-shadow: 0 6px 16px rgba(31, 99, 67, 0.22);
}

.entry-btn.is-primary:hover {
  color: #fff;
  background: var(--brand-700, #1f6343);
  box-shadow: 0 10px 22px rgba(31, 99, 67, 0.3);
}

/* 窄屏：两个按钮上下排列，各自占满整行，便于单手点 */
@media (max-width: 480px) {
  .upload-entries {
    flex-direction: column;
    gap: 10px;
  }

  .entry-btn {
    min-height: 52px;
    font-size: 17px;
  }
}

/* 置信度：彩色胶囊 + 可读判断 + 百分比 */
.confidence-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  border-radius: var(--radius-pill, 999px);
  font-size: var(--font-size-sm, 14px);
  font-weight: 700;
  white-space: nowrap;
}

.confidence-chip em {
  font-style: normal;
  font-weight: 600;
  opacity: 0.75;
}

.confidence-chip.is-high {
  color: var(--brand-800, #194f37);
  background: var(--brand-100, #ddf0e5);
}

.confidence-chip.is-medium {
  color: #8a5a12;
  background: #fdf3e2;
}

.confidence-chip.is-low {
  color: #a33227;
  background: #fdecea;
}

.confidence-note {
  margin: -6px 0 16px;
  font-size: var(--font-size-xs, 13px);
  color: var(--ink-500, #78897f);
}

/* #23 触控与字号：田间强光下正文不小于 16px */
.result-detail-card .card-body p,
.result-detail-card .card-body li {
  font-size: var(--font-size-base, 16px);
  line-height: 1.85;
}

/* 第 194 批：追问入口。做成"可点的一条"而不是纯按钮 ——
   左侧一句话说明它能干什么，右侧才是按钮，避免用户不知道点它会发生什么。 */
.ask-assistant-entry {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  flex-wrap: wrap;
  padding: 0.75rem 1rem;
  margin: 0 0 1.25rem;
  background: var(--brand-50, #eef7f1);
  border: 1px solid var(--brand-200, #cfe6d8);
  border-radius: 8px;
}

.ask-suggestions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
}

/* 第 329 批：窄屏下追问建议**横排滚动**，不要每个 chip 独占一行。
   实测（375px）：3 个 chip 各占一行，把操作区从 3 行顶到 7 行。
   用 nowrap + overflow-x 后压成 1 行；标题固定在左侧不参与滚动。 */
@media (max-width: 600px) {
  .ask-suggestions {
    flex-wrap: nowrap;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: none;
    padding-bottom: 2px;
  }

  .ask-suggestions::-webkit-scrollbar {
    display: none;
  }

  .ask-suggestions-title {
    flex: none;
    position: sticky;
    left: 0;
    background: var(--surface, #fff);
    padding-right: 4px;
    z-index: 1;
  }

  .ask-suggestion-chip {
    flex: none;
    white-space: nowrap;
  }
}

.ask-suggestions-title {
  color: #8b9a91;
  font-size: 13px;
}

.ask-suggestion-chip {
  border: 1px solid rgba(47, 133, 90, 0.28);
  border-radius: 999px;
  background: #f4f8f5;
  color: #2a7f53;
  font-size: 13px;
  padding: 4px 12px;
  cursor: pointer;
  transition: background 0.2s ease, transform 0.2s ease;
}

.ask-suggestion-chip:hover {
  background: #e8f5ee;
  transform: translateY(-1px);
}

.ask-assistant-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.ask-assistant-text strong {
  font-size: var(--font-size-base, 16px);
  color: var(--ink-700, #35473d);
}

.ask-assistant-text span {
  font-size: var(--font-size-xs, 13px);
  color: var(--ink-500, #78897f);
}
/* 第 450 批：低置信提示条 */
.low-confidence-note {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin: 8px 0 0;
  padding: 8px 10px;
  border-radius: 8px;
  background: #fff7e6;
  border: 1px solid #ffe0a3;
  color: #8a5a00;
  font-size: 13px;
}


/* ---------- 识别结果：结论头 + 两栏（第 586 批） ---------- */
.result-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding: 14px 16px;
  margin-bottom: 10px;
  border: 1px solid var(--brand-100);
  border-left: 3px solid var(--brand-600);
  border-radius: var(--radius);
  background: linear-gradient(150deg, #ffffff, #f1f9f4);
}

.result-head-label {
  display: block;
  margin-bottom: 2px;
  font-size: 0.75rem;
  letter-spacing: 0.04em;
  color: var(--ink-500);
}

.detect-disease-name {
  margin: 0;
  font-size: 1.5rem;
  font-weight: 700;
  color: var(--brand-800);
  line-height: 1.25;
}

.result-sections {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 18px;
  margin: 14px 0 8px;
}

@media (min-width: 992px) {
  .result-sections {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr);
  }
}

.result-section-title {
  display: flex;
  align-items: center;
  gap: 6px;
  padding-bottom: 6px;
  margin-bottom: 10px;
  border-bottom: 1px solid var(--border);
  font-size: 1rem;
  color: var(--brand-700);
}

.result-section p,
.result-section div {
  margin: 0;
  line-height: 1.75;
  color: var(--ink-700);
}


.consistency-alert {
  margin-bottom: 16px;
}

.consistency-desc {
  line-height: 1.7;
}
</style>