# NOTICE · 第三方依赖、数据与许可说明

本仓库是「智能农作物叶片病虫害识别系统」的**公开仓库**：包含完整应用代码、公开技术文档、测试与 CI 配置、
演示数据 UI 截图与 1 份 39 类分类权重；**不包含**内部运维/安全/过程文档、线上检测权重、旧回退权重与训练中间产物、
词条配图、用户媒体、数据库与真实配置。
代码以 **AGPL-3.0** 发布（见 [LICENSE](LICENSE)），以下声明随仓库一并保留。

## 1. 为什么是 AGPL-3.0

识别链路使用 **Ultralytics YOLOv8**（`ultralytics` 包，**AGPL-3.0**）。按 AGPL 的传染性，
包含/链接它的衍生作品在分发或作为网络服务提供时应以兼容方式开源。因此本项目整体按
AGPL-3.0 发布；若需闭源商用，需向 Ultralytics 取得商业许可，或把推理替换为不含 AGPL
依赖的实现（例如导出 ONNX 后用 onnxruntime 推理）。

> 本仓库**仅保留 1 份 39 类分类权重** `backend/api/newmodels/best.pt`（约 6 MB，供 clone 后跑测试与本地整图识别）；
> **不包含**线上 17 类检测权重（`best_plantdoc17.pt`）、旧回退权重（`api/models/best.pt`）与训练中间产物——
> 它们只保存在部署机/本机并纳入私有备份。测试其余使用替身/假预测，缺权重时 3 项自动跳过；权重指纹与选型见
> [docs/模型训练说明.md](docs/模型训练说明.md)。

## 2. 主要第三方组件（非穷尽）

| 组件 | 用途 | 许可（以官方为准）|
|---|---|---|
| Django / Django REST Framework | Web 框架 / API | BSD-3-Clause |
| drf-spectacular | OpenAPI 生成 | BSD-3-Clause |
| django-cors-headers / django-filter | CORS / 过滤 | MIT / BSD-3-Clause |
| gunicorn / whitenoise | WSGI 服务 / 静态文件 | MIT |
| PyTorch / torchvision | 模型推理 | BSD-3-Clause |
| Ultralytics YOLOv8 | 目标检测/分类 | **AGPL-3.0** |
| OpenCV (`opencv-python`) | 图像处理 | Apache-2.0 |
| Pillow | 图像处理 | MIT-CMU |
| NumPy | 数值计算 | BSD-3-Clause |
| LangGraph / langchain-core | 系统助手 agent 循环 | MIT |
| Redis（服务端）/ redis-py | 缓存、限流计数 | 见官方许可 / MIT |
| Vue 3 / Vite / Pinia / Vue Router / vue-i18n | 前端框架与工具 | MIT |
| Element Plus | 管理端与农户端 UI | MIT |
| jsPDF / html2canvas | 浏览器端生成 PDF 报告 | MIT |
| Playwright / Vitest | E2E / 单元测试 | Apache-2.0 / MIT |
| uni-app（DCloud） / Vant | 移动端跨端 / H5 UI | Apache-2.0 / MIT |
| ROS 2（rclpy 等） | 机器人桥接 | Apache-2.0 |
| 文泉驿正黑（WenQuanYi Zen Hei） | 标注图中文渲染（镜像内系统字体，不随仓库分发）| GPLv3 + 字体嵌入例外 |
| Bootstrap Icons / Font Awesome Free | 图标 | MIT / CC BY 4.0（图标）+ SIL OFL（字体）|

> 上表为人工整理，个别版本与许可以各项目官方仓库为准；本仓库不重新分发上述组件的源码或二进制（除代码中引用的依赖声明与前端打包依赖）。

## 3. 数据与知识库

- **训练数据**：PlantVillage、PlantDoc 等公开研究数据集（各自遵循其原始许可与引用要求）；本仓库不包含训练数据集文件，只保留训练配置、指标与选型记录。公开仓库保留的 39 类分类权重由上述公开数据集训练而来；数据集与图像本身不随仓库分发（`backend/pests/` 下 **26 张**来自 PlantVillage 类公开数据集的测试样图除外，仅用于测试与本地演示；如数据集许可要求，可自行替换或移除）。
- **知识库**：65 条词条（53 种病害 + 12 种健康作物）由公开农业推广、科研与农药登记资料整理而来，逐条保留 `sources` 与修订说明；英文译稿与校验脚本随仓库，便于复核。
- **词条配图**：词条配图**不随本仓库分发**（仅保存在部署机/本机）；配图的来源与授权核对记录属于内部合规材料，不随公开仓库分发。
- **模型可视化图**（`docs/images/{pr_curve,confusion_matrix,training_results}.webp`）：由训练过程生成，不含用户数据。
- **UI 截图**（`docs/images/{farmer-home,farmer-detect-result,admin-dashboard,admin-ops-assistant}.webp`，4 张）：取自演示数据环境，账号为 `admin` / 演示用户，操作日志、评论、帖文均为演示内容；不含真实用户信息。

## 4. 用户数据与隐私

本仓库**不包含**任何真实用户数据：无数据库、无上传图片、无反馈截图、无日志、无备份；`docs/images/` 的界面截图与 `backend/pests/` 样图均为演示/测试数据。
代码/测试中的邮箱、IP、Token 等为占位符或测试专用合成值（如 `example.com`、`198.51.100.x`、`pw12345678`）。
线上站点公开展示的信息（域名、ICP 备案号、客服邮箱/电话）会出现在前端代码中——它们本来就是公开信息。

## 5. 免责声明

- 本项目用于学习、研究与演示用途，**不构成农业植保或农药使用建议**；实际用药请遵循当地植保部门指导与农药登记标签；
- 识别结果可能出错，**不得作为唯一决策依据**；模型指标与适用边界见 [docs/模型训练说明.md](docs/模型训练说明.md)；
- 代码按"现状"提供，不附带任何明示或暗示的担保（详见 LICENSE 第 15–17 条）。

## 6. 联系

- 代码/文档问题：请在本仓库开 Issue；
- 线上站点联系方式见页面页脚与「关于」页。
