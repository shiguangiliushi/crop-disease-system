# 定时任务安装（第 291 批；第 402 批补行业动态通知补发；第 404 批补资讯抓取；第 556 批对齐 Docker 部署）

这九件事**缺任何一件都是"安静的故障"**：不会有人来报错，但备份、校验、健康趋势、
孤儿图片清理、注销到期执行、定时新闻的订阅通知、异地备份、告警检查都会悄悄失效。

> **第 556 批：先看你是哪种部署**
> - **Docker Compose（线上当前用法）**：抄 [`crontab.docker.example`](./crontab.docker.example)；
>   命令是 `sudo -n docker compose exec -T backend python manage.py ...`，路径 `/home/ubuntu/app`。
> - **裸机（systemd + conda）**：抄 [`crontab.example`](./crontab.example)，路径 `/srv/...`。
>
> ⚠️ 两条铁律：**脚本一律 `/bin/bash` 显式调用**（不依赖执行位——`backup_offsite.sh`
> 曾在 git 里丢了 `+x`，cron 连续 6 天 `Permission denied`，异地备份等于没有）；
> **`sudo` 一律加 `-n`**（没有免密时立刻失败留痕，而不是挂住）。

| 任务 | 频率 | 作用 |
|---|---|---|
| `backend_backup` | 每日 02:30 | 备份数据库与 media |
| `backup_verify` | 每日 03:10 | 校验最新备份可解压、可读（备份没验证过 = 没备份） |
| `health_snapshot` | 每日 03:40 | 记一条健康快照，管理端「14 天趋势」靠它；缺的那天会画灰格 |
| `prune_media` | 每日 04:10 | 清理孤儿图片 |
| `backup_offsite` | 每日 04:20 | 把最近一份备份推到站外（COS/rsync）；**必须 `/bin/bash` 调用** |
| `prune_guests` | 每日 05:00 | 清理过期游客试用账号 |
| `purge_deletion_requests` | 每小时 | 执行注销冷静期到期的账号 |
| `notify_pending_news` | 每小时 | 补发"到点但还没发过通知"的行业动态订阅通知 |
| `run_alerts` | 每 10 分钟 | 告警检查（5xx、证书到期等）；证书检查就在这里面，**不单列 cron** |
| `fetch_news_feeds` | 每日 06:30（示例，默认注释） | 抓取 RSS/Atom 行业资讯，以**草稿**入库待审核 |

> **`notify_pending_news` 是干什么的**：定时发布（`published_at` 在未来）的新闻
> 到点时没有保存动作，不会触发"发布即通知"；定时发布的新闻靠它补发通知。
> 命令本身按 `Notification(news=..., type='news')` 判重，反复跑是幂等的。

> **`fetch_news_feeds` 是干什么的**：从 RSS 2.0 / Atom 订阅源抓行业资讯，条目一律
> 以 `is_published=False` 的**草稿**入库（再按 `external_url` / 标题去重，重复运行幂等），
> 由编辑在管理端审核后再发布。crontab 示例里的 URL 是占位，填真实订阅源后再取消注释；
> 想先看会抓哪些标题可以加 `--dry-run`，离线试跑可以用 `--file` 喂本地 XML。

## Windows

```powershell
# 管理员身份
powershell -ExecutionPolicy Bypass -File deploy\schedule\install_tasks.ps1
# 卸载
powershell -ExecutionPolicy Bypass -File deploy\schedule\install_tasks.ps1 -Uninstall
```

- 默认使用 `C:\Users\zhx\anaconda3\envs\crop_env\python.exe`，可用 `-Python` 覆盖；
- 日志写到 `deploy/schedule/logs/*.log`；
- 立即试跑：`schtasks /Run /TN CropDisease-backup`。

## Linux

```bash
crontab -e          # 粘贴 crontab.example 内容，按实际路径改 PY / APP / LOG
crontab -l          # 确认
```

## 验证是否真的在执行

```powershell
# 1) 任务是否存在
schtasks /Query /TN CropDisease-backup /V /FO LIST

# 2) 今天有没有留下产物
cd backend && python manage.py backup_verify   # 应报告"最新备份可读"

# 3) 健康趋势是否在长
#    管理端 → 系统健康 → 14 天趋势：有绿点说明快照任务在跑
```
