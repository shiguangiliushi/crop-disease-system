"""ROS 2 病害识别节点（第 527 批）

============================================================================
数据流
============================================================================

    /camera/image_raw ──► CropDiseaseDetector ──► /crop_disease/detection  (JSON)
                              │                   /crop_disease/annotated  (可选，标注图)
                              │
                              └──► POST /api/ros/detection/  （可选，回传 Django 入库）

============================================================================
为什么推理放在机器人侧
============================================================================

田间的网络回传视频流不现实（4G 上行不稳、流量贵），而且机器人要**实时**结果来
决定喷不喷药。所以推理必须在本地，服务器只负责存记录与展示。

一台 Jetson Orin Nano 上 YOLOv8n（本项目 3.02M 参数）实测约 12~18 fps；
树莓派 4B 纯 CPU 约 1~2 fps —— 够用，因为喷药不需要 30 fps。

============================================================================
参数（全部可用 `--ros-args -p name:=value` 覆盖）
============================================================================

| 参数 | 默认 | 说明 |
|---|---|---|
| `image_topic` | `/camera/image_raw` | 输入图像话题 |
| `model_path` | `models/best.pt` | YOLO 权重；不存在时报清晰错误而不是崩 |
| `device` | `cpu` | `cpu` / `cuda:0` |
| `conf_threshold` | `0.35` | 低于此值视为"没识别到"，不发结果 |
| `imgsz` | `640` | 推理分辨率（越大越准越慢） |
| `max_fps` | `5.0` | 限帧：超出的帧直接丢弃，避免队列堆积 |
| `publish_annotated` | `false` | 是否发布画了框的图（调试用，吃带宽） |
| `backend_url` | `''` | 后台地址，如 `https://www.shiguangliushi.com`；空=不回传 |
| `backend_token` | `''` | 设备 Token（后台登录后拿到的那个） |
| `upload_images` | `false` | 回传时是否带原图（带的话后台能看"当时的画面"） |
| `crop_hint` | `''` | 作物提示，帮助消歧（如 `苹果`） |
| `source` | `robot` | 机器人标识，写进后台日志便于排障 |

============================================================================
发布的话题
============================================================================

`/crop_disease/detection`（`std_msgs/String`，内容是 JSON）::

    {
      "stamp": "2026-12-03T10:00:00.123456+08:00",
      "detected": true,
      "disease_identifier": "Apple___Apple_scab",
      "disease_name": "Apple___Apple_scab",
      "confidence": 0.9312,
      "bbox": [x1, y1, x2, y2],          // 像素坐标，原图尺寸
      "image_size": [width, height],
      "inference_ms": 41.2
    }

识别不到时不发空结果，而是发 `{"detected": false, ...}` —— 下游可以据此
"继续前进"而不是傻等（导航节点最怕的是没有消息而不是坏消息）。
"""

import json
import time
from datetime import datetime

import rclpy
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image
from std_msgs.msg import String

from .backend_client import BackendClient


class CropDiseaseDetector(Node):
    """订阅相机图像、本地推理、发布结果（可选回传后台）。"""

    def __init__(self):
        super().__init__('crop_disease_detector')

        # ── 参数 ────────────────────────────────────────────────────────
        self.declare_parameter('image_topic', '/camera/image_raw')
        self.declare_parameter('model_path', 'models/best.pt')
        self.declare_parameter('device', 'cpu')
        self.declare_parameter('conf_threshold', 0.35)
        self.declare_parameter('imgsz', 640)
        self.declare_parameter('max_fps', 5.0)
        self.declare_parameter('publish_annotated', False)
        self.declare_parameter('backend_url', '')
        self.declare_parameter('backend_token', '')
        self.declare_parameter('upload_images', False)
        self.declare_parameter('crop_hint', '')
        self.declare_parameter('source', 'robot')

        image_topic = self.get_parameter('image_topic').value
        self.model_path = self.get_parameter('model_path').value
        self.device = self.get_parameter('device').value
        self.conf = float(self.get_parameter('conf_threshold').value)
        self.imgsz = int(self.get_parameter('imgsz').value)
        self.max_fps = max(0.1, float(self.get_parameter('max_fps').value))
        self.publish_annotated = bool(self.get_parameter('publish_annotated').value)
        self.upload_images = bool(self.get_parameter('upload_images').value)
        self.crop_hint = str(self.get_parameter('crop_hint').value or '')
        self.source = str(self.get_parameter('source').value or 'robot')

        # ── 模型（延迟加载：没装 torch 也能先 `ros2 topic list` 看看其它话题） ──
        self.model = None
        self.bridge = None
        self._load_model()

        # ── 通信 ────────────────────────────────────────────────────────
        # 相机流用 BEST_EFFORT：丢几帧无所谓，攒着反而延迟越来越大
        camera_qos = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=2,
        )
        self.subscription = self.create_subscription(
            Image, image_topic, self._on_image, camera_qos)

        self.detection_pub = self.create_publisher(String, '~/detection', 10)
        self.annotated_pub = (
            self.create_publisher(Image, '~/annotated', 2)
            if self.publish_annotated else None
        )

        # ── 回传 ────────────────────────────────────────────────────────
        self.backend = BackendClient(
            base_url=self.get_parameter('backend_url').value,
            token=self.get_parameter('backend_token').value,
            upload_images=self.upload_images,
        )
        self.backend.start()

        # ── 统计 ────────────────────────────────────────────────────────
        self._last_infer_at = 0.0
        self._frames = 0
        self._inferred = 0
        self._confidence_sum = 0.0
        self._stats_timer = self.create_timer(10.0, self._log_stats)

        self.get_logger().info(
            f'病害识别节点已启动：topic={image_topic} model={self.model_path} '
            f'device={self.device} conf>={self.conf} max_fps={self.max_fps}'
        )

    # ── 初始化 ──────────────────────────────────────────────────────────
    def _load_model(self):
        import os

        if not os.path.exists(self.model_path):
            raise FileNotFoundError(
                f'模型文件不存在：{self.model_path}\n'
                '把训练好的 best.pt 放到该路径，或用 -p model_path:=/abs/path/best.pt 指定'
            )

        from cv_bridge import CvBridge

        self.bridge = CvBridge()

        from ultralytics import YOLO

        load_start = time.monotonic()
        self.model = YOLO(self.model_path)
        self.get_logger().info(
            f'模型加载完成（{time.monotonic() - load_start:.1f}s），'
            f'类别数={len(self.model.names)}'
        )

        # 预热一次：第一次推理会初始化算子，不预热的话第一帧要等好几秒
        try:
            import numpy as np

            self.model.predict(
                np.zeros((self.imgsz, self.imgsz, 3), dtype=np.uint8),
                imgsz=self.imgsz, device=self.device, verbose=False,
            )
            self.get_logger().info('模型预热完成')
        except Exception as exc:  # noqa: BLE001 - 预热失败不影响后续推理
            self.get_logger().warning(f'模型预热失败（可忽略）：{exc}')

    # ── 主回调 ──────────────────────────────────────────────────────────
    def _on_image(self, msg: Image):
        now = time.monotonic()
        # 限帧：相机 30fps、推理 5fps 时，其余 25 帧直接丢（不要排队，排队=延迟增长）
        if now - self._last_infer_at < 1.0 / self.max_fps:
            return
        self._last_infer_at = now
        self._frames += 1

        try:
            frame = self.bridge.imgmsg_to_cv2(msg, desired_encoding='bgr8')
        except Exception as exc:  # noqa: BLE001
            self.get_logger().error(f'图像转换失败：{exc}')
            return

        started = time.monotonic()
        try:
            results = self.model.predict(
                frame, conf=self.conf, imgsz=self.imgsz,
                device=self.device, verbose=False,
            )
        except Exception as exc:  # noqa: BLE001
            self.get_logger().error(f'推理失败：{exc}')
            return
        inference_ms = (time.monotonic() - started) * 1000.0

        detection = self._build_detection(results, frame, inference_ms)
        self._publish(detection, frame, results)

        if detection['detected']:
            self._inferred += 1
            self._confidence_sum += detection['confidence']
            self._maybe_upload(detection, frame)

    def _build_detection(self, results, frame, inference_ms: float):
        height, width = frame.shape[:2]
        stamp = datetime.now().astimezone().isoformat()

        base = {
            'stamp': stamp,
            'detected': False,
            'disease_identifier': '',
            'disease_name': '',
            'confidence': 0.0,
            'bbox': [],
            'image_size': [width, height],
            'inference_ms': round(inference_ms, 2),
        }

        if not results:
            return base
        result = results[0]
        boxes = getattr(result, 'boxes', None)
        if boxes is None or len(boxes) == 0:
            return base

        # 取置信度最高的那个框（喷药场景一次只处理一个病斑最稳）
        best = max(boxes, key=lambda b: float(b.conf[0]))
        cls_id = int(best.cls[0])
        raw_name = str(self.model.names.get(cls_id, cls_id))
        bbox = [round(float(v), 1) for v in best.xyxy[0].tolist()]

        base.update({
            'detected': True,
            'disease_identifier': raw_name,
            'disease_name': raw_name,
            'confidence': round(float(best.conf[0]), 4),
            'bbox': bbox,
        })
        return base

    def _publish(self, detection, frame, results):
        message = String()
        message.data = json.dumps(detection, ensure_ascii=False)
        self.detection_pub.publish(message)

        if self.annotated_pub is None or not detection['detected']:
            return
        try:
            annotated = results[0].plot()  # BGR ndarray
            self.annotated_pub.publish(
                self.bridge.cv2_to_imgmsg(annotated, encoding='bgr8'))
        except Exception as exc:  # noqa: BLE001
            self.get_logger().warning(f'标注图发布失败：{exc}')

    def _maybe_upload(self, detection, frame):
        jpeg_bytes = None
        if self.upload_images:
            import cv2

            ok, buffer = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
            if ok:
                jpeg_bytes = buffer.tobytes()

        self.backend.submit(
            disease_identifier=detection['disease_identifier'],
            disease_name=detection['disease_name'],
            confidence=detection['confidence'],
            jpeg_bytes=jpeg_bytes,
            captured_at=datetime.now().astimezone(),
            crop_hint=self.crop_hint,
            source=self.source,
        )

    def _log_stats(self):
        if self._frames == 0:
            return
        avg = self._confidence_sum / self._inferred if self._inferred else 0.0
        self.get_logger().info(
            f'近 10 秒：收到 {self._frames} 帧，识别到病害 {self._inferred} 次，'
            f'平均置信度 {avg:.3f}'
        )
        self._frames = 0
        self._inferred = 0
        self._confidence_sum = 0.0

    def destroy_node(self):
        # 尽力把待回传的刷出去（超时就落盘，下次启动补传）
        try:
            self.backend.stop()
        finally:
            super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = None
    try:
        node = CropDiseaseDetector()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node is not None:
            node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
