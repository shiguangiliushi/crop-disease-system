import os
import sys
import time
import torch
import tempfile
import base64
import logging
import threading
import numpy as np
from io import BytesIO
from PIL import Image
from django.conf import settings
from django.utils import timezone  # 第 449 批：记录预热时间
from ultralytics import YOLO

# 确保torch使用CPU（如果需要）
if not torch.cuda.is_available():
    torch.set_num_threads(4)  # 限制CPU线程数以减少内存使用

# 配置日志
logger = logging.getLogger(__name__)

#: 检测模型懒加载的互斥锁与"已失败"标记（第 537 批）
#:
#: 为什么需要：`apps.ready()` 的后台预热在 gunicorn worker 里**可能没能把检测模型
#: 装上**（实测 API 返回 leaves=0，而新开进程 shell 里 leaves=8）。与其猜原因，
#: 不如"用到时确保加载"，并让失败只发生一次、留下明确日志。
_DETECT_LOAD_LOCK = threading.Lock()
_DETECT_LOAD_FAILED = False

#: 模型加载 / 预热的互斥锁（第 113 批）
#:
#: 为什么需要它：第 113 批把启动预热改成**后台线程**（它原来同步跑，
#: 会让服务在 30 秒里完全不监听端口，甚至卡住起不来 —— 见 `apps.py` 的说明）。
#: 于是出现了新的并发窗口：**预热线程刚起来的那一瞬间，正好来了一个识别请求**，
#: 两边会同时去走 `YOLO(model_path)`。
#:
#: 后果不是"慢一点"，而是：加载两份 6MB 权重（内存翻倍）、
#: 两个 torch 前向同时跑（CPU 抢线程、都变慢），
#: 而且在极端情况下 torch 的延迟初始化不是线程安全的。
#:
#: 用一把模块级锁把"加载并预热"串起来：后来者等前面做完，直接复用已就绪的模型。
_WARMUP_LOCK = threading.Lock()


def _cjk_font_path() -> str:
    """
    找一个**有中文字形**的字体文件（第 159 批）。

    ultralytics 的 `plot()` 默认用 `Arial` —— 画中文会出方框或干脆空白，
    所以标注图上的中文标签必须配中文字体。找不到就返回空串，调用方退回 Arial。
    """
    candidates = [
        r'C:\Windows\Fonts\msyh.ttc',      # 微软雅黑（Win7+ 自带）
        r'C:\Windows\Fonts\simhei.ttf',    # 黑体
        r'C:\Windows\Fonts\simsun.ttc',    # 宋体
        # 第 628 批：镜像里装了 fonts-wqy-zenhei（见 Dockerfile）；标注图中文标签用它。
        # PDF 报告由前端 jsPDF 生成，不走这里。
        '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',          # 文泉驿正黑（Debian/Ubuntu）
        '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc',        # 文泉驿微米黑（备选）
        '/System/Library/Fonts/PingFang.ttc',                     # macOS
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return ''


def _prepare_chinese_labels(result) -> str:
    """
    把标注图上要画的类名换成中文，并返回该用的字体（第 159 批）。

    用户报的"识别结果显示英文病害名"，除了界面文字，**图片上烧进去的那行**也是英文
    （`Apple___Apple_scab 0.99`）。`plot()` 是照 `result.names` 画的，
    所以这里先把要画的类的名字替换成词条里的中文名。

    ⚠️ 只替换**本次真的画出来的那几个类**（通常就一个），不做全表替换：
    每次 `find_pest_info` 都会取一遍词条表，没必要为没画的类付这个开销。

    失败一律吞掉（返回 Arial）：中文标签是锦上添花，不能影响识别本身。
    """
    try:
        from .pest_lookup import find_pest_info

        names = getattr(result, 'names', None)
        boxes = getattr(result, 'boxes', None)
        if not isinstance(names, dict) or boxes is None or boxes.cls is None:
            return 'Arial'

        #: ⚠️ 第 223 批：**必须在副本上改，不能就地改 `names`**。
        #:
        #: `result.names` 与 `model.names` 常常是同一个 dict —— 就地改等于把模型自己的
        #: 类名表改成了中文。于是**下一次**识别拿到的"类名"就是 `马铃薯晚疫病` 这种中文，
        #: `find_pest_info` 查不到词条（它只认英文标识符），这条历史记录就**丢掉了病害关联**。
        #:
        #: 日志实证（同一进程连续两次识别同一张图）：
        #:     第 1 次  检测结果: Potato___Late_blight  → 匹配成功
        #:     第 2 次  检测结果: 马铃薯晚疫病           → 匹配失败 → 关联病害：无
        #:
        #: 这是"为了给标注图换个中文标签"污染了识别结果本身 —— 一个典型的
        #: **副作用越界**：只该影响画图，不该影响数据。
        patched = dict(names)
        replaced = False
        for class_index in {int(value) for value in boxes.cls.tolist()}:
            raw_name = names.get(class_index)
            if not raw_name:
                continue
            pest, _note = find_pest_info(raw_name)
            if pest:
                patched[class_index] = pest.name
                replaced = True
        if not replaced:
            return 'Arial'
        result.names = patched      #: 只换这一份副本给 plot() 用
        return _cjk_font_path() or 'Arial'
    except Exception as exc:  # noqa: BLE001
        logger.warning(f'标注图中文标签不可用（退回英文）：{exc}')
        return 'Arial'


#: 第 449 批：预热状态（管理端「模型信息卡」显示"是否已加载 / 最近一次预热"）。
#: 放在模块级而不是实例上：**不能为了看一眼状态就把模型加载一遍** ——
#: `AIService.__new__` 会真的读权重（几百 MB），在健康页上触发它是灾难。
_WARMED_UP_AT = None
_LAST_LOAD_SECONDS = None


class AIService:
    _instance = None
    model = None
    #: 第 535 批：可选的叶片检测模型（为空则只跑整图分类）
    detect_model = None
    #: 第 564 批：可选的**逐叶分类器**（在裁图上训练的那一份）
    leaf_model = None
    #: 逐叶分类器加载失败标记（每进程只尝试一次，避免每次请求读盘）
    _leaf_load_failed = False

    # ⚠️ 第 219 批：这份手写列表**只是兜底**，正常路径读的是权重里的 `names`。
    #
    # 它曾经导致一个真实的错位 bug：这里只有 38 条、**漏了 index 4 的
    # `Background_without_leaves`**，而模型有 39 类 → 从 index 4 起全部错位一位，
    # 于是"健康番茄"的图片会显示成"番茄晚疫病"（框上却写着健康番茄）。
    #
    # 现在两条防线：
    #   ① `predict()` 优先用 `results[0].names`（与权重一起训练出来的，唯一权威）；
    #   ② 这份列表**已补齐到 39 条并与模型顺序一致**，万一权重里没有 `names`，
    #      兜底结果也是对的。
    #
    # 🔧 以后换模型，**先看权重里的 `names`**，再回来同步这份列表
    #    （`python manage.py check_model_labels` 会直接比对并报出差异，见第 219 批）。
    class_names = [
        'Apple___Apple_scab', 'Apple___Black_rot', 'Apple___Cedar_apple_rust', 'Apple___healthy',
        #: ⚠️ 这一条以前漏了，是那次错位 bug 的起点，别删
        'Background_without_leaves',
        'Blueberry___healthy', 'Cherry___healthy', 'Cherry___Powdery_mildew',
        'Corn___Cercospora_leaf_spot Gray_leaf_spot', 'Corn___Common_rust', 'Corn___healthy',
        'Corn___Northern_Leaf_Blight', 'Grape___Black_rot', 'Grape___Esca_(Black_Measles)',
        'Grape___healthy', 'Grape___Leaf_blight_(Isariopsis_Leaf_Spot)',
        'Orange___Haunglongbing_(Citrus_greening)', 'Peach___Bacterial_spot', 'Peach___healthy',
        'Pepper,_bell___Bacterial_spot', 'Pepper,_bell___healthy', 'Potato___Early_blight',
        'Potato___healthy', 'Potato___Late_blight', 'Raspberry___healthy', 'Soybean___healthy',
        'Squash___Powdery_mildew', 'Strawberry___healthy', 'Strawberry___Leaf_scorch',
        'Tomato___Bacterial_spot', 'Tomato___Early_blight', 'Tomato___healthy', 'Tomato___Late_blight',
        'Tomato___Leaf_Mold', 'Tomato___Septoria_leaf_spot',
        'Tomato___Spider_mites Two-spotted_spider_mite', 'Tomato___Target_Spot',
        'Tomato___Tomato_mosaic_virus', 'Tomato___Tomato_Yellow_Leaf_Curl_Virus'
    ]

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(AIService, cls).__new__(cls)
            try:
                # 使用相对路径，避免路径问题
                model_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'newmodels', 'best.pt')
                # 如果newmodels目录下没有，则尝试models目录
                if not os.path.exists(model_path):
                    model_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models', 'best.pt')
                logger.info(f"尝试从以下位置加载模型: {model_path}")

                if not os.path.exists(model_path):
                    error_msg = f"模型文件不存在: {model_path}"
                    logger.error(error_msg)
                    return cls._instance

                file_size = os.path.getsize(model_path) / (1024 * 1024)
                logger.info(f"模型文件大小: {file_size:.2f} MB")

                # 记录模型文件大小，但不限制最小大小
                if file_size < 5:  # 保留一个基本的大小检查，防止空文件
                    error_msg = f"模型文件大小异常: {file_size:.2f} MB，可能已损坏"
                    logger.error(error_msg)
                    return cls._instance

                try:
                    # ⚠️ 第 107 批：这行注释原来写"清除torch hub缓存"，但
                    #    `torch.hub.set_dir()` **不清缓存**，它只是改下载目录。
                    #    真实意图是：别让 ultralytics/torch 往**应用目录**里写权重缓存
                    #    （只读部署、容器、以及"跑完发现多出一堆文件"都会中招），
                    #    统一丢到系统临时目录。已按实际行为改写注释。
                    torch.hub.set_dir(tempfile.gettempdir())
                    logger.info("torch hub 下载目录已指向临时目录（避免写入应用目录）")

                    # 使用YOLOv8接口加载模型
                    logger.info("开始加载YOLOv8模型...")
                    cls.model = YOLO(model_path)
                    logger.info(f"成功从 {model_path} 加载YOLOv8模型")
                    
                    # 测试模型是否可以预测
                    test_img = torch.zeros((1, 3, 640, 640))  # 创建一个测试张量
                    cls.model(test_img, verbose=False)  # 只验证能跑通，输出不用
                    logger.info("模型预测测试成功")
                    
                except Exception as e:
                    logger.error(f"加载YOLOv8模型时出错: {str(e)}", exc_info=True)
                    logger.error("详细错误信息:", exc_info=True)
                    return cls._instance

                cls._load_detect_model()
                logger.info("模型加载成功")
                return cls._instance

            except Exception as e:
                error_msg = f"AI服务初始化失败: {str(e)}"
                logger.error(error_msg, exc_info=True)
                cls.model = None
                cls._instance = None  # 确保下次可以重试
                return None
                
        return cls._instance

    @classmethod
    def ensure_detect_model(cls):
        """确保检测模型已加载（配置了路径却还没加载时补一次）。

        每进程**最多尝试一次失败**：权重缺失/损坏时只打一条 WARNING，之后直接返回
        None，避免每个识别请求都去读一次硬盘、刷一屏同样的日志。
        """
        global _DETECT_LOAD_FAILED

        path = (getattr(settings, 'DETECT_MODEL_PATH', '') or '').strip()
        if not path or cls.detect_model is not None or _DETECT_LOAD_FAILED:
            return cls.detect_model

        with _DETECT_LOAD_LOCK:
            if cls.detect_model is not None or _DETECT_LOAD_FAILED:
                return cls.detect_model
            if not os.path.exists(path):
                _DETECT_LOAD_FAILED = True
                logger.warning('检测模型不存在，两段式关闭：%s', path)
                return None
            try:
                cls.detect_model = YOLO(path)
                logger.info('叶片检测模型已加载：%s（类别数 %s）',
                            path, len(getattr(cls.detect_model, 'names', {}) or {}))
            except Exception:  # noqa: BLE001 —— 检测模型坏了不该让识别整体不可用
                _DETECT_LOAD_FAILED = True
                cls.detect_model = None
                logger.exception('叶片检测模型加载失败，仅使用整图分类')
        return cls.detect_model

    @classmethod
    def ensure_leaf_model(cls):
        """按需加载逐叶分类器（与整图分类器分开的一份权重）。

        为什么单独一份：整图模型训练于 PlantVillage 整图，喂它检测框裁出的小叶片
        属于分布外（实测 top-3 命中 0/8）。裁图分类器是在同样的裁片上训练的，
        两者不能共用权重。
        """
        if cls.leaf_model is not None or cls._leaf_load_failed:
            return cls.leaf_model

        path = (getattr(settings, 'LEAF_CLASSIFIER_PATH', '') or '').strip()
        if not path:
            return None  # 未配置 = 沿用老行为（predict() 用整图模型）
        if not os.path.exists(path):
            cls._leaf_load_failed = True
            logger.warning('逐叶分类器权重不存在，退回整图模型：%s', path)
            return None
        try:
            cls.leaf_model = YOLO(path)
            logger.info('逐叶分类器已加载：%s（类别数 %s）',
                        path, len(getattr(cls.leaf_model, 'names', {}) or {}))
        except Exception:  # noqa: BLE001 —— 逐叶分类器坏了不该让识别整体不可用
            cls._leaf_load_failed = True
            cls.leaf_model = None
            logger.exception('逐叶分类器加载失败，退回整图模型')
        return cls.leaf_model

    @classmethod
    def _load_detect_model(cls):
        """加载可选的叶片检测模型；失败只告警，不影响主分类链路。"""
        detect_path = (getattr(settings, 'DETECT_MODEL_PATH', '') or '').strip()
        if not detect_path:
            return
        if not os.path.exists(detect_path):
            logger.warning('检测模型不存在，两段式关闭：%s', detect_path)
            return
        try:
            cls.detect_model = YOLO(detect_path)
            logger.info('叶片检测模型已加载：%s（类别数 %s）',
                        detect_path, len(getattr(cls.detect_model, 'names', {}) or {}))
        except Exception:  # noqa: BLE001 —— 检测模型坏了不该让识别整体不可用
            cls.detect_model = None
            logger.exception('叶片检测模型加载失败，仅使用整图分类')

    def predict_leaves(self, image_source, max_leaves=None):
        """两段式：检测模型找叶片框 → 逐片裁剪 → 分类模型判定。

        :param image_source: 文件路径或文件对象
        :return: `[{bbox, detector_confidence, identifier, disease, confidence, status}]`
                 检测模型未加载 / 出任何问题都返回空列表（调用方据此退回老路径）。
        """
        # 只要求检测模型就绪：分类模型缺失时 `predict()` 自己会返回 error 字典，
        # 这里若也判 `self.model` 会与"导入期后台预热"竞态（预热线程还在加载时
        # model 仍是 None，两次调用结果不一致 —— 单元测试就是这么暴露出来的）。
        self.ensure_detect_model()
        if self.detect_model is None:
            return []

        # 兜底：相对路径按 MEDIA_ROOT 解析（调用方传错时也能读到，而不是静默返回空）
        source = image_source
        if isinstance(source, (str, os.PathLike)) and not os.path.isabs(source):
            candidate = os.path.join(str(settings.MEDIA_ROOT), str(source))
            if os.path.exists(candidate):
                source = candidate

        try:
            # 既接受路径/文件对象，也接受已打开的 PIL Image（调用方可能已经读过一次）
            img = source if isinstance(source, Image.Image) else Image.open(source)
            img = img.convert('RGB')
        except Exception:  # noqa: BLE001
            logger.warning('两段式：无法读取图像源 %r', source, exc_info=True)
            return []

        limit = int(max_leaves or getattr(settings, 'DETECT_MAX_LEAVES', 8) or 8)
        conf_thr = float(getattr(settings, 'DETECT_MODEL_CONF', 0.35) or 0.35)

        try:
            started = time.time()
            results = self.detect_model(img, conf=conf_thr, verbose=False)
            boxes = results[0].boxes if results else None
        except Exception:  # noqa: BLE001
            logger.exception('两段式：叶片检测失败')
            return []
        if boxes is None or len(boxes) == 0:
            logger.info('两段式：未检测到叶片框（耗时 %.2fs）', time.time() - started)
            return []

        # 置信度高的先处理，超出上限的丢弃
        rows = sorted(
            zip(boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.tolist(), strict=False),
            key=lambda row: float(row[1]), reverse=True,
        )[:limit]

        width, height = img.size
        names = getattr(self.detect_model, 'names', {}) or {}
        leaves = []
        for xyxy, conf, cls_id in rows:
            x1, y1, x2, y2 = (float(v) for v in xyxy)
            pad_x, pad_y = (x2 - x1) * 0.06, (y2 - y1) * 0.06
            left, top = max(0, int(x1 - pad_x)), max(0, int(y1 - pad_y))
            right, bottom = min(width, int(x2 + pad_x)), min(height, int(y2 + pad_y))
            if right - left < 24 or bottom - top < 24:
                continue

            crop = img.crop((left, top, right, bottom))
            buffer = BytesIO()
            crop.save(buffer, format='JPEG', quality=90)
            buffer.seek(0)
            buffer.name = 'leaf.jpg'

            # 第 545 批：默认不再对裁图跑 39 类分类器（实测 top-3 命中 0/8，
            # 且置信度很高）。检测器自己的类别才是可靠的逐叶标签。
            if getattr(settings, 'LEAF_CLASSIFIER_ENABLED', False):
                leaf_model = self.ensure_leaf_model()
                if leaf_model is not None:
                    result = self._classify_leaf(leaf_model, crop)
                else:
                    # 没配独立权重就沿用整图模型（老行为，裁图上不可靠）
                    result = self.predict(buffer)
            else:
                result = {}
            identifier = result.get('identifier', '')
            # 分类模型只回 identifier，展示名在这里补（百科里查不到就留空）
            display_name = ''
            if identifier:
                try:
                    from .pest_lookup import find_pest_info

                    pest, _ = find_pest_info(identifier)
                    display_name = pest.name if pest else ''
                except Exception:  # noqa: BLE001 —— 查名字失败不影响结果
                    display_name = ''
            #: 检测器自己的类别（17 类）。**它才是逐叶结论的主标签**：
            #: 分类器在 PlantVillage 整图上训练，喂它裁出来的叶片特写属于分布外，
            #: 实测同一批 8 片叶分类器几乎全错、检测器全对（第 539 批）。
            detector_name = (names or {}).get(int(cls_id), '') or ''
            detector_disease = ''
            try:
                from .pest_lookup import find_pest_info

                pest, _ = find_pest_info(detector_name) if detector_name else (None, '')
                detector_disease = pest.name if pest else ''
            except Exception:  # noqa: BLE001
                detector_disease = ''

            leaves.append({
                'bbox': [left, top, right, bottom],
                'detector_confidence': round(float(conf), 4),
                'detector_class': int(cls_id),
                'detector_identifier': detector_name,
                'detector_disease': detector_disease,
                'identifier': identifier,
                'disease': display_name,
                'confidence': result.get('confidence'),
                'status': result.get('status', ''),
            })

        logger.info('两段式：检出 %s 片叶（上限 %s），耗时 %.2fs',
                    len(leaves), limit, time.time() - started)
        return leaves

    @staticmethod
    def _classify_leaf(model, crop):
        """对单张叶片裁图做 top-1，返回与 `predict()` 同形的字典。"""
        try:
            result = model(crop, verbose=False)[0]
            probs = getattr(result, 'probs', None)
            if probs is None:
                return {'status': 'error', 'identifier': '', 'confidence': None}
            identifier = result.names[int(probs.top1)] or ''
            return {
                'status': 'success',
                'identifier': identifier,
                'confidence': round(float(probs.top1conf), 4),
            }
        except Exception:  # noqa: BLE001
            logger.exception('逐叶分类失败')
            return {'status': 'error', 'identifier': '', 'confidence': None}

    def _extract_crop_type(self, image_file):
        """尝试从文件名或图像内容中提取作物类型"""
        try:
            # 从文件名中提取作物类型
            filename = getattr(image_file, 'name', '').lower()
            for crop in ['corn', 'apple', 'tomato', 'potato', 'grape', 'cherry', 'peach', 'pepper', 'strawberry']:
                if crop in filename:
                    return crop
            return 'plant'  # 默认返回'plant'如果无法确定具体作物
        except Exception as e:
            logger.warning(f"提取作物类型时出错: {e}")
            return 'plant'

    def predict(self, image_file):
        if self.model is None:
            error_msg = "模型未加载，无法进行预测。"
            logger.error(error_msg)
            return {'status': 'error', 'message': error_msg}

        try:
            # 记录文件信息
            file_info = {
                'name': getattr(image_file, 'name', 'unknown'),
                'size': getattr(image_file, 'size', 'unknown'),
                'content_type': getattr(image_file, 'content_type', 'unknown'),
            }
            logger.info(f"开始处理图像: {file_info}")

            # 打开并转换图像
            try:
                img = Image.open(image_file)
                logger.info(f"成功打开图像: 格式={img.format}, 大小={img.size}, 模式={img.mode}")
                img = img.convert('RGB')
                logger.info(f"转换图像为RGB模式: 大小={img.size}, 模式={img.mode}")
            except Exception as img_error:
                error_msg = f"图像处理失败: {str(img_error)}"
                logger.error(error_msg, exc_info=True)
                return {'status': 'error', 'message': '无法处理图像文件，请确保上传的是有效的图片文件。'}

            # 保存临时文件路径（如果需要）
            temp_file_path = None
            try:
                # 如果image_file是InMemoryUploadedFile，保存到临时文件
                if hasattr(image_file, 'temporary_file_path'):
                    temp_file_path = image_file.temporary_file_path()
                elif hasattr(image_file, 'read'):
                    # 创建临时文件
                    with tempfile.NamedTemporaryFile(delete=False, suffix='.jpg') as tmp_file:
                        img.save(tmp_file, format='JPEG')
                        temp_file_path = tmp_file.name

                # 执行预测
                start_time = time.time()
                results = self.model(img, verbose=False)  # 添加verbose=False减少输出
                inference_time = time.time() - start_time

                # ⚠️ 第 107 批修：这一行原来把**整个 results 对象**插进日志
                #    （`结果: {results}`），而 ultralytics 的 Results 的 repr
                #    会把整张 640×640×3 的像素数组、39 个类别名、原始图像路径全部打印出来 ——
                #    一次识别就把日志刷出**几 KB**，把真正有用的信息挤没了。
                #    排查用时只看得到"谁把日志刷爆了"，看不到耗时。
                #    现在只记耗时（这是真正需要长期观察的指标：能反映机器变慢/图变大）。
                logger.info("[AI] 推理耗时 %.2f 秒", inference_time)
                logger.debug("[AI] 模型原始输出: %s", type(results).__name__)

                if not hasattr(results[0], 'boxes'):
                    error_msg = "模型输出结果中缺少boxes属性"
                    logger.error(error_msg)
                    return {'status': 'error', 'message': '模型输出结果格式错误'}

                boxes = results[0].boxes
                if boxes is None or len(boxes) == 0:
                    info_msg = "未检测到任何病害，可能是一张健康作物的图片。"
                    logger.info(info_msg)
                    # 尝试从文件名或图像内容中提取作物类型
                    crop_type = self._extract_crop_type(image_file)
                    return {
                        'status': 'healthy',
                        'message': info_msg,
                        'crop_type': crop_type,
                        'confidence': 0.9,  # 默认高置信度为健康植物
                        'identifier': 'healthy_plant',
                        'annotated_image': None
                    }

                # 取置信度最高的目标
                best_idx = boxes.conf.argmax().item()
                best_box = boxes[best_idx]
                class_id = int(best_box.cls)
                confidence = float(best_box.conf)

                if confidence < 0.1:  # 如果置信度太低，也认为未找到
                    info_msg = f"找到目标但置信度太低: {confidence:.4f}"
                    logger.info(info_msg)
                    return {
                        'status': 'not_found', 
                        'message': '置信度太低，无法确认识别结果',
                        'confidence': confidence,
                        'identifier': 'unknown',
                        'annotated_image': None
                    }

                # ══════════════════════════════════════════════════════════════
                # 第 219 批：**类名以模型自带的 `names` 为准**，不再按索引取手写列表
                # ══════════════════════════════════════════════════════════════
                #
                # ## 这里原来有一个真实的"错位一位"bug
                #
                # 用户报：拿 `Tomato___healthy` 的图片识别，**框上写"健康番茄 1.00"，
                # 但下面的病害详情是"番茄晚疫病"**。模型没错，是这里错了。
                #
                # 手写的 `class_names` 只有 **38** 条，**漏了模型 index 4 的
                # `Background_without_leaves`**（背景/无叶片），而模型实际有 **39** 类。
                # 于是从 index 4 起全部错位一位：
                #
                # ```
                # 模型 names[32]        = 'Tomato___healthy'     → 框上标签（读模型 names）→ 健康番茄 ✅
                # 手写 class_names[32]  = 'Tomato___Late_blight'  → 详情标识（读手写列表）→ 番茄晚疫病 ❌
                # ```
                #
                # **同一个 box 用了两套类名表**，所以界面会自相矛盾 ——
                # 框和详情各说各的，而且不报错、不越界（38 条下标都有效），全程静默。
                #
                # ## 为什么改成读模型
                #
                # 权重文件里的 `names` 是**和权重一起训练出来的**，它才是唯一权威；
                # 手写列表再准也是抄的，模型一换就错位，而且错得没有任何征兆。
                # 手写列表保留为兜底（老权重里没有 `names` 时仍能用）。
                #: ⚠️ 第 223 批：**先取 `self.model.names`，再退回 `results[0].names`**。
                #: 后者可能已经被 `_prepare_chinese_labels` 换成中文（它只该影响画图），
                #: 拿它当"病害标识符"会把中文写进库、导致关联不到词条。
                model_names = (getattr(self.model, 'names', None)
                               or getattr(results[0], 'names', None))
                raw_class_name = ''
                if isinstance(model_names, dict):
                    raw_class_name = str(model_names.get(class_id) or '')

                if raw_class_name:
                    disease_identifier = raw_class_name
                elif class_id < 0 or class_id >= len(self.class_names):
                    error_msg = f"无效的类别ID: {class_id}"
                    logger.error(error_msg)
                    return {
                        'status': 'error',
                        'message': f'无效的类别ID: {class_id}',
                        'confidence': confidence,
                        'identifier': 'unknown',
                        'annotated_image': None
                    }
                else:
                    #: 权重里没有 `names` 才会走到这里（老模型兜底）
                    disease_identifier = self.class_names[class_id]
                    logger.warning('模型未提供 names，回落到手写 class_names[%s]=%s',
                                   class_id, disease_identifier)

                #: ⚠️ 第 219 批：`Background_without_leaves` 是"**画面里没有叶片**"，
                #: 不是病害、也不是"健康"。以前它会被当成一个普通类名去查库，
                #: 查不到就落进"未收录"分支，用户看到的是一个莫名其妙的占位结果。
                #: 这里显式拦下来，给一句能指导动作的提示。
                if disease_identifier == 'Background_without_leaves':
                    logger.info('模型判定为背景/无叶片（class_id=%s），按未检出处理', class_id)
                    return {
                        'status': 'not_found',
                        'message': '画面里没有找到叶片，请把叶片放满画面中间、避开杂乱背景后再试一次',
                        'confidence': confidence,
                        'identifier': 'no_leaf',
                        'annotated_image': None
                    }
                #: ⚠️ 这里**不能再**写 `disease_identifier = self.class_names[class_id]`。
                #: 第一版改的时候把这行漏掉了，它会把上面按模型算好的值**又覆盖回错位的那份**，
                #: 表面上"改完了"，实际行为一点没变（而且不报错）——
                #: 这就是为什么改动之后必须**端到端实测**，而不是只看代码对不对。

                # 渲染带框图片
                img_base64 = None
                try:
                    # 确保results不为空且包含检测结果
                    if not results or len(results) == 0 or len(results[0].boxes) == 0:
                        logger.warning("未检测到目标，使用原始图片")
                        # 如果没有检测到目标，使用原始图片
                        buffered = BytesIO()
                        img.save(buffered, format="JPEG")
                        img_base64 = f"data:image/jpeg;base64,{base64.b64encode(buffered.getvalue()).decode('utf-8')}"
                    else:
                        # 第 159 批：标注图上的标签**换成中文**。
                        #
                        # 用户报的"识别结果显示英文病害名"里还有一处英文是烧进图片的：
                        # ultralytics 的 `plot()` 用模型自己的类名画框标签
                        # （`Apple___Apple_scab 0.99`）。界面文字改成中文之后图上这行还在，
                        # 所以这里在画之前替换类名表，并换一个**有中文字形**的字体
                        # （原来的 Arial 画中文会出方框）。取不到中文名就保持英文，
                        # 绝不让这个"锦上添花"影响识别本身。
                        draw_font = _prepare_chinese_labels(results[0])

                        # 确保图像是RGB模式
                        if img.mode != 'RGB':
                            img = img.convert('RGB')

                        # 将PIL图像转换为numpy数组
                        img_array = np.array(img)
                        logger.info(f"原始图像形状: {img_array.shape}, 类型: {img_array.dtype}, 通道: {img_array.shape[2] if len(img_array.shape) > 2 else 1}")

                        # 确保图像是RGB格式
                        if len(img_array.shape) == 2:  # 如果是灰度图
                            img_array = np.stack((img_array,) * 3, axis=-1)
                        elif img_array.shape[2] == 4:  # 如果是RGBA
                            img_array = img_array[..., :3]

                        logger.info(f"处理后的图像形状: {img_array.shape}, 类型: {img_array.dtype}")

                        try:
                            # 渲染带框图像 - 使用更大的线条宽度和更明显的颜色
                            annotated_img_array = results[0].plot(
                                img=img_array,
                                line_width=3,  # 增加线条宽度
                                font_size=16,  # 增加字体大小
                                labels=True,   # 显示标签
                                conf=True,     # 显示置信度
                                font=draw_font,  # 中文标签需要中文字体（见上）
                                pil=True       # 确保返回PIL图像
                            )
                        except Exception as exc:  # noqa: BLE001
                            # 字体不被 ultralytics 接受时退回一次（保证一定能出图）。
                            # ⚠️ 这里**只**包住这一次绘图调用：后处理必须留在成功路径上，
                            # 第一版把后处理一起缩进进了 except，结果成功时整段被跳过、
                            # 标注图直接变成 None（用户看到的框和标签都没了）。
                            logger.warning(f"用 {draw_font} 渲染失败，退回 Arial：{exc}")
                            annotated_img_array = results[0].plot(
                                img=img_array, line_width=3, font_size=16,
                                labels=True, conf=True, font='Arial', pil=True,
                            )
                            
                        # 处理渲染后的图像
                        if annotated_img_array is None:
                            raise ValueError("渲染后的图像为空")
                                
                        # 记录图像信息
                        if hasattr(annotated_img_array, 'size'):
                            logger.info(f"渲染后图像大小: {annotated_img_array.size}, 类型: {type(annotated_img_array)}")
                            
                        # 确保是PIL Image对象
                        if hasattr(annotated_img_array, 'convert'):
                            # 如果是PIL图像，直接使用
                            pil_image = annotated_img_array
                        else:
                            # 否则尝试转换为PIL图像
                            if isinstance(annotated_img_array, np.ndarray):
                                # 确保图像数据在有效范围内
                                if np.issubdtype(annotated_img_array.dtype, np.floating):
                                    if annotated_img_array.max() <= 1.0:  # 如果是0-1范围的浮点数
                                        annotated_img_array = (annotated_img_array * 255).astype('uint8')
                                    else:
                                        annotated_img_array = np.clip(annotated_img_array, 0, 255).astype('uint8')
                                    
                                # 确保是3通道RGB图像
                                if len(annotated_img_array.shape) == 2:  # 灰度图转RGB
                                    annotated_img_array = np.stack((annotated_img_array,) * 3, axis=-1)
                                elif annotated_img_array.shape[2] == 4:  # RGBA转RGB
                                    annotated_img_array = annotated_img_array[..., :3]
                                    
                                pil_image = Image.fromarray(annotated_img_array)
                            else:
                                raise ValueError(f"不支持的图像类型: {type(annotated_img_array)}")
                            
                        # 确保图像是RGB模式
                        if pil_image.mode != 'RGB':
                            pil_image = pil_image.convert('RGB')
                            
                        # 记录图像信息
                        logger.info(f"准备保存图像 - 模式: {pil_image.mode}, 大小: {pil_image.size}")
                            
                        try:
                            # 将图像保存到内存中的BytesIO对象
                            img_byte_arr = BytesIO()
                            pil_image.save(img_byte_arr, format='JPEG', quality=95)
                            img_byte_arr.seek(0)
                                
                            # 将BytesIO对象转换为base64编码的字符串
                            img_base64 = f"data:image/jpeg;base64,{base64.b64encode(img_byte_arr.getvalue()).decode('utf-8')}"
                            logger.info(f"成功生成标注图片，大小: {len(img_base64)} 字节")
                                
                        except Exception as img_error:
                            logger.error(f"转换PIL图像时出错: {str(img_error)}", exc_info=True)
                            # 出错时回退到原始图片
                            buffered = BytesIO()
                            img.save(buffered, format="JPEG")
                            img_base64 = f"data:image/jpeg;base64,{base64.b64encode(buffered.getvalue()).decode('utf-8')}"
                        
                except Exception as e:
                    logger.error(f"渲染标注图像时出错: {str(e)}", exc_info=True)
                    img_base64 = None

                logger.info(f"检测结果: {disease_identifier}, 置信度: {confidence:.4f}")
                
                # 构建返回结果
                result = {
                    'status': 'success',
                    'identifier': disease_identifier,
                    'confidence': confidence,
                    'annotated_image': img_base64,  # 返回base64编码的图像
                    'message': '检测成功',
                    'class_id': class_id,
                    'class_name': disease_identifier
                }
                
                return result

            except Exception as inference_error:
                error_msg = f"模型推理过程中发生错误: {str(inference_error)}"
                logger.error(error_msg, exc_info=True)
                return {
                    'status': 'error', 
                    'message': f'模型推理过程中发生错误: {str(inference_error)}',
                    'confidence': 0.0,
                    'identifier': 'error',
                    'annotated_image': None
                }
                
            finally:
                # 清理临时文件
                if temp_file_path and os.path.exists(temp_file_path):
                    try:
                        os.unlink(temp_file_path)
                    except Exception as e:
                        logger.warning(f"删除临时文件失败: {e}")

        except Exception as e:
            error_msg = f"预测过程中发生错误: {str(e)}"
            logger.error(error_msg, exc_info=True)
            return {
                'status': 'error', 
                'message': f'预测过程中发生错误: {str(e)}',
                'confidence': 0.0,
                'identifier': 'error',
                'annotated_image': None
            }


def model_status() -> dict:
    """模型运行状态（只读，**不会触发加载**）。

    第 449 批：管理端「模型信息卡」用。`loaded` 为 False 表示进程里还没加载权重
    （首次识别才加载；`AI_WARMUP_ON_STARTUP=True` 时启动就预热）。
    """
    instance = AIService._instance
    model = getattr(instance, 'model', None) if instance is not None else None
    names = getattr(model, 'names', None) or AIService.class_names or []
    return {
        'loaded': model is not None,
        'classes': len(names),
        'warm_up_at': _WARMED_UP_AT.isoformat() if _WARMED_UP_AT else None,
        'load_seconds': _LAST_LOAD_SECONDS,
        'singleton_created': instance is not None,
    }


def get_ai_service():
    """AI服务的单例访问器"""
    return AIService()


def warm_up(*, force: bool = False) -> bool:
    """
    启动预热（第 107 批新增）
    ============================================================================
    解决什么问题：**第一个上传图片的用户要等 20 多秒。**

    实测（CPU，Windows）：
      · 加载模型（`YOLO(...)`）      5.5s
      · **第一次真实推理**          21.0s
      · 之后的每次推理               0.8s

    `AIService.__new__` 里虽然有一个零张量 (`torch.zeros(1,3,640,640)`) 的
    "预测测试"，但它**只覆盖模型加载**，盖不住第一次真实推理要付的那些一次性开销
    （图像算法选择、NMS、线程池预热、注解绘制）。所以冷启动的账还是算在第一个用户头上。

    做法：启动时用一张**内存里合成的假图**完整走一遍 `predict()`。
    不读任何真实图片文件、不写数据库、不落盘（`predict` 只返回 base64）。

    为什么用假图而不是真实样例图：
      · 不依赖 `media/` 里有没有图片（生产环境可能刚部署、media 是空的）；
      · 不会因为"样例图被删了"导致预热静默失效。

    :param force: 忽略 `AI_WARMUP_ON_STARTUP` 设置强行预热（诊断/脚本用）
    :return: 预热是否成功（失败**不抛异常** —— 见下）
    """
    if not force and not getattr(settings, 'AI_WARMUP_ON_STARTUP', True):
        logger.info('AI 预热已通过 AI_WARMUP_ON_STARTUP=False 关闭')
        return False

    started = time.time()

    # ⚠️ 第 113 批：**整段预热都在锁里**。
    # 这一批把预热改成后台线程之后，"预热进行中正好来了识别请求"成了真实场景 ——
    # 两边会同时走 `YOLO(model_path)`：加载两份权重、两个 torch 前向抢 CPU，
    # 而 torch 的延迟初始化在极端情况下不是线程安全的。
    #
    # 用 `blocking=False` 拿锁：**拿不到就说明预热正在跑，直接返回**，
    # 不排队等待 —— 因为调用方（app 启动）不需要等结果，而真实请求走的是
    # `get_ai_service()`，它会在模型就绪后正常推理（那时预热线程已经填好了 model）。
    if not _WARMUP_LOCK.acquire(blocking=False):
        logger.info('AI 预热已在进行中，跳过重复调度')
        return False

    try:
        service = get_ai_service()
        if not service or not getattr(service, 'model', None):
            # 模型不可用是**启动时就能看到的事实**，不是预热的失败：
            # 让接口在真正被调用时返回 503（那里有面向农户的文案），
            # 而不是让 manage.py 起不来。
            logger.warning('AI 预热跳过：模型未加载（识别接口会返回 503）')
            return False

        # 合成一张 640x640 的纯色图 —— 与真实推理走完全相同的代码路径
        buffer = BytesIO()
        Image.new('RGB', (640, 640), (34, 139, 34)).save(buffer, format='JPEG')
        buffer.seek(0)
        result = service.predict(buffer)

        elapsed = time.time() - started
        if isinstance(result, dict) and result.get('status') == 'error':
            logger.warning('AI 预热完成但返回了错误状态（%.1fs）：%s', elapsed, result.get('message'))
            return False
        logger.info('AI 预热完成（%.1fs）—— 首个用户请求不再承担冷启动', elapsed)
        #: 第 449 批：记下预热时间与耗时，供「模型信息卡」显示
        global _WARMED_UP_AT, _LAST_LOAD_SECONDS
        _WARMED_UP_AT = timezone.now()
        _LAST_LOAD_SECONDS = round(elapsed, 2)
        return True
    except Exception as exc:  # noqa: BLE001
        # **绝不因为预热失败而让服务起不来**：识别是核心功能，但它不该拥有
        # "否决启动"的权力（模型缺失、内存不足都可能发生，而其它接口仍然可用）。
        logger.warning('AI 预热失败（不影响启动）：%s', exc, exc_info=True)
        return False
    finally:
        # 必须在 finally 里放锁：漏掉任何一条返回路径都会让锁永远不释放，
        # 之后每次调度都直接被跳过（而且是静默的 —— 只有一行 info 日志）
        _WARMUP_LOCK.release()
