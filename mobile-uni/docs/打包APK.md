# 打包 Android APK（步骤 ②）

> 目标：把 `mobile-uni/` 打成**能装在自己手机上**的 APK —— 不需要上架、不需要域名，
> 只要手机和电脑在同一个 Wi-Fi，连 `http://<电脑IP>:8000` 就能用。
>
> 现状（2026-12-15）：**代码侧已就绪**，`npm run build:app` 能产出 App 资源包
> （App 资源已用最新 `src/` 重新构建，含 `usesCleartextTraffic`）；
> **HBuilderX 已装**：`<HBuilderX>\HBuilderX.exe`（5.39）。
> 还差最后一步：在 HBuilderX 里点一次云打包（需要你的 DCloud 账号，见下）。

## 一、代码侧已经做完的部分

| 事 | 状态 |
|---|---|
| App 资源构建 | `npm run build:app` → `dist/build/app/`（2026-12-15 已重建，对齐最新 `src/`） |
| 相机/存储/网络权限 | `src/manifest.json` 的 `app-plus.distribute.android.permissions` 已声明 |
| Android 明文 HTTP | `src/manifest.json` 已加 `"usesCleartextTraffic": true`（Android 9+ 必需，见第四节） |
| 包信息 | `manifest.json`：名称「农作物病害识别」、版本 1.0.0 / 100 |
| **服务器地址可运行时修改** | 登录页底部「服务器」一行（**仅 APP 显示**，`#ifdef APP-PLUS`）：点开填 `http://192.168.1.20:8000/api`，存 `uni.storage`，换 Wi-Fi 不用重新打包 |
| 条件编译验证 | App 包里有「服务器设置」，H5 产物里没有（已 grep 确认） |

> 为什么要有"服务器地址可改"：没有域名时 APK 只能连局域网 IP，而电脑 IP 会随网络变化。
> 写死在包里的话，每换一次网络就得重新打一次包。

## 二、路线 A：HBuilderX 云打包（推荐，最省事）

> 打包前先确认资源是最新的（改了 `src/` 之后必须重跑，否则打出来的是旧代码）：
>
> ```powershell
> cd <repo>\mobile-uni
> npm run build:app
> ```
>
> 成功标志：`DONE Build complete.`，且命令行提示「运行方式：打开 HBuilderX, 导入 dist\build\app 运行」。

1. 打开 **`<HBuilderX>\HBuilderX.exe`**（标准版即可）
2. **登录 DCloud 账号**（右上角头像 → 登录；没有就免费注册。云打包有免费额度）
3. 菜单 **文件 → 导入 → 从本地目录导入**，选：
   `<repo>\mobile-uni\dist\build\app`
   - 若提示"未配置 appid" → 点确认，让 HBuilderX 自动生成一个 DCloud appid
   - 这一步会写回**导入目录里那份 `manifest.json`**（即 `dist/build/app/manifest.json`）
   - ⚠️ 该文件是构建产物：**以后重跑 `npm run build:app` 会把 appid 清回空**。
     一旦拿到 appid，建议同时抄进 `src/manifest.json` 的 `"appid"`，再重跑构建，
     这样产物和源码都带 appid、不用每次重新获取。
4. 右键项目 → **发行 → 原生App-云打包**，选择：
   - 平台：只勾 **Android**（iOS 要证书/描述文件，演示不用）
   - 证书：**使用 DCloud 老版证书** 或 **勾选"自动生成证书"**（自用/演示足够；别用于上架）
   - 包名：填一个唯一的，例如 `com.cropcare.app`（**不是** manifest 里的 appid）
   - 明文 HTTP 已在 `manifest.json` 里写好 `usesCleartextTraffic: true`；
     若 HBuilderX 的 Android 设置里有"允许 http 明文"开关也一并勾上（双保险）
   - 其它：默认即可
5. 等 1~3 分钟 → 下载 APK → 传到手机安装
   （Android 会提示"未知来源安装"，允许即可）
6. **首次打开** → 登录页底部「服务器」→ 填 `http://<电脑IP>:8000/api`
   （手机与电脑必须在同一 Wi-Fi；后端要监听 `0.0.0.0:8000`，见第四节 2）

### 打不开/找不到"发行"菜单时

- 确认导入的是 `dist/build/app` 这个**目录**（里面有 `manifest.json`、`app-service.js`、
  `pages/`、`__uniappview.html`），不是它的父目录 `dist/build`；
- HBuilderX 首次打包 App 会提示安装「App 打包」相关插件，点安装等它下完；
- 仍不行就升级 HBuilderX 到最新版（云打包格式跟随 HBuilderX 版本）。

## 三、路线 B：离线打包（要 Android Studio，约 4 GB 依赖）

适合"不想用云打包 / 要自己控制签名"的情况：

1. 装 **JDK 17** + **Android Studio**（含 Android SDK）
2. 下载 **uni-app 离线打包 SDK**：<https://nativesupport.dcloud.net.cn/AppDocs/download/android>
3. 用 Android Studio 打开 SDK 里的 `HBuilder-Integrate-AS` 工程，把
   `mobile-uni/dist/build/app` 整个目录拷进 `app/src/main/assets/apps/<appid>/www/`，
   并修改 `dcloud_control.xml` 里的 appid 与工程 `applicationId`
4. 补一条明文 HTTP（见下）后 **Build → Generate Signed Bundle / APK**

> 离线方案步骤多、版本耦合强；**只为演示的话走路线 A**。

## 四、必须注意的坑

### 1. Android 9+ 默认禁止 HTTP 明文

后端现在只有 `http://`（没有 HTTPS 域名），而 Android 从 9 起默认拒绝明文流量 ——
不处理的话 APK 里所有请求都会失败，表现是"网络连接失败"。

- 云打包：**已在 `src/manifest.json` 的 `app-plus.distribute.android` 写好
  `"usesCleartextTraffic": true`**（2026-12-15 加，构建产物里已确认带上）。
  HBuilderX 的 **App 其它设置 → Android 设置**里若有"允许 http 明文请求"开关，
  一并勾上作双保险（不同版本位置略有差别）
- 离线打包：`AndroidManifest.xml` 的 `<application>` 上加 `android:usesCleartextTraffic="true"`

### 2. 后端要监在 `0.0.0.0`，不是 `127.0.0.1`

```powershell
cd backend
python manage.py runserver 0.0.0.0:8000
```

`127.0.0.1` 只有本机能访问，手机连不上。Windows 防火墙还要放行 8000
（仓库根有 `fix_lan_firewall.ps1`，以管理员运行）。

### 3. 登录页先填服务器地址

APK 第一次打开 → 登录页底部「服务器」→ 填 `http://<电脑IP>:8000/api` → 再登录。
（H5 走 vite 代理，不需要这一步。）

### 4. 相机权限

首次点"拍照"会弹权限申请；拒绝后要进系统设置里手动开，否则只能从相册选。

## 五、装上之后测什么（验收清单）

- [ ] 登录（用 `admin` 或普通账号）→ 进识别页
- [ ] **拍照**识别（真机相机）→ 结果页显示病害名 / 置信度 / 防治
- [ ] 从相册选图识别
- [ ] 切到别的 App 再回来，登录态还在（`uni.storage` 没丢）
- [ ] 断网时点识别 → 有可读的失败提示，不是白屏
- [ ] 服务器地址改成错误 IP → 登录失败提示明确，再改回来能恢复

## 六、边界

- 我这边**不能**替你点 HBuilderX 的图形界面，也不能用你的 DCloud 账号做云打包；
- 但"资源包已经能构建出来、配置与条件编译都在"这件事我验证过了：
  `npm run build:app` 输出 `dist/build/app`，App 包里确实带上了「服务器设置」，
  且 `dist/build/app/manifest.json` 已含 `usesCleartextTraffic: true`。
- 2026-12-15：HBuilderX 已装（`<HBuilderX 安装目录>`），App 资源已用最新
  `src/` 重建；剩下只有「在 HBuilderX 里导入 → 云打包」这一步需要你点。
