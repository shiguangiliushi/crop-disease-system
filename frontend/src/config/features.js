/**
 * 前端功能开关（第 498 批）
 * ============================================================================
 * ## 为什么需要这个开关
 *
 * 网站做 ICP 备案期间，**论坛（UGC 发帖/评论）不能对外展示** —— 备案要求里
 * 明确不允许"未备案先开交互社区"。代码不能删（审核过了要重新打开），所以做成开关：
 * 关掉时**前台入口与路由一起隐藏**，直接敲 `/forum` 地址也会被送回首页。
 *
 * ## 怎么用
 *
 * - 默认 **关闭**：`.env` 里没有 `VITE_FEATURE_FORUM`，或者不是 `true` 时就是关；
 * - 备案通过后打开：在 `frontend/.env.production`（或部署机 `.env`）写
 *   `VITE_FEATURE_FORUM=true`，然后重新 `npm run build`；
 * - 管理端不受影响：`/admin/content?tab=posts` 仍然可用（需要登录），
 *   备案审核看的是**不登录也能看到的前台**。
 *
 * ⚠️ 这是**构建期**变量（`import.meta.env`），不是运行时配置 —— 改了要重新构建。
 */

const truthy = (raw) => String(raw ?? '').trim().toLowerCase() === 'true';

/** 论坛（发帖 / 评论 / 版块 / 收藏 / 草稿）。备案期间为 false。 */
export const FEATURE_FORUM = truthy(import.meta.env.VITE_FEATURE_FORUM);

/**
 * 新闻/动态（`/news`、`/news/:id`）。备案期间为 false。
 *
 * 为什么也要关：发布新闻需要《互联网新闻信息服务许可证》，没有资质先挂着
 * "行业动态"栏目属于超范围经营，审核会直接卡。管理端的新闻管理页仍可用（需登录），
 * 打开后已发布的文章原样回来。
 */
export const FEATURE_NEWS = truthy(import.meta.env.VITE_FEATURE_NEWS);

/**
 * 专家咨询（`/consult`）。备案期间为 false。
 *
 * 为什么也要关：这是"在线问答/专家回复"式交互（农户提问、专家答复），
 * 备案审核会按交互式服务看待。农户侧的 AI 问答（`/assistant`）不受影响 ——
 * 那是模型自动回答，不是人的发帖。
 */
export const FEATURE_CONSULT = truthy(import.meta.env.VITE_FEATURE_CONSULT);

// ── 备案号（第 499 批）────────────────────────────────────────────────────
// 只在**真正拿到备案号之后**才显示。仓库里原来写死的是 `京ICP备XXXXXXXX号-1`
// 这种占位串 —— 备案没下来就挂着假号，比不挂更麻烦（审核会认为信息不实）。
// 通过后在 `frontend/.env.production` 里写：
//   VITE_ICP_NUMBER=粤ICP备2025xxxxxx号-1
//   VITE_POLICE_NUMBER=粤公网安备4403xxxxxxxxx号
const text = (raw) => String(raw ?? '').trim();

/** ICP 备案号（如 `粤ICP备2025xxxxxx号-1`）；空串表示未配置，页脚不显示 */
export const ICP_NUMBER = text(import.meta.env.VITE_ICP_NUMBER);

/** 公安联网备案号（如 `粤公网安备4403xxxxxxxxx号`）；空串表示不显示 */
export const POLICE_NUMBER = text(import.meta.env.VITE_POLICE_NUMBER);
