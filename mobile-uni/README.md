# 移动端 · uni-app 版（第 232 批）

> 目标：**同一套代码出 H5 + 微信小程序 + Android/iOS APP**（现有 `mobile/` 的 Vant H5 保留不动）。
> 当前进度：**步骤 ①——骨架 + 登录 + 识别 + 结果三页，跑在 H5 上**。

> ⚠️ **当前状态（2026-12-20，第 637 批）：暂停维护 / experimental**。
> 线上 `/m/` 由 `mobile/`（Vant H5）提供，且已完成结果页三层、快捷提问、我的四指标与通知落点修复；
> `mobile-uni/` **尚未部署**（`/app/` 是桌面 SPA 回退），并存在复制求助、反馈附图、通知点击、
> 离线持久化、历史显式删除等差距。**团队目前只维护 `mobile/` 一套移动端**；只有明确需要
> 微信小程序 / APK / 原生分享 / 推送时，再以 `mobile/` 为基准把 parity 清单迁到此端（届时更新本节）。
> **未同步**的 Vant 改动（截至第 640 批）：637 结果页置信度分层/底部固定操作条/助手快捷提问/我的四指标、
> 638 通知点击标已读/助手回答受控 Markdown/首页 UA 分流与访问电脑版、640 农技资讯栏目文案；uni 端仍保留旧行为，
> 不要把它当作与 `/m/` 功能一致的版本。

## 为什么另起一份，而不是改 `mobile/`

微信小程序不允许加载任意 H5 页面，必须用它自己的框架写；Vant 4 依赖 DOM，在小程序里跑不了。
只要"小程序"这个需求成立，`mobile/`（Vant + vue-router）就没法直接复用 UI 层 —— 见
`旧 H5 → uni-app 迁移说明` 一节的对照表。

## 目录

```
mobile-uni/
├── index.html          H5 入口（uni-app 官方模板的 viewport 适配）
├── vite.config.js      端口 5175 + /api、/media 代理（只给 H5 开发用）
├── package.json        只装了 H5 / App 端依赖
├── docs/打包APK.md     出 APK 的两条路线与坑（HBuilderX 云打包 / 离线打包）
└── src/
    ├── App.vue         全局样式 + 启动固定落识别页（无身份则自动开游客试用，第 439 批）
    ├── main.js         uni-app 约定的 createApp()（必须返回 Pinia）
    ├── pages.json      页面路由（登录 / 识别 / 历史 / 我的 / 结果）
    ├── manifest.json   应用信息（小程序配置先留空，用到再填）
    ├── components/
    │   └── BottomNav.vue  底部导航（自定义，不用 tabBar：省图标资源 + 返回栈可控）
    ├── api/
    │   ├── api.js      登录、退出、识别
    │   ├── history.js  识别记录（分页 / 详情 / 删除）
    │   └── profile.js  我的页三个统计（失败兜底 0）
    ├── utils/
    │   ├── request.js  uni.request / uni.uploadFile 封装 + 401 统一处理
    │   └── config.js   运行时 API 地址（APP 里可改，见 docs/打包APK.md）
    ├── stores/auth.js  Pinia 登录态（uni.storage 版）
    └── pages/
        ├── login/      账号密码登录（APP 里多一行"服务器地址"）
        ├── detect/     拍照/相册 → 上传 → 识别
        ├── history/    识别记录列表（下拉刷新 / 上拉加载 / 长按删除）
        ├── mine/       我的（头像/角色/统计/关于/退出）
        └── result/     病害名/置信度/症状/防治（支持 `?id=` 从历史进入）
```

## 跑起来

```powershell
cd mobile-uni
npm install
npm run dev:h5        # http://127.0.0.1:5175
```

后端要先起来（`backend/` 里 `python manage.py runserver`，默认 8000），
H5 通过 vite 代理访问 `/api`、`/media`。

## 出 App 资源 / 打包 APK

```powershell
npm run build:app     # 产出 dist/build/app（HBuilderX 导入它再云打包）
```

**这台机器上没有 HBuilderX / JDK / Android SDK**（实测过），所以"出 APK"这一步
要到装好工具的机器上做。完整步骤与坑（HTTP 明文、包名、相机权限、服务器地址）见
[`docs/打包APK.md`](docs/打包APK.md)。

> APK 里没有 vite 代理：登录页底部「服务器」可填 `http://<电脑IP>:8000/api`
> （仅 APP 显示，存本地，换 Wi-Fi 不用重新打包）。

## 已经和现有 H5 对齐的约定

| 约定 | 说明 |
|---|---|
| 登录带 `device` | 登录时传 `device: 'app'`，与桌面 `web`、旧 H5 `mobile` 区分（第 231 批：每设备一张 token） |
| 上传字段名 `image` | 后端 `DetectView` 读的就是 `request.FILES['image']` |
| 401 统一处理 | `utils/request.js` 清 token + 回登录页，页面不各写一份（**游客除外**：清掉即可，下次进识别页自动重开试用，第 439 批） |
| 免登录试用 | 没有身份时识别页自动 `POST /api/guest/session/`（3 次/天，按 IP 计）；额度用尽后端回 **402**，页面提示注册而不是当成网络故障入补传队列 |
| 识别结果跨页传 | 存 `uni.setStorageSync('last_result')`，不走 URL（小程序 URL 有长度限制） |

## 旧 H5 → uni-app 迁移说明

| 现有 `mobile/` 的东西 | uni-app 里怎么做 |
|---|---|
| Vant 组件 | 换成 uni 内置组件（`view`/`text`/`button`/`input`/`image`），页面结构按 rpx 重写 |
| `axios` | `uni.request`（小程序没有 XHR） |
| `localStorage` | `uni.getStorageSync` / `setStorageSync` |
| `getUserMedia` 实时取景（`utils/camera.js`） | `uni.chooseImage` —— 小程序没有实时取景，这块**必然重写** |
| Canvas 分享卡（`utils/shareCard.js`） | `<canvas type="2d">` + `uni.canvasToTempFilePath`，暂未做 |
| IndexedDB 离线队列（`utils/offlineStorage.js`） | `uni.setStorage` 存文件路径，暂未做 |
| 图片压缩（`utils/image.js`） | `uni.compressImage`，暂未做 |

## 后续步骤

1. ✅ **骨架 + 登录 + 识别 + 结果（H5）**
2. ✅ **历史记录 / 我的**（下拉刷新、上拉加载、长按删除、从历史进详情、统计卡片）
3. 🟡 **Android APK**：`npm run build:app` 已能出资源包、配置与"服务器地址可改"已就绪；
   真正出 APK 需要在装了 HBuilderX 的机器上云打包（本机没有），见 `docs/打包APK.md`
4. ⏳ 微信小程序（需要 AppID + **HTTPS 备案域名**，真机预览就卡在这一步）
5. ⏳ iOS（需要 Apple 开发者账号）

## 已知限制（MVP 范围内的取舍）

- 只做了中文文案（现有 `mobile/` 有中英双语；uni-app 这版先保证功能跑通）；
- 没做图片压缩：`sizeType: ['compressed']` 交给系统压，超大图仍可能超过 5MB 上限；
- 没做离线队列：断网时直接提示重试；
- 没接"识别后追问助手"：后端 `/api/assistant/ask/` 已支持 `image`，可作下一步。
