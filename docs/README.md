# 文档索引

本目录是「智能农作物叶片病虫害识别系统」的**公开技术文档**（部署运维脚本、内部过程文档与用户数据不在仓库内）。

| 文档 | 内容 | 先读谁 |
|---|---|---|
| [architecture.md](architecture.md) | 系统架构：分层、组件职责、识别/问答/系统助手三条流程、数据模型概要、设计取舍 | ⭐ 先读 |
| [API文档.md](API文档.md) · [openapi.yaml](openapi.yaml) | 接口接入与 OpenAPI 3.0 规范（由 `drf-spectacular` 从代码生成）| ⭐ 对接/联调 |
| [模型训练说明.md](模型训练说明.md) | 数据集、训练配置、两段式识别（检测 17 类 + 分类 39 类）、指标、版本登记、权重指纹、局限 | 模型相关 |
| [智能回答助手框架.md](智能回答助手框架.md) | 农户智能问答：检索、引用、守卫、拒答、流式、质量指标 | 助手相关 |
| [系统助手框架.md](系统助手框架.md) | 管理端系统助手：只读/白名单可逆写、确认与撤销、审计、评测 | 助手相关 |
| [角色与权限矩阵.md](角色与权限矩阵.md) · [越权测试矩阵.md](越权测试矩阵.md) | 角色（ADMIN/EDITOR/USER/GUEST）+ 模块授权 + 对象级归属、越权用例矩阵 | 权限/安全 |
| [知识库入库方案.md](知识库入库方案.md) · [knowledge_base/README.md](knowledge_base/README.md) | 65 条知识库的 schema、入库映射、幂等与校验；含中英双语语料与校准说明 | 内容 |
| [游客试用方案.md](游客试用方案.md) | 游客试用：配额、原子扣减、限流与边界 | 产品/后端 |
| [持续集成.md](持续集成.md) | CI 三 job、门禁与本地复现 | 工程 |
| [ROS2接入.md](ROS2接入.md) | ROS 2 检测节点接入与联调 | 机器人 |
| [评测/系统助手黄金问题.md](评测/系统助手黄金问题.md) | 系统助手回归评测集（配套 `docs/tools/eval_ops_assistant.py`）| 评测 |

其它根目录文档：[README](../README.md) · [TEST_REPORT](../TEST_REPORT.md) · [NOTICE](../NOTICE.md) · [LICENSE](../LICENSE)。

**图片**：`docs/images/` 含 4 张演示数据界面截图（识别结果、农户首页、管理端数据看板、系统助手）+ 3 张训练可视化图（PR 曲线、混淆矩阵、训练曲线）；词条配图与其余截图不随仓库分发。

**工具**（`docs/tools/`）：CI 使用的 `check_line_endings.py`、`check_md_links.py`，以及 `eval_ops_assistant.py`、`check_kb_coverage.py`、`check_i18n_coverage.py`、`check_template_bindings.py` 等开发检查脚本。

> 文档保留了项目演进中的"第 N 批"编号与踩坑记录，用于还原设计动机；不含真实服务器、账号、密钥与运维细节。
