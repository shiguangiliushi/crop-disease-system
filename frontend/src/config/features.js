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
