# ROS 2 接入

> 一句话：**把识别模型做成 ROS 2 节点跑在机器人上，结果回传到现有 Django 后台**，
> 后台的「识别记录」里看到的就是机器人拍的图与结论。
>
> 后端接口在 [`api/views_ros.py`](../backend/api/views_ros.py)，
> ROS 包在 [`ros2_ws/src/crop_disease_ros/detector_node.py`](../ros2_ws/src/crop_disease_ros/crop_disease_ros/detector_node.py)。

## 一、整体结构

```
┌──────────────── 机器人（Jetson / 树莓派 / PC） ────────────────┐
│                                                                │
│  /camera/image_raw                                             │
│        │                                                       │
│        ▼                                                       │
│  ┌──────────────────────────┐                                  │
│  │ crop_disease_detector    │  YOLOv8n，本地推理（12~18 fps）   │
│  │ (ROS 2 节点)             │                                  │
│  └──────────┬───────────────┘                                  │
│             │                                                  │
│             ├──► /crop_disease/detection  (std_msgs/String JSON)│
│             ├──► /crop_disease/annotated  (sensor_msgs/Image，可选)│
│             │                                                  │
└─────────────┼──────────────────────────────────────────────────┘
              │  HTTPS POST /api/ros/detection/（可选，断网落盘补传）
              ▼
┌──────────────── 服务器（现有 Django + Nginx） ─────────────────┐
│  写入 DetectionHistory ──► 后台「识别记录」可见                │
│  关联病害百科词条（同一套 pest_lookup，和网页端一致）           │
└────────────────────────────────────────────────────────────────┘
```

**为什么不让机器人传图、服务器推理**：田间上行带宽不稳、流量贵，而机器人本身
就要实时结果（驱动喷头/导航）。所以推理在本地，服务器只存记录。

## 二、服务器侧（已就绪，无需改动）

| 接口 | 用途 |
|---|---|
| `POST /api/ros/detection/` | 回传一条识别结果（可带原图），写入识别记录 |
| `GET /api/ros/pests/` | 一次拉全量病害词条，机器人侧离线缓存 |

### 拿 Token（机器人用）

机器人不改用管理员账号，只用一个普通账号的 **设备 Token**：

```bash
# 方式 A：网页端登录后，浏览器控制台执行
localStorage.getItem('auth_token')      # 或 sessionStorage

# 方式 B：服务器上直接生成（脚本/CI 场景）
cd /home/ubuntu/app
sudo docker compose exec backend python manage.py shell -c "
from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
u = get_user_model().objects.get(username='robot01')
print(Token.objects.get_or_create(user=u)[0].key)
"
```

> 建议**单独建一个 `robot01` 账号**：这样后台能一眼看出"哪条记录来自机器人"，
> 也方便单独停用（不影响你的个人账号）。

### 接口字段

```http
POST /api/ros/detection/
Authorization: Token <token>
Content-Type: application/json

{
  "disease_identifier": "Apple___Apple_scab",   // 必填，词条标识符
  "confidence": 0.93,
  "crop_hint": "苹果",                          // 可选，帮助消歧
  "captured_at": "2026-12-03T10:00:00+08:00",  // 可选，离线补传时用
  "source": "robot-01"                          // 可选，只写日志
}
```

返回 `201`：

```json
{"status":"success","id":123,"matched":true,
 "pest":{"id":1,"name":"苹果黑星病","english_identifier":"apple_scab"},
 "confidence":0.93}
```

`matched=false` 表示百科里没有对应词条 —— **记录仍会保存**（与网页端一致）。

## 三、机器人侧：装与跑

### 3.1 环境

| 项 | 要求 |
|---|---|
| 系统 | Ubuntu 22.04（ROS 2 **Humble**）或 24.04（**Jazzy**） |
| ROS | `ros-humble-desktop`（或 `ros-jazzy-desktop`） |
| Python | 3.10（Humble）/ 3.12（Jazzy），系统 Python 即可 |
| 推理 | `pip install ultralytics`（会自动装 torch；Jetson 请用 JetPack 官方轮子） |

```bash
# ROS 与图像桥接（一定要用 apt 版 cv_bridge，pip 装不上）
sudo apt install ros-humble-cv-bridge ros-humble-vision-opencv python3-requests

# 推理库
pip3 install ultralytics
```

> **Jetson 注意**：不要直接 `pip install torch`，用 NVIDIA 为 JetPack 提供的轮子，
> 否则没有 CUDA 加速（会退化成 CPU 的 1~2 fps）。具体版本看 JetPack 版本对应的
> [pytorch-for-jetson](https://forums.developer.nvidia.com/t/pytorch-for-jetson/72048)。

### 3.2 建工作区并编译

```bash
mkdir -p ~/ros2_ws/src && cd ~/ros2_ws/src
# 从本仓库复制（或 git clone 后按需拷贝）
cp -r /path/to/crop-disease-system/ros2_ws/src/crop_disease_ros .

cd ~/ros2_ws
rosdep install --from-paths src --ignore-src -r -y     # 少哪个依赖它会告诉你
colcon build --symlink-install --packages-select crop_disease_ros
source install/setup.bash
```

### 3.3 放模型

```bash
mkdir -p ~/ros2_ws/models
cp /path/to/best.pt ~/ros2_ws/models/best.pt     # 仓库里没有权重（见 .gitignore）
```

### 3.4 启动

```bash
# ① 只在本机发布结果（不联网）
ros2 launch crop_disease_ros detector.launch.py \
    model_path:=$HOME/ros2_ws/models/best.pt \
    image_topic:=/camera/image_raw

# ② 同时回传后台
ros2 launch crop_disease_ros detector.launch.py \
    model_path:=$HOME/ros2_ws/models/best.pt \
    device:=cuda:0 \
    max_fps:=10.0 \
    backend_url:=https://www.shiguangiliushi.com \
    backend_token:=<设备 Token> \
    upload_images:=false \
    source:=robot-01
```

### 3.5 看结果

```bash
ros2 topic echo /crop_disease/detection          # JSON 结果
ros2 topic hz   /crop_disease/detection          # 实际出结果的频率
ros2 run rqt_image_view rqt_image_view           # 用 publish_annotated:=true 看标注图
```

## 四、参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `image_topic` | `/camera/image_raw` | 输入图像话题 |
| `model_path` | `models/best.pt` | 权重路径（建议绝对路径） |
| `device` | `cpu` | `cpu` / `cuda:0` |
| `conf_threshold` | `0.35` | 低于此值视为未识别 |
| `imgsz` | `640` | 推理分辨率 |
| `max_fps` | `5.0` | 限帧；多余帧直接丢（**不要**让它排队） |
| `publish_annotated` | `false` | 是否发布画框图（调试用，吃带宽） |
| `backend_url` | `''` | 空 = 不回传 |
| `backend_token` | `''` | 设备 Token |
| `upload_images` | `false` | 回传是否带原图（费流量） |
| `crop_hint` | `''` | 作物提示，帮助消歧 |
| `source` | `robot` | 机器人标识（进后台日志） |

## 五、发布的话题

`/crop_disease/detection`（`std_msgs/String`，内容为 JSON）：

```json
{"stamp":"2026-12-03T10:00:00.123456+08:00","detected":true,
 "disease_identifier":"Apple___Apple_scab","disease_name":"Apple___Apple_scab",
 "confidence":0.9312,"bbox":[320.5,180.0,512.0,430.5],
 "image_size":[1280,720],"inference_ms":41.2}
```

没识别到时也会发一条 `{"detected": false, ...}` —— 下游据此继续动作，
而不是"等消息等到超时"。

## 六、断网怎么办

- 推理与发布**始终在本地进行**，断网不影响机器人动作；
- 回传失败的记录写进 `~/.cache/crop_disease_ros/queue.jsonl`（上限 500 条），
  网络恢复后自动按顺序补传，**采集时间不变**（用 `captured_at` 传回去）；
- 队列满了丢最旧的 —— 宁可少几条记录，也不让磁盘写满。

## 七、常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `ModuleNotFoundError: cv_bridge` | 用 pip 装了 cv_bridge | 卸掉，改 `sudo apt install ros-humble-cv-bridge` |
| 启动即报"模型文件不存在" | 相对路径按工作目录解析 | 用绝对路径 `model_path:=$HOME/ros2_ws/models/best.pt` |
| 只有 1~2 fps | CPU 推理 | Jetson 用 `device:=cuda:0`；或降 `imgsz:=416` |
| 后台里看不到记录 | `backend_url`/`backend_token` 为空或 token 失效 | 先 `ros2 param get /crop_disease_detector backend_url`，再看节点日志 |
| 后台记录时间不对 | 机器人时钟没同步 | `sudo timedatectl set-ntp true`；离线补传用 `captured_at` 已处理 |
| 匹配不到病害词条 | 模型输出名与百科词条名不一致 | 后台「病害百科」里看 `english_identifier`，必要时在 `pest_lookup` 加别名 |
| `numpy` 版本冲突 | ROS 的 numpy 与 ultralytics 要求不同 | 优先用系统 numpy；Jetson 上用 JetPack 自带的 |

## 八、这套接入的边界

| 做了 | 没做 |
|---|---|
| 识别结果入库、后台可见 | 机器人**动作**控制（喷药/导航）—— 那属于机器人侧，本项目不碰 |
| 断网补传、时间修正 | 多机器人并发调度（目前靠 `source` 字段区分日志） |
| 词条全量下发（离线用） | 视频流回传（田间不现实） |

如果后续要做"识别结果直接驱动喷头"，建议在机器人侧订阅 `/crop_disease/detection`，
自己实现**阈值 + 去抖 + 急停**三件事 —— 不要把这个逻辑放进识别节点，
识别节点的职责应当保持"只报告看到什么"。
