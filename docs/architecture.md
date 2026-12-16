# 系统架构

> 图示与本文均依据仓库代码整理；架构图见 [assets/architecture.svg](assets/architecture.svg)
> （源码证据取自 `backend/crop_disease_backend/urls.py`、`backend/api/`、`frontend/src/`、`mobile-uni/src/`、`ros2_ws/`）。
> 本仓库为公开版：内部运维/部署文档与截图不在仓库内。

![系统架构](assets/architecture.svg)

## 一、分层总览

| 层 | 组件 | 职责 |
|---|---|---|
| 客户端 | **Web 农户端**（Vue 3 SPA，`frontend/`）| 识别上传、结果/历史、百科、问答、论坛/咨询、日历、个人中心 |
| 客户端 | **Web 管理端**（同一 SPA 的 `/admin/*` 路由）| 内容/用户/百科/反馈管理、系统健康、助手质量、系统助手、审计 |
| 客户端 | **移动端 H5**（`mobile/`，Vue + Vant）与 **uni-app**（`mobile-uni/`）| 一套代码出 H5 / 小程序 / App：拍照识别、历史、我的、反馈、离线队列 |
| 客户端 | **ROS 2 节点**（`ros2_ws/`）| 订阅相机图像 → 本地 YOLOv8 推理 → 可选回传后端入库 |
| 接入层 | **Nginx**（部署机配置，不随仓库分发）| HTTPS 终止、静态资源与 SPA 回退、`/api/` 与媒体反代、精确限速、安全响应头 |
| 应用层 | **Django REST API** | 认证鉴权（Token + 角色/归属）、输入校验、限流、业务编排、审计、指标、后台任务入口 |
| 领域服务 | **识别服务**（`ai_service.py`、`leaves.py`、`pest_lookup.py`）| 图片校验 → 叶片检测（17 类）→ 逐叶结论 → 可选 39 类分类复核 → 标注图与结构化结果 |
| 领域服务 | **智能问答助手**（`assistant/`）| 能力判定 → 知识库检索 → 引用式生成 → 守卫/数字校验 → 拒答与边界提示 → 会话与质量指标 |
| 领域服务 | **系统助手**（`assistant/agent/`、`assistant/ops/`、`views_assistant_ops.py`）| LangGraph 工具循环 → 只读工具 / 白名单可逆写（确认 → 执行 → 撤销）→ 审计与证据留痕 |
| 领域服务 | **知识库**（`api/management/commands/load_kb.py` 等）| 65 条词条（53 病 + 12 健康）的入库、配图挂载、英文译稿校验与写库 |
| 存储 | **SQLite**（库）、**媒体目录**（上传/标注图）、**Redis**（缓存与限流计数）| 业务数据、私有媒体（签名访问）、跨 worker 的计数/缓存 |
| 外部 | **LLM API**（OpenAI 兼容协议）、**翻译 API**（可选）| 问答生成、内容翻译；均可在配置中关闭/切换 |

> 部署拓扑（Nginx/容器/备份/告警/计划任务等）属于运维范围，不随公开仓库分发；上图只保留与代码对应的逻辑组件。

## 二、三条关键流程

### 1) 识别（`POST /api/detect/`）

```
客户端（Web / H5 / uni-app / ROS2）
  → 接入层：限速（识别接口独立配额）、反代
  → DRF：Token 或游客会话校验 → 配额/限流
  → 图片校验（≤5MB 业务上限、MIME/魔数、尺寸）
  → 检测模型 best_plantdoc17.pt（17 类，逐叶框）
        └─ 可选：裁图 → 39 类分类模型复核（默认关闭，避免分布外"自信的错答案"）
  → 标注图（中文标签，文泉驿正黑）落私有媒体目录
  → 写 DetectionHistory（关联 PestInfo 与模型版本）、扣减游客配额
  → 返回：病害名/置信度/逐叶结果/标注图（签名 URL）/防治建议摘要
```

- 设计要点：检测与判型**解耦**；标注图与历史记录走**签名 URL**；模型版本随记录落库，保证"这条记录是哪版判的"可追溯。
- 依据：`api/views.py`（`DetectView`）、`api/ai_service.py`、`api/leaves.py`、`api/pest_lookup.py`、`api/models.py`、`api/media_sign.py`。

### 2) 农户问答（`POST /api/assistant/ask/` 与 `/stream/`）

```
问题（可附叶片图作锚点，图不落盘）
  → 限流/游客配额
  → 能力判定（问题涉及的病害是否在知识库/模型可识别范围）
  → 检索：按词条/作物/意图召回知识片段
  → 组装提示词：只给检索到的内容 + 引用编号 + 回答约束（用药须带"以当地植保站为准"）
  → LLM（可切换供应商；流式 SSE）
  → 守卫：引用校验、数字/剂量对齐、危险/超范围内容处理
  → 落库会话与 turn、记录质量指标（引用支撑率、拒答率、耗时、用量）
  → 返回：答案 + 引用列表 + 结构化提示（能力未覆盖时明确告知）
```

- 设计要点：**只依据站内知识库作答**、查不到就明说；引用编号可回链到词条；拒答/降级/异常都有指标；评测集 + 黄金问题用于回归。
- 依据：`api/assistant/`（`orchestrator.py`、`retriever.py`、`prompts.py`、`guard.py`、`dosage.py`、`capability.py`、`service.py`、`llm.py`）、`api/views_assistant.py`；设计文档见 [智能回答助手框架.md](智能回答助手框架.md)。

### 3) 系统助手（管理端，`/api/admin/assistant/ops/ask/`）

```
管理员提问
  → RBAC 校验（ADMIN；EDITOR 按模块授权）
  → LangGraph agent：模型 ↔ 工具循环（只读工具 + 白名单内可逆写）
  → 写操作：生成确认令牌 → 执行前快照/记录 → 执行 → 写 OpsTurn 与审计 → 支持撤销
  → 不可逆操作：直接拒绝并说明原因
  → 返回证据（工具调用与结果）+ 可读解释
```

- 设计要点：**默认只读**；写操作必须**可撤销**且**先确认**；每一步留证据与审计，支持"这次改了什么、怎么退回去"。
- 依据：`api/views_assistant_ops.py`、`api/assistant/agent/*`、`api/assistant/ops/*`、`api/models_assistant_ops.py`；设计文档见 [系统助手框架.md](系统助手框架.md)。

## 三、数据模型概要（节选）

| 领域 | 主要实体 | 说明 |
|---|---|---|
| 用户与权限 | `CustomUser`、设备/认证 Token、`AuthEvent`、`AdminAuditLog` | 角色（ADMIN/EDITOR/USER/GUEST）、模块授权、登录/注册/锁定事件、管理操作审计 |
| 知识库 | `PestInfo`、`PreventionMethod`、`CropHealthProfile` | 词条（病害/健康）、7 维防治措施（中英）、来源与修订说明、配图字段 |
| 识别 | `DetectionHistory`、模型版本表 | 识别图/标注图（私有媒体）、逐叶结果、病害关联、模型版本与指标 |
| 问答 | 会话、消息、反馈、质量指标、Ops 操作记录 | 多轮会话、引用、评分、工具调用证据、撤销记录 |
| 社区/内容 | 论坛版块/帖子/评论/点赞收藏、咨询、反馈、通知、举报、敏感词 | 内容审核与追溯、用户互动 |
| 游客与配额 | `GuestTrialQuota` | 按来源 + 日期记录识别/提问用量（DB 原子扣减）|
| 系统 | `SiteConfig`/阈值、`ModelVersion`、`Announcement` | 可配置阈值、模型登记与激活、公告 |

> 完整字段见 `backend/api/models*.py` 与 `backend/api/migrations/`。

## 四、关键设计取舍

| 取舍 | 选择 | 理由 |
|---|---|---|
| 前后端部署 | **同源**（统一入口） | 免 CORS 复杂度；开发期用 Vite 代理；CORS 仍配白名单兜底 |
| 认证 | DRF Token（含设备 Token、TTL）+ 游客会话 | 移动端/小程序友好；不依赖浏览器 Cookie；服务端可吊销/过期 |
| 权限 | 4 类角色 + 5 模块 + **对象级归属** | 编辑员只能碰授权模块；普通用户只能操作自己的记录；越权矩阵覆盖 |
| 媒体访问 | **HMAC 签名 URL** + 私有目录走后端 | 识别图/反馈图属于用户隐私；无签名直接 403/404 |
| 游客配额 | **DB 原子扣减**（非进程内缓存） | 多 worker 部署下"每天 3 次"才不多发；按 IP 每日重置 |
| 识别 | 检测 + 可选分类**两段式** | 定位与判型各用所长；避免分类模型在裁图上"自信地错" |
| 问答 | **RAG + 引用 + 守卫**，不用模型自由发挥 | 农业用药场景对错误零容忍；答案可溯源、查不到明说 |
| 限流 | 接入层精确限速 + DRF 作用域限速 | 双层防护：入口挡流量洪峰，应用层按业务维度（登录/注册/验证码/识别）细分 |
| 知识库 | 65 条人工校准 + 来源/修订说明 + 数字对齐校验 | "数字错了比没有更糟"：剂量/安全间隔在中文与英文两侧必须一致 |
| 前端 PDF | 浏览器端 jsPDF + html2canvas | 中文与复杂样式由浏览器排版；后端无需维护 PDF 字体与排版 |
| 移动端 | Vue3 H5 与 uni-app 双线 | H5 快速迭代；小程序/App 需要原生框架，故单开 uni-app 一套代码多端 |
| 语言 | 中英双语全量 i18n | 面向中英用户；i18n key/CJK 残留有 CI 检查 |

## 五、代码证据索引

| 主题 | 文件 |
|---|---|
| 路由总表 | `backend/crop_disease_backend/urls.py` |
| 识别 | `backend/api/ai_service.py`、`api/leaves.py`、`api/views.py`、`api/image_validation.py` |
| 问答 | `backend/api/assistant/*`、`api/views_assistant.py`、`api/views_assistant_sessions.py` |
| 系统助手 | `backend/api/views_assistant_ops.py`、`api/assistant/agent/*`、`api/assistant/ops/*`、`api/models_assistant_ops.py` |
| 认证/权限 | `backend/api/authentication.py`、`api/permissions.py`、`api/role_matrix.py`、`api/guest.py` |
| 媒体隐私 | `backend/api/media_sign.py`、`api/storage_private.py`、`api/views_media.py` |
| 知识库 | `backend/api/management/commands/{load_kb,attach_pest_images,apply_kb_en_additions}.py`、`api/pest_lookup.py` |
| 前端识别/问答 | `frontend/src/views/{DetectView,AssistantView}.vue`、`src/api/{detection,assistant}.js`、`src/utils/pdfReport.js` |
| 移动端 | `mobile-uni/src/pages/*`、`mobile-uni/src/utils/request.js`、`mobile-uni/src/utils/offlineQueue.js` |
| ROS 2 | `ros2_ws/src/crop_disease_ros/crop_disease_ros/{detector_node,backend_client}.py` |
