# 测试报告（Test Report）

> 对应代码版本：2026-12-16（公开版主仓库快照）。本仓库包含完整源码与测试，**测试可复跑**；
> 注意：公开仓库**保留 1 份 39 类分类权重**（`backend/api/newmodels/best.pt`，约 6 MB）；**不含**线上 17 类检测权重、旧回退权重与训练中间产物。测试已去权重耦合：假预测/检测器替身，3 项真模型/权重比对在无权重时自动跳过；LLM 相关测试用脚本化假模型，不依赖外部 LLM。

## 一、总览

| 层 | 测试框架 | 数量 | 结果 | 耗时（参考）|
|---|---|---|---|---|
| 后端 | Django `manage.py test`（unittest） | **1823** 项（41 个 `api.tests*` 模块） | ✅ 通过（带仓库内权重 **5 skipped**：1 字体 + 3 文档依赖 + 1 真实模型集成测试；无权重 8 skipped） | ~60–160 s |
| 前端 | Vitest | **349** 项 / **43** 个测试文件 | ✅ 通过 | ~65 s |
| 端到端 | Playwright | **10** 个 spec（`frontend/e2e/*.spec.mjs`） | 需完整运行环境；发布前验证（CI 不跑）| — |
| 文档门禁 | 自研脚本 | 全仓 LF + 相对链接存在 | ✅ 通过 | < 5 s |
| 后端覆盖率 | coverage.py | 门槛 **60%**（`backend/.coveragerc` `fail_under`）| 工程记录约 **80%** | — |
| 依赖漏洞 | pip-audit / `npm audit --omit=dev` | 0 高危（以 CI 输出为准）| ✅ 见 CI | — |

- 后端测试命令：`python manage.py test <全部 api.tests* 模块> --noinput`（CI 中通过 `coverage run --source=api` 执行）。
- 前端单测命令：`npx vitest run`；另有 `npm run check`（ESLint、i18n 三查、组件注册、文档标题）与 `npm run build`。
- 展示仓库（`crop-disease-showcase`）另有一份节选版测试报告；本文件对应**完整代码**。

## 二、测试分层

### 2.1 后端（Django Test）

| 类别 | 代表测试模块 | 覆盖点 |
|---|---|---|
| 核心业务 | `tests.py`（1309 项）| 认证/锁定/验证码、用户与角色、论坛/咨询/通知、管理端接口、检测记录、反馈、导出、i18n 等主流程 |
| 识别链路 | `tests_detect_leaves.py`、`tests_detection_label.py`、`tests_leaves_summary.py`、`tests_thresholds.py` | 两段式逐叶结果、阈值、标注图中文标签、汇总字段 |
| 模型能力/版本 | `tests_model_capabilities.py`、`tests_model_version.py` | 可识别 vs 仅百科判定、版本登记与切换、类别映射 |
| 媒体隐私 | `tests_media_privacy.py` | 私有媒体无签名 403/404、签名 URL 有效、越权与过期 |
| 智能问答 | `tests_agent.py`、`tests_assistant_anchor.py`、`tests_assistant_capability.py`、`tests_assistant_dosage.py`、`tests_assistant_quality.py` | 检索、引用、拒答/边界、用药校验、质量指标；LLM 用 `ScriptedModel` 替身**不打真实端点** |
| 系统助手体验 | `tests_ops_experience.py`、`tests_ops_followup.py`、`tests_ops_outcomes635.py`、`tests_ops_discovery636.py`、`tests_agent.py`、`tests_ops_evidence.py`、`tests_ops_failure.py`、`tests_ops_turns.py`、`tests_ops_undo.py` | 用户/反馈概览工具、能力边界路由（不支持的写请求不落读工具）、文档小节正文检索（含恢复命令）、提示词/能力清单一致性、命令白名单与数字校验、诊断详情渲染契约、agent history/校验 |
| 系统助手（运维侧）| `tests_ops_evidence.py`、`tests_ops_failure.py`、`tests_ops_turns.py`、`tests_ops_undo.py` | 只读查询、可逆写确认/撤销、审计留痕、失败与回滚 |
| 知识库 | `tests_load_kb.py`、`tests_load_kb_only.py`、`tests_attach_pest_images.py`、`tests_apply_kb_en_additions.py` | 词条入库幂等、配图挂载/撤下、英文译稿三层校验（完整性/无中文残留/数字对齐）|
| 游客与配额 | `tests_guest.py`、`tests_auth_events.py`、`tests_user_activity.py` | 游客额度原子扣减、登录/注册事件审计、配额重置 |
| 安全与静态检查 | `tests_security_static.py`、`tests_metrics.py`、`tests_quality.py` | 安全响应头/CORS 守卫、指标端点 token、质量回归 |
| 其他 | `tests_hot_pests.py`、`tests_rename_pests.py`、`tests_restore_rehearsal.py`、`tests_training_export.py`、`tests_ros.py` | 热门词条、改名清理、备份恢复演练、训练样本导出、ROS 回传 |

**隔离与可靠性**：
- 测试使用 `MediaIsolatedTestRunner`，整轮 `MEDIA_ROOT` 指向临时目录，**不污染真实 `media/`**；
- LLM 相关测试用脚本化假模型，不消耗外部额度、不依赖网络；
- 检测相关测试主要用假预测/检测器替身（`patch.object(AIService, 'predict' / 'model')`），不依赖真实 `.pt`；2 项权重比对用例带仓库内权重时正常执行，无权重时自动 `skipTest`；`DetectResultContentTests` 跑真实模型推理（真实图片 + 真实权重），2026-12-21 全量跑时出现过 1 次偶发失败（单跑/单模块通过，模型输出波动），**第 643 批起默认 skip**，避免拖红全量测试——需要验收真实模型时显式 `RUN_REAL_MODEL_TESTS=1` 单独运行；
- 迁移一致性由 CI 的 `makemigrations --check --dry-run` 单独把关。

### 2.2 前端（Vitest）

43 个测试文件 / 349 项，覆盖：API 层错误与参数规范化、媒体 URL 归一化、Store（登录/游客/系统助手确认）、i18n 键与组件接线、工具函数（富文本、内联 Markdown、占位图、模型版本风险、离线队列）、关键视图挂载与空值安全、系统助手渲染契约（诊断详情折叠、能力说明与真实边界一致；Markdown 代码块/行内代码渲染、复制不带围栏；反馈列表/下一步链接；`?q=` 深链预填/自动诊断；点击观测；结果指标；入口来源 `source` 与动态待办示例、顶栏全局入口）；反馈行「问助手」预填路由、反馈列表最久优先排序、账龄/最旧工具；移动 H5 `/m/` 入口（首页/页脚/登录页 + from 来源）、手机 UA 首页分流规则（真人/爬虫/桌面、?desktop=1 与偏好持久化、异常 storage）、页脚 ICP/公安备案号与官方徽标、农技资讯栏目定位（开关/自有内容口径/分类/公开路由）；**第 643 批空列表口径**（当前暂无已发布内容 + 提示、筛选无匹配单独文案、空列表隐藏使用指南）；**第 644 批管理员备注展示**（用户列表/详情头部徽标、保存后重新加载、中英成对）；**第 645 批运维助手 token 计量**（写操作规划/Agent 多轮/流式耗时 usage 落库、整数字段与覆盖率、token 面板口径）；后端 `tests_ops_tokens_645.py`（11 项）覆盖上述路径与 510 行聚合不受 500 扫描限制；后端 `tests_agri_info_641.py` 覆盖数据订正幂等、发布约束、示例命令去真实机构化；`tests_ops_t2_642.py`（14 项）覆盖管理端助手反馈详情/回复草稿/无编号候选/编号搜索/只读边界；移动端纯函数检查（助手排版、通知落点）与 `/m/` 构建已进 CI。

`npm run check` 额外执行 6 项一致性检查：ESLint、i18n key 对齐、英文文案无中文残留、i18n 词条一致性、Element 组件注册、文档标题；随后 `npm run build` 做生产构建。移动 H5 另有 `check:i18n`（中英 296 key 对称）、`verify-notification-target`、`verify-assistant-text`（助手回答受控排版）与 `/m/` 生产构建；后端新增 `api/tests_public_modules.py`（8 条：论坛/新闻/咨询服务端开关、匿名/普通/管理员、订阅与用户资料页联动）；`mobile-uni/` 目前暂停维护、未部署。

### 2.3 端到端（Playwright，10 个 spec）

`frontend/e2e/*.spec.mjs` 真实浏览器跑登录、识别、历史、管理端用户/内容等流程；需要后端 + 前端 + 测试数据（本地联调环境）。**CI 不跑 E2E**，属发布前人工/专项验证。

### 2.4 文档与仓库门禁

- `docs/tools/check_line_endings.py`：全部文本文件 LF；
- `docs/tools/check_md_links.py`：README 与 docs 的相对链接/图片必须存在；
- CI 另有：Django `check`、`makemigrations --check --dry-run`、`npm run check`、构建、`pip-audit`、`npm audit --omit=dev --audit-level=high`。

## 三、CI 工作流（`.github/workflows/ci.yml`）

| Job | 步骤 |
|---|---|
| **后端 · Django 检查 + 全量测试 + 覆盖率** | 安装 Python 依赖（torch 走 CPU 索引）→ `pip-audit` → `manage.py check` → `makemigrations --check --dry-run` → `coverage run --source=api manage.py test …` → `coverage report -m` |
| **前端 · 规范 + i18n + 单元测试 + 构建** | `npm ci` → `npm audit --omit=dev --audit-level=high` → `npm run check` → `npx vitest run` → `npm run build` |
| **移动端 /m/ · i18n + 助手排版/通知落点 + 构建** | `npm ci` → `npm run check:i18n` → `verify-assistant-text.mjs` → `verify-notification-target.mjs` → `npm run build -- --base=/m/` |
| **文档 · 行尾与相对链接** | `check_line_endings.py` → `check_md_links.py` |

## 四、复现方法

```bash
# 后端全量测试（仓库内可跑；带 39 类分类权重时 5 skipped，无权重时 8 skipped）
cd backend
python manage.py test <全部 api.tests* 模块> --noinput
# 真实模型推理集成测试（默认 skip；需要真实权重/图片，单独运行，不进入全量门禁）
RUN_REAL_MODEL_TESTS=1 python manage.py test api.tests.DetectResultContentTests --noinput
# 覆盖率（约 2–3 分钟）
pip install coverage
coverage run --source=api manage.py test <全部 api.tests* 模块> --noinput
coverage report -m
# 前端
cd ../frontend
npm ci
npm run check
npx vitest run
npm run build
# 文档门禁
cd .. && python docs/tools/check_line_endings.py && python docs/tools/check_md_links.py
```

## 五、已知局限（如实说明）

- **skipped**：带仓库内 39 类分类权重时 **5 项**——1 项中文字体环境 + 3 项依赖内部运维文档（不随公开快照分发，自动 `skipTest`）+ **1 项真实模型推理集成测试**（`DetectResultContentTests`，默认 skip；全量跑曾偶发失败，需 `RUN_REAL_MODEL_TESTS=1` 单独运行）；若删掉/未提供权重，另有 3 项权重比对自动跳过（共 8 skipped），CI 仍可通过；
- **覆盖率**：`fail_under=60` 是硬门槛，工程记录约 80%；CI 每次输出 `coverage report -m`（本文件不固化单次数字，避免与代码漂移）；
- **识别测试不验证真实模型精度**：单元测试主要用替身/假预测（2 项权重比对使用仓库内 39 类分类权重；`DetectResultContentTests` 真实模型推理集成测试默认 skip）；真实精度（分类 mAP50 0.915、检测 mAP50 0.558）来自训练侧独立评估，见 [docs/模型训练说明.md](docs/模型训练说明.md)；
- **E2E 不在 CI 内**：依赖浏览器与完整环境，属发布前验证；
- **权重与私有数据**：仓库只保留 39 类分类权重（6 MB，clone 后测试/本地整图识别）；线上 17 类检测权重、旧回退权重与训练中间产物只保存在部署机/本机并纳入私有备份；无用户媒体、无数据库，识别/问答的端到端演示在部署环境验证。
