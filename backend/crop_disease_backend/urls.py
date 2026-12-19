"""项目根路由：把 /api/ 下的接口按业务模块拼到各 `views_*` 上。

⚠️ 这里的**书写顺序参与匹配**：`users/check-username/`、`pests/recent/`、
   `detection-history/export-excel/` 这类固定路径必须排在带转换器的动态路径之前，
   否则会被当成 `user_id`/`pk` 去匹配（int 转换失败 → 404，而不会落到下一条）。
⚠️ 视图类统一在 `django.setup()` 之后延迟导入，别把 import 提前到文件开头。
"""
import os
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

# 将项目根目录添加到 Python 路径
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# 设置 Django 环境
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'crop_disease_backend.settings')

import django
django.setup()

from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from rest_framework.routers import DefaultRouter
from django.views.static import serve as media_serve
from api.views_media import MediaView  # 第 257 批：媒体访问控制
from django.contrib.staticfiles.views import serve as static_serve
# OpenAPI 3 文档（drf-spectacular）：schema 视图 + Swagger UI 视图
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAdminUser
from api.authentication import DeviceTokenAuthentication

# 动态导入视图
import importlib

def import_view(module_path, class_name):
    """按名字取视图类；模块名/类名写错会在 **URLconf 加载阶段**直接抛错，不会拖到请求时才 404。"""
    module = importlib.import_module(module_path)
    return getattr(module, class_name)

# 导入视图
RegisterView = import_view('api.views', 'RegisterView')
CaptchaView = import_view('api.views', 'CaptchaView')  # 第 233 批：注册图片验证码
LoginView = import_view('api.views', 'LoginView')
CheckAuthView = import_view('api.views', 'CheckAuthView')
# 第 439 批：游客试用（开身份 / 查额度）。懒加载与其他视图一致。
GuestSessionView = import_view('api.views_guest', 'GuestSessionView')
GuestQuotaView = import_view('api.views_guest', 'GuestQuotaView')
LogoutView = import_view('api.views', 'LogoutView')
PestEncyclopediaViewSet = import_view('api.views', 'PestEncyclopediaViewSet')
PestDetailView = import_view('api.views', 'PestDetailView')
DetectView = import_view('api.views', 'DetectView')
PreventionDataView = import_view('api.views', 'PreventionDataView')
DetectionHistoryView = import_view('api.views', 'DetectionHistoryView')
DetectionHistoryDetailView = import_view('api.views', 'DetectionHistoryDetailView')
DetectionHistoryClearView = import_view('api.views', 'DetectionHistoryClearView')
ImageUploadView = import_view('api.views', 'ImageUploadView')
FeedbackView = import_view('api.views', 'FeedbackView')
StatisticsView = import_view('api.views', 'StatisticsView')
PestTypesView = import_view('api.views', 'PestTypesView')

# 从其他模块导入视图
UserProfileView = import_view('api.views_user', 'UserProfileView')
UserStatsView = import_view('api.views_user', 'UserStatsView')
UserPostsView = import_view('api.views_user', 'UserPostsView')
UserListView = import_view('api.views_user', 'UserListView')
# 第 76 批：管理端用户管理（用户管理页此前完全缺失）
AdminUserListView = import_view('api.views_user', 'AdminUserListView')
AdminUserExportView = import_view('api.views_user', 'AdminUserExportView')
AdminUserRevokeTokensView = import_view('api.views_user', 'AdminUserRevokeTokensView')
AdminUserCancelDeletionView = import_view('api.views_user', 'AdminUserCancelDeletionView')
AdminUserPurgeDeletionView = import_view('api.views_user', 'AdminUserPurgeDeletionView')
AdminUserAdminNoteView = import_view('api.views_user', 'AdminUserAdminNoteView')
AdminUserPointsAdjustView = import_view('api.views_user', 'AdminUserPointsAdjustView')
AdminUserNotifyView = import_view('api.views_user', 'AdminUserNotifyView')
AdminUserDetailView = import_view('api.views_user', 'AdminUserDetailView')
AdminUserActivityView = import_view('api.views_user', 'AdminUserActivityView')
AdminUserActivityExportView = import_view('api.views_user', 'AdminUserActivityExportView')
# 第 120 批：管理员给用户签发一次性密码重置链接
AdminUserResetLinkView = import_view('api.views_user', 'AdminUserResetLinkView')
# 第 127 批：调整角色（仅超级管理员，且只能在 信息编辑员 ↔ 普通用户 之间调）
AdminUserRoleView = import_view('api.views_user', 'AdminUserRoleView')
# 第 131 批：开通编辑员账号（仅超管；无可用密码 + 一次性设置密码链接）
AdminUserCreateEditorView = import_view('api.views_user', 'AdminUserCreateEditorView')
# 第 137 批：停用 / 恢复账号（补上"有「已禁用」筛选却没有停用入口"的缺口）
AdminUserStatusView = import_view('api.views_user', 'AdminUserStatusView')
# 第 146 批：管理操作日志（只读，仅全权管理员）
AdminAuditLogListView = import_view('api.views_audit', 'AdminAuditLogListView')
AdminAuditLogExportView = import_view('api.views_audit', 'AdminAuditLogExportView')
AdminAuditLogActionsView = import_view('api.views_audit', 'AdminAuditLogActionsView')
# 第 157 批：系统健康（复用 check_env 的检查，仅全权管理员）
AdminHealthView = import_view('api.views_system_health', 'AdminHealthView')
# 第 448 批：数据一致性对账 + 定时任务状态（都只读，仅全权管理员）
AdminConsistencyView = import_view('api.views_consistency', 'AdminConsistencyView')
AdminTodoView = import_view('api.views_todo', 'AdminTodoView')
PublicStatsView = import_view('api.views_public_stats', 'PublicStatsView')
AdminGlobalSearchView = import_view('api.views_search', 'AdminGlobalSearchView')
AdminTaskStatusView = import_view('api.views_consistency', 'AdminTaskStatusView')
# 第 450 批：识别置信度阈值（管理端在线调整 + 审计）
AdminThresholdView = import_view('api.views_thresholds', 'AdminThresholdView')
# 第 452 批：识别质量指标（未收录率 / 低置信率 / 纠错率，按周）
AdminQualityMetricsView = import_view('api.views_quality', 'AdminQualityMetricsView')
# 第 179 批：权限矩阵（给"开通编辑员"对话框用，与自查命令同一份数据）
AdminRoleMatrixView = import_view('api.views_role_matrix', 'AdminRoleMatrixView')
AdminMyPermissionsView = import_view('api.views_role_matrix', 'AdminMyPermissionsView')
# 第 149 批：控制台的评论管理（全局列表 + 软删/硬删/批量软删）
AdminCommentListView = import_view('api.views_comments_admin', 'AdminCommentListView')
AdminCommentSoftDeleteView = import_view('api.views_comments_admin', 'AdminCommentSoftDeleteView')
AdminCommentRestoreView = import_view('api.views_comments_admin', 'AdminCommentRestoreView')
AdminCommentHardDeleteView = import_view('api.views_comments_admin', 'AdminCommentHardDeleteView')
AdminCommentBulkDeleteView = import_view('api.views_comments_admin', 'AdminCommentBulkDeleteView')
# 第 172 批：控制台「识别记录」（跨用户看识别历史；删除仅全权管理员）
AdminDetectionListView = import_view('api.views_detections_admin', 'AdminDetectionListView')
AdminAuthEventListView = import_view('api.views_auth_events', 'AdminAuthEventListView')
AdminAuthEventExportView = import_view('api.views_auth_events', 'AdminAuthEventExportView')
AdminDetectionDeleteView = import_view('api.views_detections_admin', 'AdminDetectionDeleteView')
# 第 471 批：把识别记录标注成训练样本（badcase 回流入口）
AdminDetectionLabelView = import_view('api.views_detections_admin', 'AdminDetectionLabelView')
# 第 482 批：批量标注训练样本
AdminDetectionLabelBatchView = import_view(
    'api.views_detections_admin', 'AdminDetectionLabelBatchView')
UserCommentsView = import_view('api.views_user', 'UserCommentsView')  # 第 25 批：用户的评论列表
# 第 23 批：用户资料完善（真实头像 + 修改密码）
UserAvatarView = import_view('api.views_user', 'UserAvatarView')
UserPasswordChangeView = import_view('api.views_user', 'UserPasswordChangeView')
# 第 95 批：自助注销账号
AccountDeleteView = import_view('api.views_user', 'AccountDeleteView')
# 第 101 批：冷静期内取消注销
AccountCancelDeletionView = import_view('api.views_user', 'AccountCancelDeletionView')
# 第 35 批：账号安全（用户名实时校验 / 找回密码）
UsernameAvailabilityView = import_view('api.views_user', 'UsernameAvailabilityView')
SiteConfigView = import_view('api.views_user', 'SiteConfigView')  # 第 38 批
SensitiveWordViewSet = import_view('api.views_sensitive', 'SensitiveWordViewSet')  # 第 38 批
AdminDashboardView = import_view('api.views_dashboard', 'AdminDashboardView')  # 第 39 批：数据看板
# 第 403 批：行业动态数据看板（发布趋势 / 分类分布 / 阅读量 Top / 标签云）
AdminNewsStatsView = import_view('api.views_dashboard', 'AdminNewsStatsView')
# 第 91 批：识别纠错样本的闭环度量（攒了多少可训练样本 / 误判率下钻到病害）
AdminFeedbackDatasetStatsView = import_view(
    'api.views_dashboard', 'AdminFeedbackDatasetStatsView'
)
# 第 40 批：关注 / 粉丝
FollowToggleView = import_view('api.views_social', 'FollowToggleView')
FollowListView = import_view('api.views_social', 'FollowListView')
MyFollowingStatsView = import_view('api.views_social', 'MyFollowingStatsView')
FollowSuggestionView = import_view('api.views_social', 'FollowSuggestionView')
UserSearchView = import_view('api.views_social', 'UserSearchView')  # 第 112 批：发起私信时搜人
# 第 41 批：举报
ReportViewSet = import_view('api.views_report', 'ReportViewSet')
ReportHandleView = import_view('api.views_report', 'ReportHandleView')
# 第 42 批：私信 + 等级积分
ConversationListView = import_view('api.views_message', 'ConversationListView')
ConversationDetailView = import_view('api.views_message', 'ConversationDetailView')
MessageUnreadCountView = import_view('api.views_message', 'MessageUnreadCountView')
MyPointsView = import_view('api.views_points', 'MyPointsView')
MyPointLogsView = import_view('api.views_points', 'MyPointLogsView')
PointLevelsView = import_view('api.views_points', 'PointLevelsView')
# 第 44 批：病害批量导入
PestImportView = import_view('api.views_pest_import', 'PestImportView')
PestImportTemplateView = import_view('api.views_pest_import', 'PestImportTemplateView')
# 第 46 批：病害预警
AlertListView = import_view('api.views_alert', 'AlertListView')
AlertNotifyView = import_view('api.views_alert', 'AlertNotifyView')
# 第 47 批：种植日历
CalendarView = import_view('api.views_calendar', 'CalendarView')
CalendarCropOptionsView = import_view('api.views_calendar', 'CalendarCropOptionsView')
CalendarTaskListView = import_view('api.views_calendar', 'CalendarTaskListView')
TaskReminderListView = import_view('api.views_calendar', 'TaskReminderListView')
TaskReminderDetailView = import_view('api.views_calendar', 'TaskReminderDetailView')
CalendarTaskDetailView = import_view('api.views_calendar', 'CalendarTaskDetailView')
# 第 49 批：专家咨询
QuestionListView = import_view('api.views_expert', 'QuestionListView')
QuestionDetailView = import_view('api.views_expert', 'QuestionDetailView')
AnswerCreateView = import_view('api.views_expert', 'AnswerCreateView')
AnswerAcceptView = import_view('api.views_expert', 'AnswerAcceptView')
ExpertListView = import_view('api.views_expert', 'ExpertListView')
# 第 193 批：智能回答助手（语料 = 校准版知识库，见 docs/知识库入库方案.md）
AssistantAskView = import_view('api.views_assistant', 'AssistantAskView')
AssistantSuggestView = import_view('api.views_assistant', 'AssistantSuggestView')
# 第 195 批：流式版（SSE 逐字返回；GZip/代理缓冲的绕法见 views_assistant 的模块说明）
AssistantAskStreamView = import_view('api.views_assistant', 'AssistantAskStreamView')
# 第 196 批：反馈闭环（打分 / 转人工）
AssistantFeedbackView = import_view('api.views_assistant', 'AssistantFeedbackView')
AssistantEscalateView = import_view('api.views_assistant', 'AssistantEscalateView')
# 第 198 批：会话列表 / 详情 / 删除（独立问答页要用）
AssistantSessionListView = import_view('api.views_assistant_sessions', 'AssistantSessionListView')
AssistantSessionDetailView = import_view('api.views_assistant_sessions', 'AssistantSessionDetailView')
# 第 228 批：助手质量看板（管理端聚合接口，仅全权管理员）
AdminAssistantStatsView = import_view('api.views_assistant_admin', 'AdminAssistantStatsView')
# 第 458 批：助手问答明细（列表 + 单轮）
AdminAssistantTurnListView = import_view('api.views_assistant_admin', 'AdminAssistantTurnListView')
AdminAssistantTurnDetailView = import_view('api.views_assistant_admin', 'AdminAssistantTurnDetailView')
AdminAssistantTurnFeedbackView = import_view('api.views_assistant_admin', 'AdminAssistantTurnFeedbackView')  # 第 460 批
# 系统助手（管理端运维侧）：工具调用 + 降级，仅全权管理员
OpsAssistantAskView = import_view('api.views_assistant_ops', 'OpsAssistantAskView')
OpsAssistantAskStreamView = import_view('api.views_assistant_ops', 'OpsAssistantAskStreamView')
OpsAssistantStatsView = import_view('api.views_assistant_ops', 'OpsAssistantStatsView')
# 第 635 批：回答后的"下一步"点击观测（只读页面导流 → 只记点击）
OpsAssistantLinkClickView = import_view('api.views_assistant_ops', 'OpsAssistantLinkClickView')
# 第 477 批：可逆写的撤销
OpsUndoView = import_view('api.views_assistant_ops', 'OpsUndoView')
# 第 425 批：待确认写的确认/取消（token 一次性，不经过模型）
OpsAssistantConfirmView = import_view('api.views_assistant_ops', 'OpsAssistantConfirmView')
# 第 428 批：我自己还开着的待确认（刷新页面后靠它把队列找回来）
OpsAssistantPendingView = import_view('api.views_assistant_ops', 'OpsAssistantPendingView')

# 第 50 批：离线资料包
PestOfflinePackView = import_view('api.views_offline', 'PestOfflinePackView')
RosDetectionView = import_view('api.views_ros', 'RosDetectionView')
PublicModelVersionView = import_view('api.views_ros', 'PublicModelVersionView')
MetricsView = import_view('api.views_metrics', 'MetricsView')
AdminModelVersionListView = import_view('api.views_model_version', 'AdminModelVersionListView')
AdminModelVersionActivateView = import_view(
    'api.views_model_version', 'AdminModelVersionActivateView')
RosPestListView = import_view('api.views_ros', 'RosPestListView')
PasswordResetRequestView = import_view('api.views_user', 'PasswordResetRequestView')
PasswordResetConfirmView = import_view('api.views_user', 'PasswordResetConfirmView')
# 第 37 批：通知与公告
NotificationViewSet = import_view('api.views_notify', 'NotificationViewSet')
AnnouncementViewSet = import_view('api.views_notify', 'AnnouncementViewSet')
AnnouncementLatestView = import_view('api.views_notify', 'AnnouncementLatestView')

NewsViewSet = import_view('api.news_views', 'NewsViewSet')
# 第 402 批：行业动态订阅（"我的订阅"；P2-11）
NewsSubscriptionViewSet = import_view('api.views_news_subscription', 'NewsSubscriptionViewSet')

# 论坛相关视图
ForumBoardViewSet = import_view('api.views_forum', 'ForumBoardViewSet')
PostViewSet = import_view('api.views_forum', 'PostViewSet')
CommentViewSet = import_view('api.views_forum', 'CommentViewSet')
LikeViewSet = import_view('api.views_forum', 'LikeViewSet')
# 第 94 批：健康检查（匿名可访问，探针用）
HealthView = import_view('api.views_health', 'HealthView')

#: 文档视图的认证类（**只作用于下面两个文档视图**，不写进全局 REST_FRAMEWORK）：
#:   · SessionAuthentication —— 管理员在 /admin/ 登录后，浏览器直接打开 /api/docs/
#:     才能看到页面（本项目全局只认 Token，不加这条的话浏览器里永远是 403）；
#:   · DeviceToken / Token —— 允许用 `Authorization: Token xxx`（curl / 脚本）拉 schema。
#: ⚠️ 不要把它加到 REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']：第 19 批已论证
#:    全局 SessionAuthentication 会造成“界面显示 A、服务端按 B 执行”的身份错位。
_DOC_AUTHENTICATION_CLASSES = [
    SessionAuthentication,
    DeviceTokenAuthentication,
    TokenAuthentication,
]

# 创建主路由器
router = DefaultRouter(trailing_slash=True)  # 确保使用斜杠结尾
# 注册NewsViewSet
router.register(r'news', NewsViewSet, basename='news')
# 第 402 批：行业动态订阅。路径是 news-subscriptions，不会被 news/{pk} 详情路由吞掉
#（DRF 的 list 路由 ^news/$ 与 ^news-subscriptions/$ 前缀不同，互不冲突）。
router.register(r'news-subscriptions', NewsSubscriptionViewSet, basename='news-subscription')

# 创建论坛子应用路由器
forum_router = DefaultRouter()
forum_router.register(r'boards', ForumBoardViewSet, basename='forum-board')
forum_router.register(r'posts', PostViewSet, basename='post')
forum_router.register(r'likes', LikeViewSet, basename='like')

# 嵌套路由 - 帖子的评论
posts_router = DefaultRouter()
posts_router.register(r'comments', CommentViewSet, basename='post-comment')

# API URL 配置
api_urlpatterns = [
    # 包含news路由
    path('', include(router.urls)),

    # 健康检查（第 94 批）：**匿名可访问**，负载均衡/监控探针用。
    #   /api/health/             轻量（进程 + 数据库 + 缓存）
    #   /api/health/?deep=true   额外查迁移状态与模型文件
    # 放在最前面：探针不该被任何鉴权/路由细节影响。
    path('health/', HealthView.as_view(), name='health'),
    
    # 反馈相关
    path('feedback/', FeedbackView.as_view({'get': 'list', 'post': 'create'}), name='feedback-list'),
    # 第 100 批：批量流转处理状态（仅管理员）。
    # ⚠️ 同 `reply` 一样，FeedbackView 是**显式 as_view 映射**注册的，
    #    `@action` 不会自动生成路由 —— 必须在这里手写一条，否则 404。
    path('feedback/bulk-status/', FeedbackView.as_view({'post': 'bulk_status'}),
         name='feedback-bulk-status'),
    # 第 138 批：批量删除（**仅全权管理员** —— 不可逆操作，不给内容编辑员）。
    # 同 bulk-status：FeedbackView 是显式 as_view 映射，`@action` 不会自动生成路由。
    path('feedback/bulk-delete/', FeedbackView.as_view({'post': 'bulk_delete'}),
         name='feedback-bulk-delete'),
    path('feedback/<int:pk>/', FeedbackView.as_view({'get': 'retrieve', 'put': 'update', 'delete': 'destroy'}), name='feedback-detail'),
    # 第 27 批：管理端回复 / 流转处理状态。
    # ⚠️ FeedbackView 是用 as_view({...}) **显式映射**注册的（不是 router.register），
    # 所以 @action 装饰器不会自动生成路由，必须在这里手写一条，否则 /reply/ 会 404。
    path('feedback/<int:pk>/reply/', FeedbackView.as_view({'post': 'reply'}), name='feedback-reply'),
    #: ⚠️ 第 224 批：同样**必须手写**（`@action` 不会自动生成路由，上面两处注释已提醒过）。
    #: 第 225 批（P2-8）：按当前筛选导出 CSV。同样是**手写**路由。
    path('feedback/training-export/', FeedbackView.as_view({'get': 'training_export'}),
    name='feedback-training-export'),
path('feedback/export-csv/', FeedbackView.as_view({'get': 'export_csv'}),
         name='feedback-export-csv'),
    #: 统计：四张卡改成一次请求，并且跟随当前筛选。
    path('feedback/stats/', FeedbackView.as_view({'get': 'stats'}), name='feedback-stats'),
    #: 样本确认（识别纠错的"待确认/已确认/已排除"）—— 改前只能进 Django 原生 admin 勾选。
    path('feedback/<int:pk>/verify-sample/', FeedbackView.as_view({'post': 'verify_sample'}),
         name='feedback-verify-sample'),
    path('feedback/bulk-verify-samples/', FeedbackView.as_view({'post': 'bulk_verify_samples'}),
         name='feedback-bulk-verify-samples'),
    
    # 认证相关
    # 第 233 批：注册要过人机校验。先匿名拿一张验证码（独立限流），
    # 注册时带上 captcha_id + captcha_code（一次性、5 分钟有效，见 api/captcha.py）
    path('captcha/', CaptchaView.as_view(), name='captcha'),
    path('register/', RegisterView.as_view(), name='register'),
    path('login/', LoginView.as_view(), name='login'),
    # 第 439 批：游客试用。session 会**建账号**，所以单独限流（scope=guest_session）；
    # quota 是只读，登录用户也能查（返回 unlimited）。
    path('guest/session/', GuestSessionView.as_view(), name='guest-session'),
    path('guest/quota/', GuestQuotaView.as_view(), name='guest-quota'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('check-auth/', CheckAuthView.as_view(), name='check-auth'),
    # 第 91 批（安全）：这里原本还挂着 DRF 自带的
    #     path('token-auth/', obtain_auth_token, name='api_token_auth')
    # 它与 /api/login/ 功能重叠（返回同一张 Token），但**完全绕过登录防护**：
    #   · DRF 的 ObtainAuthToken 源码里 `throttle_classes = ()` —— 不限流；
    #   · 失败计数与账号锁定只写在 LoginView.post 里 —— 它也不走。
    # 于是"5 次失败锁 15 分钟 + 10/min 限流"形同虚设：改打这个端点就能无限撞库。
    # 全仓（桌面端 frontend/、移动端 mobile/）均无任何调用（grep `token-auth` 只命中本文件），
    # 所以直接摘掉路由 —— 现在访问它返回 404，与"从未存在"一致。
    # 将来若确实需要 Token 认证入口，请复用 /api/login/，不要把这一行加回来。

    # 账号安全（第 35 批）
    # 说明：`users/check-username/` 必须放在 `users/<int:user_id>/` **之前**，
    # 否则 "check-username" 会被当成 user_id 去匹配（那是 int 转换器，匹配不上会 404）。
    path('users/check-username/', UsernameAvailabilityView.as_view(), name='username-availability'),
    # 第 95 批：注销自己的账号（同样必须在 users/<int:user_id>/ 之前 ——
    # "me" 不是 int，虽然匹配不上会落到下面的 int 规则、但保持同一约定更安全）
    path('users/me/delete/', AccountDeleteView.as_view(), name='account-delete'),
    # 第 101 批：冷静期内取消注销。**允许匿名**（账号已停用、登不上，靠用户名+密码认身份），
    # 详见 AccountCancelDeletionView 的说明。
    path('users/me/cancel-deletion/', AccountCancelDeletionView.as_view(),
         name='account-cancel-deletion'),
    # 关注 / 粉丝（第 40 批）
    path('users/me/following/', FollowListView.as_view(), {'direction': 'following'}, name='my-following'),
    path('users/me/follow-stats/', MyFollowingStatsView.as_view(), name='my-follow-stats'),
    path('users/follow-suggestions/', FollowSuggestionView.as_view(), name='follow-suggestions'),
    # 第 112 批：按用户名搜索用户 —— 给"发起新私信"用。
    # 必须放在 `users/<int:user_id>/` **之前**（同 check-username 那条的理由：
    # "search" 不是 int，匹配不上 int 规则会 404）。
    path('users/search/', UserSearchView.as_view(), name='user-search'),
    path('site-config/', SiteConfigView.as_view(), name='site-config'),  # 第 38 批：发帖审核开关

    # 敏感词词库（第 38 批，仅管理员）
    path('sensitive-words/', SensitiveWordViewSet.as_view({
        'get': 'list', 'post': 'create',
    }), name='sensitive-word-list'),
    path('sensitive-words/<int:pk>/', SensitiveWordViewSet.as_view({
        'delete': 'destroy', 'patch': 'partial_update',
    }), name='sensitive-word-detail'),
    path('password-reset/', PasswordResetRequestView.as_view(), name='password-reset-request'),
    path('password-reset/confirm/', PasswordResetConfirmView.as_view(), name='password-reset-confirm'),

    # 通知与公告（第 37 批）
    path('notifications/', NotificationViewSet.as_view({'get': 'list'}), name='notification-list'),
    path('notifications/unread-count/', NotificationViewSet.as_view({'get': 'unread_count'}),
         name='notification-unread-count'),
    path('notifications/read-all/', NotificationViewSet.as_view({'post': 'read_all'}),
         name='notification-read-all'),
    path('notifications/<int:pk>/read/', NotificationViewSet.as_view({'post': 'read'}),
         name='notification-read'),
    path('notifications/<int:pk>/', NotificationViewSet.as_view({'delete': 'destroy'}),
         name='notification-detail'),
    # 注意：latest 必须在 <int:pk>/ 之前（这里用 int 转换器，顺序其实无所谓，但保持一致更安全）
    path('announcements/latest/', AnnouncementLatestView.as_view(), name='announcement-latest'),
    path('announcements/', AnnouncementViewSet.as_view({
        'get': 'list', 'post': 'create',
    }), name='announcement-list'),
    path('announcements/<int:pk>/', AnnouncementViewSet.as_view({
        'get': 'retrieve', 'patch': 'partial_update', 'delete': 'destroy',
    }), name='announcement-detail'),

    # 病害百科
    # 第 527 批：ROS 2（机器人）接入 —— 识别结果回传入库 + 词条表拉取
    # 注意顺序：放在 pests/<str:english_identifier>/ 之前，且与 pests/ 无前缀冲突
    # 第 528 批：当前线上模型版本（公开只读）
    path('model-version/', PublicModelVersionView.as_view(), name='model-version'),
    # 第 532 批：模型版本管理（列表 / 切换线上版本）
    path('admin/model-versions/', AdminModelVersionListView.as_view(),
         name='admin-model-version-list'),
    path('admin/model-versions/<int:pk>/activate/', AdminModelVersionActivateView.as_view(),
         name='admin-model-version-activate'),
    # 第 529 批：Prometheus 指标（轻量可观测性，默认匿名可读）
    path('metrics', MetricsView.as_view(), name='metrics'),
    path('ros/detection/', RosDetectionView.as_view(), name='ros-detection'),
    path('ros/pests/', RosPestListView.as_view(), name='ros-pests'),
    path('pests/', PestEncyclopediaViewSet.as_view({'get': 'list', 'post': 'create'}), name='pest-list'),
    # 最近添加的病害：必须放在 pests/<str:english_identifier>/ 之前，否则会被当作标识符匹配
    # 热门病害排行（第 515 批）：按全站识别记录实时统计，必须排在
    # pests/<str:english_identifier>/ 之前，否则会被当作标识符匹配
    path('pests/hot/', PestEncyclopediaViewSet.as_view({'get': 'hot'}), name='hot-pests'),
    path('pests/recent/', PestEncyclopediaViewSet.as_view({'get': 'recent'}), name='recent-pests'),

    # 病害批量导入（第 44 批）—— 同样必须在 pests/<str:english_identifier>/ 之前
    path('pests/import-template/', PestImportTemplateView.as_view(), name='pest-import-template'),
    path('pests/import/', PestImportView.as_view(), name='pest-import'),
    # 第 50 批：离线资料包（断网时可查阅百科）
    path('pests/offline-pack/', PestOfflinePackView.as_view(), name='pest-offline-pack'),
    # 按主键查看 / 修改 / 删除（读取公开，写入仅管理员）—— 同样必须放在标识符路由之前
    path('pests/<int:pk>/', PestEncyclopediaViewSet.as_view({
        'get': 'retrieve',
        'put': 'update',
        'patch': 'partial_update',
        'delete': 'destroy',
    }), name='pest-detail-by-id'),
    path('pests/<str:english_identifier>/', PestDetailView.as_view(), name='pest-detail'),
    
    # 检测相关
    path('detect/', DetectView.as_view(), name='detect'),
    path('preventions/', PreventionDataView.as_view(), name='preventions-data'),
    path('pest-types/', PestTypesView.as_view(), name='pest-types'),
    
    # 检测历史
    path('detection-history/', DetectionHistoryView.as_view(), name='detection-history-list'),
    # 第 43 批：导出 Excel（必须放在 <int:pk>/ 之前，否则会被当成 pk 匹配）
    path('detection-history/export-excel/', DetectionHistoryView.as_view(http_method_names=['get']),
         name='detection-history-export-excel'),
    # 清空记录：必须放在 <int:pk> 之前（clear-all 不是整数，放在前面更直观）
    path('detection-history/clear-all/', DetectionHistoryClearView.as_view(), name='detection-history-clear-all'),
    path('detection-history/<int:pk>/', DetectionHistoryDetailView.as_view(), name='detection-history-detail'),

    # 通用图片上传（论坛发帖/编辑器插图）
    path('upload/image/', ImageUploadView.as_view(), name='image-upload'),
    
    # 统计
    path('statistics/', StatisticsView.as_view(), name='statistics'),
    
    # 用户相关
    path('users/', UserListView.as_view(), name='user-list'),
    path('users/<int:user_id>/', UserProfileView.as_view(), name='user-profile'),
    path('users/<int:user_id>/stats/', UserStatsView.as_view(), name='user-stats'),
    path('users/me/posts/', UserPostsView.as_view(), name='user-posts'),
    # 第 25 批：某个用户发表的评论（资料页「评论」标签，带"发在哪个帖子/版块"）
    path('users/<int:user_id>/comments/', UserCommentsView.as_view(), name='user-comments'),
    # 第 23 批：头像上传/删除、修改密码（注意要放在 users/<int:user_id>/ 之后，
    # 且路径段不与上面冲突）
    path('users/<int:user_id>/avatar/', UserAvatarView.as_view(), name='user-avatar'),
    path('users/<int:user_id>/password/', UserPasswordChangeView.as_view(), name='user-password-change'),
    # 第 40 批：关注 / 粉丝（放在 users/<int:user_id>/ 之后，路径段不冲突）
    path('users/<int:user_id>/follow/', FollowToggleView.as_view(), name='user-follow'),
    path('users/<int:user_id>/followers/', FollowListView.as_view(), {'direction': 'followers'},
         name='user-followers'),
    path('users/<int:user_id>/following/', FollowListView.as_view(), {'direction': 'following'},
         name='user-following'),
    
    # 论坛相关
    path('forums/', include(forum_router.urls)),
    # ⚠️ 第 100 批踩到的坑：`bulk-review` 是 `PostViewSet` 的 `detail=False` 动作，
    # router 把它注册在 **`forums/posts/bulk-review/`**（forum_router 里）。
    # 但下面那行嵌套路由 `forums/posts/<int:post_pk>/` 用的是 posts_router，
    # 它**只注册了 comments** —— `forums/posts/bulk-review/` 会先被它匹配掉，
    # 然后因为该 router 下没有 bulk-review 这个子路径而返回 **405「方法 POST 不被允许」**
    # （实测：`resolve()` 明明指向 PostViewSet，请求却是 405）。
    # 修法与下面 `hot/` 一致：**显式列在嵌套 include 之前**。
    path('forums/posts/bulk-review/', PostViewSet.as_view({'post': 'bulk_review'}),
         name='post-bulk-review'),
    path('forums/posts/<int:post_pk>/', include(posts_router.urls)),
    # ⚠️ 第 213 批：这里原来还有一行
    #     `path('forums/posts/hot/', PostViewSet.as_view({'get': 'hot_posts'}), name='hot-posts')`
    #     —— **它永远不会执行，而且本身是坏的**：`PostViewSet` 里只有 `hot()`，
    #     没有 `hot_posts()`（`hot_posts` 只是 `hot()` 内部的局部变量名）。
    #     之所以没炸过，是因为 `resolve('/api/forums/posts/hot/')` 命中的是
    #     上面 `include(forum_router.urls)` 注册的 `post-hot`（即 `hot()`），
    #     这一行排在它后面，永远轮不到。**一旦有人调整匹配顺序，它就是 500。**
    #
    #     所以这里**故意不再注册**：`hot` 是 router 的 `@action`，
    #     `forums/posts/hot/` 由 router 自己提供（实测 200，limit=5 → 返回 5 条）。
    #     ⚠️ 与上面 `bulk-review` 的区别：`bulk-review` **必须**显式注册，
    #     因为它会被下一行嵌套 `posts_router`（只注册了 comments）抢掉匹配 → 405；
    #     而 `hot/` 不在 `posts_router` 的子路径里，嵌套 include 抢不到它。
    #     两处长得像、结论相反 —— 改动前先 `resolve()` 看一眼，别靠类比。

    # 管理员数据看板（第 39 批）
    path('admin/dashboard/', AdminDashboardView.as_view(), name='admin-dashboard'),
    # 第 403 批：行业动态数据看板（P2-12；CONTENT 能力可看，信息编辑员亦可）
    path('admin/news-stats/', AdminNewsStatsView.as_view(), name='admin-news-stats'),
    # 第 91 批：识别纠错样本统计（攒了多少可用样本 / 哪类病害总被认错）
    path('admin/dataset-stats/', AdminFeedbackDatasetStatsView.as_view(), name='admin-dataset-stats'),

    # 管理端用户管理（第 76 批，仅管理员）
    path('admin/users/', AdminUserListView.as_view(), name='admin-user-list'),
    # 第 100 批：批量删除用户。**必须放在 `<int:user_id>/` 之前**（约定同其它路由）：
    # 虽然 "bulk-delete" 不是 int、匹配不上那条规则，但顺序一致更不容易出错。
    # 处理函数在 AdminUserListView.post 里按路径分流（见那里的说明）。
    path('admin/users/bulk-delete/', AdminUserListView.as_view(), name='admin-user-bulk-delete'),
    # 第 131 批：开通编辑员账号（仅超管；账号无可用密码，返回一次性设置密码链接）。
    # ⚠️ 必须放在 `<int:user_id>/` 之前 —— 虽然 "create-editor" 不是 int、匹配不上，
    #    但顺序一致更不容易出错（同 bulk-delete 的约定）。
    # 第 149 批：控制台的评论管理
    # ⚠️ `bulk-delete/` 必须放在 `<int:pk>/` 之前 —— 否则 'bulk-delete' 会被
    #    当成 pk 去匹配（int 转换失败 → 404，而不是走批量那条）。
    path('admin/comments/', AdminCommentListView.as_view(), name='admin-comments'),
    path('admin/comments/bulk-delete/', AdminCommentBulkDeleteView.as_view(),
         name='admin-comments-bulk-delete'),
    path('admin/comments/<int:pk>/restore/',
         AdminCommentRestoreView.as_view(), name='admin-comment-restore'),
    path('admin/comments/<int:pk>/soft-delete/',
         AdminCommentSoftDeleteView.as_view(), name='admin-comment-soft-delete'),
    path('admin/comments/<int:pk>/', AdminCommentHardDeleteView.as_view(),
         name='admin-comment-hard-delete'),
    # 第 146 批：管理操作日志（只读，仅全权管理员）
    # 第 157 批：系统健康（与操作日志同档：会暴露部署细节，仅全权管理员）
    path('admin/health/', AdminHealthView.as_view(), name='admin-health'),
    path('admin/consistency/', AdminConsistencyView.as_view(), name='admin-consistency'),
    path('public/stats/', PublicStatsView.as_view(), name='public-stats'),
    path('admin/todo/', AdminTodoView.as_view(), name='admin-todo'),
    path('admin/search/', AdminGlobalSearchView.as_view(), name='admin-search'),
    path('admin/task-status/', AdminTaskStatusView.as_view(), name='admin-task-status'),
    path('admin/thresholds/', AdminThresholdView.as_view(), name='admin-thresholds'),
    path('admin/quality-metrics/', AdminQualityMetricsView.as_view(), name='admin-quality-metrics'),
    path('admin/role-matrix/', AdminRoleMatrixView.as_view(), name='admin-role-matrix'),
    path('admin/my-permissions/', AdminMyPermissionsView.as_view(),
         name='admin-my-permissions'),
    # 第 172 批：控制台「识别记录」—— 跨用户看识别历史（USER_ADMIN 能力；
    # 删除不可逆，仅全权管理员）。注意路径与农户端的 `history/` 不是一回事：
    # 那边只看自己的记录。
    path('admin/detections/', AdminDetectionListView.as_view(), name='admin-detections'),
    # 第 509 批：认证事件（注册 / 登录 / 锁定）—— 安全评估要求的"留存措施"
    path('admin/auth-events/', AdminAuthEventListView.as_view(), name='admin-auth-events'),
    path('admin/auth-events/export/', AdminAuthEventExportView.as_view(), name='admin-auth-events-export'),
    path('admin/detections/label-batch/', AdminDetectionLabelBatchView.as_view(),
         name='admin-detection-label-batch'),
    path('admin/detections/<int:pk>/label/', AdminDetectionLabelView.as_view(),
         name='admin-detection-label'),
    path('admin/detections/<int:pk>/', AdminDetectionDeleteView.as_view(),
         name='admin-detection-delete'),
    path('admin/audit-logs/', AdminAuditLogListView.as_view(), name='admin-audit-logs'),
    path('admin/audit-logs/export/', AdminAuditLogExportView.as_view(),
         name='admin-audit-logs-export'),
    path('admin/audit-logs/actions/', AdminAuditLogActionsView.as_view(),
         name='admin-audit-log-actions'),
    path('admin/users/create-editor/', AdminUserCreateEditorView.as_view(),
         name='admin-user-create-editor'),
    # 第 120 批：给某个用户签发一次性密码重置链接（管理员）。
    # 解决"账号没绑邮箱 → 自助找回密码静默失败 → 管理员忘了密码无路可走"。
    path('admin/users/<int:user_id>/reset-link/', AdminUserResetLinkView.as_view(),
         name='admin-user-reset-link'),
    # 第 127 批：调整角色（仅超级管理员，且只能在 信息编辑员 ↔ 普通用户 之间调）
    path('admin/users/<int:user_id>/role/', AdminUserRoleView.as_view(), name='admin-user-role'),
    # 第 137 批：停用 / 恢复账号。权限与删除一致（USER_ADMIN + 不能停用自己 /
    # 权限不低于自己的人）；停用时会作废对方的 token，恢复后需重新登录。
    path('admin/users/<int:user_id>/status/', AdminUserStatusView.as_view(),
         name='admin-user-status'),
    # 第 517 批：用户活动聚合（登录/识别/反馈的时间线），必须排在 `<int:user_id>/` 之前
    path('admin/users/<int:user_id>/activity/', AdminUserActivityView.as_view(),
         name='admin-user-activity'),
    path('admin/users/<int:user_id>/activity/export/', AdminUserActivityExportView.as_view(),
         name='admin-user-activity-export'),
    # 第 568 批：吊销全部凭证（不停号）+ 按当前筛选导出用户列表
    # ⚠️ 导出与 revoke-tokens 都必须在 `<int:user_id>/` 之前，否则会被当成 user_id
    path('admin/users/export/', AdminUserExportView.as_view(), name='admin-user-export'),
    path('admin/users/<int:user_id>/revoke-tokens/', AdminUserRevokeTokensView.as_view(),
         name='admin-user-revoke-tokens'),
    # 第 570 批：冷静期账号的两个管理动作（代取消 / 立即执行注销）
    path('admin/users/<int:user_id>/cancel-deletion/', AdminUserCancelDeletionView.as_view(),
         name='admin-user-cancel-deletion'),
    path('admin/users/<int:user_id>/purge-deletion/', AdminUserPurgeDeletionView.as_view(),
         name='admin-user-purge-deletion'),
    # 第 571 批：管理员备注/标签、积分调整、定向站内通知
    path('admin/users/<int:user_id>/admin-note/', AdminUserAdminNoteView.as_view(),
         name='admin-user-admin-note'),
    path('admin/users/<int:user_id>/points/', AdminUserPointsAdjustView.as_view(),
         name='admin-user-points'),
    path('admin/users/<int:user_id>/notify/', AdminUserNotifyView.as_view(),
         name='admin-user-notify'),
    path('admin/users/<int:user_id>/', AdminUserDetailView.as_view(), name='admin-user-detail'),

    # 举报（第 41 批）
    path('reports/', ReportViewSet.as_view(), name='report-list'),
    path('reports/<int:pk>/handle/', ReportHandleView.as_view(), name='report-handle'),

    # 私信（第 42 批）
    path('messages/', ConversationListView.as_view(), name='conversation-list'),
    path('messages/unread-count/', MessageUnreadCountView.as_view(), name='message-unread-count'),
    path('messages/with/<int:user_id>/', ConversationDetailView.as_view(), name='conversation-detail'),

    # 等级与积分（第 42 批）
    path('points/levels/', PointLevelsView.as_view(), name='point-levels'),
    path('users/me/points/', MyPointsView.as_view(), name='my-points'),
    path('users/me/point-logs/', MyPointLogsView.as_view(), name='my-point-logs'),

    # 病害批量导入（第 44 批）—— 路由已上移到 pests/<str:english_identifier>/ 之前

    # 病害预警（第 46 批）
    path('alerts/', AlertListView.as_view(), name='alert-list'),
    path('alerts/notify/', AlertNotifyView.as_view(), name='alert-notify'),

    # 种植日历（第 47 批）
    path('calendar/', CalendarView.as_view(), name='calendar'),
    path('calendar/crops/', CalendarCropOptionsView.as_view(), name='calendar-crops'),
    path('calendar/tasks/', CalendarTaskListView.as_view(), name='calendar-task-list'),
    # 第 315 批：用户自己的农事提醒（与全局 CalendarTask 分开）
    path('calendar/reminders/', TaskReminderListView.as_view(), name='task-reminder-list'),
    path('calendar/reminders/<int:pk>/', TaskReminderDetailView.as_view(),
         name='task-reminder-detail'),
    path('calendar/tasks/<int:pk>/', CalendarTaskDetailView.as_view(), name='calendar-task-detail'),

    # 专家咨询（第 49 批）
    path('consult/questions/', QuestionListView.as_view(), name='consult-question-list'),
    path('consult/questions/<int:pk>/', QuestionDetailView.as_view(), name='consult-question-detail'),
    path('consult/questions/<int:pk>/answers/', AnswerCreateView.as_view(), name='consult-answer-create'),
    path('consult/answers/<int:pk>/accept/', AnswerAcceptView.as_view(), name='consult-answer-accept'),
    path('consult/experts/', ExpertListView.as_view(), name='consult-expert-list'),
    path('consult/experts/<int:user_id>/', ExpertListView.as_view(), name='consult-expert-detail'),

    # 智能回答助手（第 193 批）
    #   只有 ask 一个接口：会话与会话历史直接读 AssistantSession / AssistantMessage，
    #   不另开 REST 端点 —— 前端要用时再加，避免先建一堆没人调的路由。
    # 第 312 批：追问建议（独立接口，不走 SSE）
    path('assistant/suggestions/', AssistantSuggestView.as_view(),
         name='assistant-suggestions'),
    path('assistant/ask/', AssistantAskView.as_view(), name='assistant-ask'),
    # 流式版（第 195 批）：同一套参数与降级语义，只是逐字返回
    path('assistant/ask/stream/', AssistantAskStreamView.as_view(), name='assistant-ask-stream'),
    # 反馈闭环（第 196 批）
    path('assistant/messages/<int:pk>/feedback/', AssistantFeedbackView.as_view(),
         name='assistant-message-feedback'),
    path('assistant/sessions/<int:pk>/escalate/', AssistantEscalateView.as_view(),
         name='assistant-session-escalate'),
    # 问答历史（第 198 批）：列表倒序分页；详情取完整消息；DELETE 删除一次会话
    path('assistant/sessions/', AssistantSessionListView.as_view(), name='assistant-session-list'),
    path('assistant/sessions/<int:pk>/', AssistantSessionDetailView.as_view(),
         name='assistant-session-detail'),
    # 第 228 批：助手质量看板（管理端，仅全权管理员；只读聚合）
    path('admin/assistant/stats/', AdminAssistantStatsView.as_view(),
         name='admin-assistant-stats'),
    path('admin/assistant/turns/', AdminAssistantTurnListView.as_view(),
         name='admin-assistant-turns'),
    path('admin/assistant/turns/<int:turn_id>/', AdminAssistantTurnDetailView.as_view(),
         name='admin-assistant-turn-detail'),
    path('admin/assistant/turns/<int:turn_id>/feedback/',
         AdminAssistantTurnFeedbackView.as_view(),
         name='admin-assistant-turn-feedback'),
    # 系统助手（管理端运维侧）：问"现在什么状态 / 该跑什么命令"
    path('admin/assistant/ops/ask/', OpsAssistantAskView.as_view(),
         name='admin-assistant-ops-ask'),
    path('admin/assistant/ops/ask/stream/', OpsAssistantAskStreamView.as_view(),
         name='admin-assistant-ops-ask-stream'),
    path('admin/assistant/ops/undo/', OpsUndoView.as_view(),
         name='ops-undo-list'),
    path('admin/assistant/ops/undo/<int:pk>/', OpsUndoView.as_view(),
         name='ops-undo'),
    path('admin/assistant/ops/stats/', OpsAssistantStatsView.as_view(),
         name='admin-assistant-ops-stats'),
    path('admin/assistant/ops/links/click/', OpsAssistantLinkClickView.as_view(),
         name='admin-assistant-ops-link-click'),
    path('admin/assistant/ops/confirm/', OpsAssistantConfirmView.as_view(),
         name='admin-assistant-ops-confirm'),
    path('admin/assistant/ops/pending/', OpsAssistantPendingView.as_view(),
         name='admin-assistant-ops-pending'),

    # 路由已由 router.urls 处理
]

# 主URL配置
urlpatterns = [
    path('admin/', admin.site.urls),
    # ========================================================================
    # OpenAPI 3 文档（drf-spectacular）—— **仅管理员**
    # ------------------------------------------------------------------------
    # 权限：两个视图都显式 permission_classes=[IsAdminUser]，不依赖全局默认值。
    #   医生 / 编辑员 / 普通用户（is_staff=False）一律 403；匿名 401。
    #   ⚠️ 不要删掉 permission_classes：缺少时 `/api/schema/`、`/api/docs/` 会落回
    #      REST_FRAMEWORK 的 DEFAULT_PERMISSION_CLASSES（IsAuthenticated），
    #      等于“任何登录用户都能看全部内部接口清单”。
    # 访问：/api/schema/（YAML schema）、/api/docs/（Swagger UI）
    # ========================================================================
    path(
        'api/schema/',
        SpectacularAPIView.as_view(
            permission_classes=[IsAdminUser],
            authentication_classes=_DOC_AUTHENTICATION_CLASSES,
        ),
        name='schema',
    ),
    path(
        'api/docs/',
        SpectacularSwaggerView.as_view(
            url_name='schema',
            permission_classes=[IsAdminUser],
            authentication_classes=_DOC_AUTHENTICATION_CLASSES,
        ),
        name='swagger-ui',
    ),
    path('api/', include(api_urlpatterns)),
    # 添加对favicon.ico的访问支持
    re_path(r'^favicon\.ico$', static_serve, {'path': 'favicon.ico', 'document_root': settings.STATIC_ROOT}),
]

# 静态文件与媒体文件（第 94 批：生产也能托管媒体了）
# ----------------------------------------------------------------------------
# 改前这里只有 `if settings.DEBUG:` 一行 —— 于是**生产模式下 /media/ 全部 404**：
# 头像、帖子配图、病害图、识别原图都打不开（前端表现为"图片是碎的"），
# 而这类问题在开发机上永远不会出现。
#
# ⚠️ 一个必须知道的坑：**不要用 `django.conf.urls.static.static()` 挂生产路由**。
# 它的源码里写着 `elif not settings.DEBUG: return []` —— 在 DEBUG=False 下它是**静默空操作**，
# 你会以为配好了、实际什么也没挂上（本批就是这么踩了一次）。
# 这里直接用 `re_path` + `django.views.static.serve`：那个视图本身有 `safe_join` 做
# 路径越界检查，也不带 DEBUG 判断，生产可用。
if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)

if settings.SERVE_MEDIA:
    urlpatterns += [
        # 第 257 批：改走 api.views_media.MediaView —— 公开目录直出，
        # 私有目录（assistant_uploads/）要求登录 + 本人或管理员，其余 404。
        re_path(
            r'^%s(?P<path>.*)$' % re.escape(settings.MEDIA_URL.lstrip('/')),
            MediaView.as_view(),
        ),
    ]
