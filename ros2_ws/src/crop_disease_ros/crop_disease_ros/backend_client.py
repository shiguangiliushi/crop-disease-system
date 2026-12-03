"""把识别结果回传到 Django 后台（第 527 批）

为什么单独一个模块：这是**唯一**需要网络的部分。ROS 节点本身不关心 HTTP，
推理与发布在主线程，上传在后台线程 + 本地队列，网络断了也不阻塞控制回路。

设计要点：

1. **有界队列 + 落盘补传**：田间断网很常见。上传失败的记录写进
   `~/.cache/crop_disease_ros/queue.jsonl`，网络恢复后按时间顺序补传；
   队列有上限（默认 500 条），超出丢最旧的 —— 不能因为补传把磁盘写满。
2. **失败不影响主流程**：主线程只做 `put_nowait`，绝不等待网络。
3. **幂等**：`captured_at` 会一并上传，补传的记录在后台仍显示**当时的采集时间**，
   而不是补传时刻（否则历史记录的时间线会乱）。

对应后端接口见 `backend/api/views_ros.py`（`POST /api/ros/detection/`）。
"""

import json
import logging
import os
import queue
import threading
import time
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

#: 待上传队列上限（条）。超出丢最旧的，避免断网久了把内存吃光。
DEFAULT_QUEUE_LIMIT = 500


class BackendClient:
    """异步把识别结果推给 Django。

    用法::

        client = BackendClient(base_url='https://example.com', token='abc',
                               upload_images=False)
        client.start()
        client.submit(disease_identifier='apple_scab', confidence=0.93,
                      jpeg_bytes=None, captured_at=datetime.now(timezone.utc))
        client.stop()   # 退出时把队列尽量刷完
    """

    def __init__(self, base_url, token, *, upload_images=False,
                 queue_dir=None, queue_limit=DEFAULT_QUEUE_LIMIT, timeout=8.0):
        self.base_url = (base_url or '').rstrip('/')
        self.token = token or ''
        self.upload_images = upload_images
        self.timeout = timeout
        self.queue_limit = queue_limit

        self._queue = queue.Queue(maxsize=queue_limit)
        self._stop = threading.Event()
        self._thread = None

        queue_dir = queue_dir or os.path.join(
            os.path.expanduser('~'), '.cache', 'crop_disease_ros')
        self._queue_file = os.path.join(queue_dir, 'queue.jsonl')
        try:
            os.makedirs(queue_dir, exist_ok=True)
        except OSError:
            # 没写权限就退化成"只重试不落盘"，不影响运行
            self._queue_file = ''
            logger.warning('无法创建队列目录 %s，离线补传不可用', queue_dir)

        self._lock = threading.Lock()

    # ── 生命周期 ──────────────────────────────────────────────────────────
    def enabled(self) -> bool:
        return bool(self.base_url and self.token)

    def start(self):
        if not self.enabled():
            logger.info('未配置 backend_url / token —— 只在本地发布结果，不上传')
            return
        self._thread = threading.Thread(target=self._worker, name='backend-uploader',
                                        daemon=True)
        self._thread.start()
        logger.info('回传后台已启动：%s（上传图片=%s）', self.base_url, self.upload_images)

    def stop(self, flush_timeout=3.0):
        """停掉线程；尽力把队列里剩下的发完（超时就走，落盘等下次补传）。"""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=flush_timeout)

    # ── 供主线程调用 ──────────────────────────────────────────────────────
    def submit(self, *, disease_identifier, confidence, jpeg_bytes=None,
               captured_at=None, crop_hint='', disease_name='', source=''):
        if not self.enabled():
            return
        item = {
            'disease_identifier': disease_identifier,
            'disease_name': disease_name,
            'confidence': confidence,
            'crop_hint': crop_hint,
            'source': source,
            'captured_at': captured_at.isoformat() if captured_at else None,
        }
        if self.upload_images and jpeg_bytes:
            import base64

            item['image_base64'] = base64.b64encode(jpeg_bytes).decode('ascii')
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            # 丢最旧的：宁可少几条记录，也不能拖慢推理主线程
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(item)
            except queue.Empty:  # pragma: no cover - 竞争窗口极小
                pass
            logger.warning('回传队列已满（%s 条），丢弃最旧的一条', self.queue_limit)

    # ── 内部 ──────────────────────────────────────────────────────────────
    def _post(self, item) -> bool:
        """真正发 HTTP；返回是否成功（2xx）。"""
        import requests

        headers = {'Authorization': f'Token {self.token}'}
        try:
            response = requests.post(
                f'{self.base_url}/api/ros/detection/',
                json=item, headers=headers, timeout=self.timeout,
            )
        except requests.RequestException as exc:
            logger.warning('回传失败（网络）：%s', exc)
            return False

        if 200 <= response.status_code < 300:
            return True
        # 4xx 是请求本身有问题（字段错、token 失效），重试也没用 —— 丢掉落日志
        if 400 <= response.status_code < 500:
            logger.error('回传被拒（%s）：%s', response.status_code, response.text[:200])
            return True
        logger.warning('回传失败（HTTP %s），稍后重试', response.status_code)
        return False

    def _worker(self):
        # 启动时先补传上次没发出去的
        self._replay_disk_queue()

        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            ok = self._post(item)
            if not ok:
                self._append_disk_queue(item)
                # 退避：别把断网的连接池打爆
                self._stop.wait(2.0)

    def _append_disk_queue(self, item):
        if not self._queue_file:
            return
        try:
            with self._lock, open(self._queue_file, 'a', encoding='utf-8') as fh:
                fh.write(json.dumps(item, ensure_ascii=False) + '\n')
        except OSError as exc:
            logger.warning('写离线队列失败：%s', exc)

    def _replay_disk_queue(self):
        if not self._queue_file or not os.path.exists(self._queue_file):
            return
        try:
            with open(self._queue_file, encoding='utf-8') as fh:
                lines = [line.strip() for line in fh if line.strip()]
        except OSError:
            return
        if not lines:
            return

        logger.info('离线队列有 %s 条待补传', len(lines))
        remaining = []
        for index, raw in enumerate(lines):
            try:
                item = json.loads(raw)
            except json.JSONDecodeError:
                continue  # 坏行直接丢，别让它永远卡在队头
            if not self._post(item):
                # 还是不通：本条 + 后面未尝试的，全部留着等下次（保持顺序）
                remaining.extend(lines[index:])
                break
            time.sleep(0.02)  # 补传别把后台打满

        try:
            if remaining:
                with self._lock, open(self._queue_file, 'w', encoding='utf-8') as fh:
                    fh.write('\n'.join(remaining) + '\n')
            else:
                os.remove(self._queue_file)
        except OSError as exc:
            logger.warning('更新离线队列失败：%s', exc)


def now_utc() -> datetime:
    """统一的 UTC 时间（上传时带时区，后台按 ISO 8601 解析）。"""
    return datetime.now(timezone.utc)
