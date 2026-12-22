# 智能农作物叶片病虫害识别系统

**Crop Disease Recognition System** · Django 5.2 + Vue 3 + uni-app + ROS 2 + YOLOv8

> 面向农户与农技人员的 Web / 移动端应用：上传一片叶子的照片，得到**病害名、置信度、逐叶标注框**与可执行的防治建议；结果可继续追问 AI 助手，答案只来自站内知识库并给出引用。配套管理后台覆盖词条、用户、内容、审计与助手质量，另含 ROS 2 检测节点与 uni-app 移动端。

**在线体验**：<https://www.shiguangiliushi.com> · **精简导读**：[crop-disease-showcase](https://github.com/shiguangiliushi/crop-disease-showcase)（README + 架构图 + 接口/测试报告 + 关键代码节选）

[![CI](https://github.com/shiguangiliushi/crop-disease-system/actions/workflows/ci.yml/badge.svg)](https://github.com/shiguangiliushi/crop-disease-system/actions/workflows/ci.yml)

## 功能概览

| 端 | 模块 | 能力 |
|---|---|---|
| 农户 | **病虫害识别** | 拍照/上传 → YOLOv8 叶片检测 → 逐叶病害结论与置信度；中文标注图；可下载 PDF 报告 |
| 农户 | **智能问答** | 只依据站内知识库作答、带引用编号；查不到就明说；流式输出；多轮会话与反馈 |
| 农户 | **病害百科** | 65 条词条（53 种病害 + 12 种健康作物）、7 个维度、中英双语、来源与修订说明 |
| 农户 | **历史 / 预警 / 社区** | 识别历史与导出；当期高发病害与农事提醒；论坛、专家咨询、私信、通知 |
| 游客 | **免登录试用** | 每天 3 次识别 + 5 次提问（DB 原子配额，按来源 IP，次日重置）|
| 管理 | **内容 / 用户 / 系统助手** | 帖子·评论·举报审核与追溯；用户/角色/注销；百科与反馈；系统健康、助手质量、审计；自然语言查状态 + 可逆写（确认/撤销/审计）|
| 端侧 | **移动端 / ROS 2** | H5 + uni-app（H5 / 小程序 / App，离线队列）；ROS 2 检测节点回传后端 |

## 界面预览

> 截图取自演示数据环境（账号为 `admin` / 演示用户，操作日志、评论均为演示内容）。

![识别结果](docs/images/farmer-detect-result.webp)

| ![农户首页](docs/images/farmer-home.webp) | ![管理端数据看板](docs/images/admin-dashboard.webp) |
|---|---|
| ![管理端系统助手](docs/images/admin-ops-assistant.webp) | |

## 系统架构

![系统架构](docs/assets/architecture.svg)

- **三条关键流程**：识别（17 类叶片检测 + 39 类分类复核）、农户问答（RAG + 引用 + 守卫）、系统助手（LangGraph 工具循环 + 确认/撤销/审计）。
- **关键设计**：同源部署；私有媒体走 HMAC 签名 URL；4 类角色 + 模块授权 + 对象级归属；游客配额 DB 原子扣减；双层限流。
- 分层、数据模型与设计取舍见 [docs/architecture.md](docs/architecture.md)。

## 技术栈

- **后端**：Python 3.11 · Django 5.2 · DRF · drf-spectacular · SQLite · Redis · SSE 流式
- **识别**：Ultralytics YOLOv8n（检测 17 类 + 分类 39 类两段式）· OpenCV · Pillow · 文泉驿正黑
- **助手**：OpenAI 兼容协议 LLM（可切换）· 知识库检索 + 引用 + 用药字段校验 · LangGraph
- **前端**：Vue 3 · Vite · Element Plus · Pinia · vue-i18n · jsPDF · Playwright；移动端 Vant / uni-app；ROS 2（rclpy）

## 工程亮点

- **两段式识别**：检测定位与分类判型解耦，模型版本随记录落库；权重指纹、指标与选型见 [docs/模型训练说明.md](docs/模型训练说明.md)。
- **知识库可溯源**：65 条词条带来源与修订说明；中英双语覆盖 65/65 名称·症状·规律、325/325 防治；译稿写库前三重校验（完整性 / 无中文残留 / 数字对齐）。
- **助手不是"能聊天的模型"**：农户问答只依据检索词条、附引用、查不到明说；系统助手默认只读，写操作必须可确认、可撤销并留审计。第 634–635 批补"反馈列表 → 编号处理"、回答后的下一步深链（带筛选/搜索词）、告警邮件一键让助手诊断、反馈行「问助手」，以及任务办结指标（可逆写/撤销、下一步点击、重复提问率）；第 636 批补顶栏全局「问助手」入口、入口来源 `source` 埋点、按当前待办动态生成的示例问题、反馈账龄筛选/最旧优先排序与清旧账导流。
- **移动端不是缩小版桌面**：`mobile/`（Vant H5，线上 `/m/`）面向田间单手：拍照/相册 + 系统相机降级、图片压缩、IndexedDB 离线待补传、触感、结果页按置信度分层 + 底部固定操作条 + 助手快捷提问；第 637 批补全站 `/m/` 入口、我的四指标（识别次数/待同步照片/我的反馈/未读通知）与反馈回复通知落点；第 638 批补手机 UA 首页分流 + 访问电脑版逃生口、PC 首页 CTA 二维码、通知点击标已读、助手回答受控 Markdown 排版（加粗/行内代码/代码块，不 `v-html`）；第 639 批补页脚公安备案号/官方徽标与公开模块服务端开关；`mobile-uni/` 暂停维护（未部署），仅保留备选。
- **公开模块可服务端关闭**：论坛/新闻/专家咨询除前端 `VITE_FEATURE_*` 外，服务端有 `PUBLIC_FORUM_ENABLED / PUBLIC_NEWS_ENABLED / PUBLIC_CONSULT_ENABLED`（默认跟随 `DJANGO_DEBUG`，生产关）；关闭时匿名/普通用户访问 `/api/forums/*`、`/api/news/*`、`/api/consult/*` 返回 404，管理员/内容编辑仍可后台管理。当前三模块仍关闭；开启前需补的实名、评论审核、安全评估等见 [docs/公开模块开关与上线检查.md](docs/公开模块开关与上线检查.md)。
- **农技资讯（仅自有内容）**：第 640 批将原「行业动态」改名「农技资讯」，7 篇外部来源已发布文章全部下架（保留后台草稿），新发布 3 篇本站编辑整理内容；公开分类仅「农技科普 / 平台公告」，页头明示不转载外部新闻；`/news`、`/news/:id` 公开可读，`VITE_FEATURE_NEWS=true` + `PUBLIC_NEWS_ENABLED=true`，论坛/咨询仍关闭。 第 641 批把数据订正收口为可重复的 `settle_agri_info` 命令 + 数据迁移 `0096`（只下架旧文、不删除、不触发通知），并加 `NEWS_AGRI_ONLY_PUBLIC` 发布约束（公开只允许「本站编辑整理 + tech/notice」；误发已发布会被 400 拦截）；`add_sample_news` 改为明确「【示例】」+ 虚拟来源。
- **管理端助手 T2 最小闭环（第 642 批）**：只读 `get_feedback_detail(feedback_id)`（联系方式脱敏、用户正文按不可信数据处理）+ 2 条**不自动发送**的回复草稿；按编号直达 `/admin/feedback?search=N`；无编号不猜记录只列待处理候选。没有新增写权限。CI 增加第 4 个移动端 job（`/m/` i18n、助手排版、通知落点、`/m/` 构建）。
- **农技资讯空状态（第 643 批）**：当前按用户选择保留入口但暂无已发布内容；`/news` 空列表明确显示「当前暂无已发布内容」+ 说明，筛选无结果单独文案，空列表隐藏“怎么用好农技资讯”指南；恢复发布后自动显示列表与指南。真实模型测试 `DetectResultContentTests` 默认标记为集成测试跳过，避免全量偶发红。
- **管理员备注可见（第 644 批）**：用户管理列表的用户列与详情头部显示「备注：小刘」徽标（保存后自动刷新；长文省略、悬浮看全文）；备注不等于用户名/姓名，不改变用户身份展示，也不出现在公开用户接口中。
- **运维助手 token 计量（第 645 批）**：只记 provider 返回的 usage、不估算/不写死/不换算金额；补齐写操作规划、Agent 多轮与流式耗时；`OpsAssistantTurn` 增整数字段与覆盖率（迁移 0097 回填）；运维看板新增 token 面板（合计/输入/输出/有模型用量轮次 + 口径说明）。
- **权限与隐私**：4 类角色 + 5 个管理模块 + 对象级归属；识别图/反馈图等私有媒体使用 HMAC 签名 URL（默认 1 小时）。
- **反滥用**：图片验证码 + 登录失败锁定 + 接入层/应用层双层限流 + 游客原子配额。
- **质量**：后端 **1823** 测试 / 前端 **349** 测试 / E2E 10 spec；CI **四 job**（后端、前端、**移动端 /m/**、文档门禁）。

## 仓库结构

```text
backend/      Django + DRF（模型/序列化器/视图/AI 服务/助手/鉴权/迁移/测试/脚本）
frontend/     Vue 3 + Element Plus（views / components / api / stores / i18n / e2e / scripts）
mobile/       移动端 H5（Vue 3 + Vant）
mobile-uni/   uni-app（H5 / 小程序 / App）
ros2_ws/      ROS 2 检测节点
docs/         公开技术文档（架构 / API / 模型 / 助手 / 权限 / 知识库 / 测试…）
deploy/       部署配置模板（nginx.conf、systemd 样例）；docker-compose.yml
docs/tools/   文档门禁与开发检查脚本
```

## 快速开始

> 仓库含 **1 份 39 类分类权重**（`backend/api/newmodels/best.pt`，约 6 MB），clone 后即可跑测试与本地整图识别；线上 17 类检测权重不在仓库（见 [docs/模型训练说明.md](docs/模型训练说明.md)）。运行识别请把 `.env.example` 复制为 `.env`；`backend/pests/` 提供 26 张测试样图。

```bash
# 后端
cd backend && python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt && cp .env.example .env
python manage.py migrate && python manage.py runserver 0.0.0.0:8000

# 前端
cd frontend && npm ci && npm run dev        # http://127.0.0.1:5173
npm run check && npx vitest run && npm run build
```

- 移动端：`cd mobile-uni && npm ci && npm run dev:h5`（另见 `mobile/`、`mobile-uni/docs/打包APK.md`）
- ROS 2：见 [docs/ROS2接入.md](docs/ROS2接入.md)
- 容器：`docker compose up -d --build`（模板见 `docker-compose.yml`）
- 测试：`cd backend && python manage.py test <全部 api.tests* 模块> --noinput`；完整数字与局限见 [TEST_REPORT.md](TEST_REPORT.md)

## 测试与质量

| 层 | 结果 |
|---|---|
| 后端 Django Test | **1823 通过 / 5 skipped**（带仓库内权重；1 项字体环境 + 3 项因公开快照不含内部运维文档自动跳过 + 1 项真实模型集成测试默认跳过；无权重时 8 skipped）|
| 前端 Vitest | **349 通过 / 43 文件**；`npm run check`、`npm run build` 通过 |
| E2E Playwright | 10 个 spec（需完整运行环境，CI 不跑）|
| 文档 / CI | 全 LF · 相对链接全通过；CI 3 job；`pip-audit` / `npm audit` |

## 文档

- 全部文档索引：[docs/README.md](docs/README.md)
- 重点：[架构](docs/architecture.md) · [API 文档](docs/API文档.md) / [OpenAPI](docs/openapi.yaml) · [模型训练说明](docs/模型训练说明.md) · [智能回答助手框架](docs/智能回答助手框架.md) · [系统助手框架](docs/系统助手框架.md) · [角色与权限矩阵](docs/角色与权限矩阵.md) · [越权测试矩阵](docs/越权测试矩阵.md) · [知识库入库方案](docs/知识库入库方案.md) · [游客试用方案](docs/游客试用方案.md) · [测试报告](TEST_REPORT.md)

## 许可与声明

- 代码以 **AGPL-3.0** 发布（[LICENSE](LICENSE) / [NOTICE.md](NOTICE.md)）——识别链路依赖 **Ultralytics YOLOv8（AGPL-3.0）**。
- 知识库内容来自公开农业推广与科研资料，逐条列出来源；**不构成农药使用建议**，实际用药以当地植保部门当期方案与农药登记标签为准。
- 仓库包含完整应用代码、测试、CI 与公开技术文档；部署运维脚本、内部过程文档与用户数据不在仓库内。问题请开 Issue，线上联系方式见站点页脚。
