"""两段式识别（检测找叶片 → 逐片分类）的测试（第 535 批）

默认关闭时行为必须与老版本**完全一致**，所以这里钉四件事：

1. `DETECT_MODEL_PATH` 为空 → 识别响应里 `leaves` 是空列表，老字段一个不少；
2. 检测模型加载失败 → 只告警，不影响主分类（`predict` 照常工作）；
3. 配置了检测模型 → 逐叶结果进响应，并且落到 `DetectionHistory.leaves`；
4. 裁剪边界：框贴边时不能越界，太小的框直接跳过。
"""

import os
import pathlib
import tempfile
from io import BytesIO
from unittest.mock import patch
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from contextlib import nullcontext as _nullcontext
from django.core.cache import cache
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .ai_service import AIService
from .models import DetectionHistory, PestInfo


def _jpeg_bytes(width=320, height=240, color=(120, 160, 90)):
    buffer = BytesIO()
    Image.new('RGB', (width, height), color).save(buffer, format='JPEG')
    return buffer.getvalue()


class _FakeBoxes:
    """模拟 ultralytics 的 `boxes`：只提供 predict_leaves 用到的三个张量。"""

    def __init__(self, xyxy, conf, cls):
        self.xyxy = _FakeTensor(xyxy)
        self.conf = _FakeTensor(conf)
        self.cls = _FakeTensor(cls)

    def __len__(self):
        return len(self.xyxy.data)


class _FakeTensor:
    def __init__(self, data):
        self.data = data

    def tolist(self):
        return list(self.data)


class _FakeDetectResult:
    def __init__(self, boxes):
        self.boxes = boxes


class _FakeDetectModel:
    def __init__(self, boxes):
        self.boxes = boxes
        self.names = {0: 'leaf'}

    def __call__(self, image, **kwargs):
        return [_FakeDetectResult(self.boxes)]


class PredictLeavesTests(TestCase):
    """`AIService.predict_leaves()` 的行为（不加载真实权重）。"""

    def setUp(self):
        self.service = AIService()
        self._orig_detect = AIService.detect_model
        self._orig_predict = AIService.predict

    def tearDown(self):
        AIService.detect_model = self._orig_detect
        AIService.predict = self._orig_predict
        PestInfo.objects.filter(english_identifier='tomato_late_blight').delete()

    def _fake_predict(self, *args, **kwargs):
        return {'status': 'success', 'identifier': 'tomato_late_blight',
                'disease': '番茄晚疫病', 'confidence': 0.91}

    def test_returns_empty_without_detect_model(self):
        AIService.detect_model = None
        image = Image.open(BytesIO(_jpeg_bytes()))
        self.assertEqual(self.service.predict_leaves(image), [])

    @override_settings(LEAF_CLASSIFIER_ENABLED=True)
    def test_maps_boxes_to_crops_and_classifies(self):
        # 测试库是空的：先造一条词条，才能验证"identifier → 展示名"这一步
        PestInfo.objects.create(
            name='番茄晚疫病', name_en='Late blight', crop_type='番茄', crop_type_en='Tomato',
            english_identifier='tomato_late_blight', symptoms='水渍状斑')
        AIService.detect_model = _FakeDetectModel(
            _FakeBoxes([[10, 10, 100, 100], [150, 60, 300, 220]],
                       [0.9, 0.6], [0, 0]))
        AIService.predict = self._fake_predict
        image = Image.open(BytesIO(_jpeg_bytes()))

        leaves = self.service.predict_leaves(image)

        self.assertEqual(len(leaves), 2)
        # 按检测置信度降序
        self.assertAlmostEqual(leaves[0]['detector_confidence'], 0.9, places=3)
        self.assertEqual(leaves[0]['identifier'], 'tomato_late_blight')
        # 539 批：检测器自己的类别（逐叶主标签），来自模型的 names
        self.assertEqual(leaves[0]['detector_identifier'], 'leaf')
        self.assertEqual(leaves[0]['detector_disease'], '')
        self.assertEqual(leaves[0]['disease'], '番茄晚疫病')
        # 裁剪后不能越界
        for leaf in leaves:
            x1, y1, x2, y2 = leaf['bbox']
            self.assertGreaterEqual(x1, 0)
            self.assertGreaterEqual(y1, 0)
            self.assertLessEqual(x2, 320)
            self.assertLessEqual(y2, 240)

    @override_settings(LEAF_CLASSIFIER_ENABLED=True, LEAF_CLASSIFIER_PATH='/fake/leaf.pt')
    def test_uses_independent_leaf_model(self):
        """配了独立逐叶分类器时，用它而不是整图模型（第 564 批）。"""
        called = {'leaf': 0, 'predict': 0}

        class _Probs:
            top1 = 3
            top1conf = 0.88

        class _LeafResult:
            names = {3: 'Tomato___Early_blight'}
            probs = _Probs()

        class _LeafModel:
            names = {3: 'Tomato___Early_blight'}

            def __call__(self, image, **kwargs):
                called['leaf'] += 1
                return [_LeafResult()]

        def _predict(*args, **kwargs):
            called['predict'] += 1
            return {'status': 'success', 'identifier': 'x', 'confidence': 0.5}

        AIService.detect_model = _FakeDetectModel(
            _FakeBoxes([[10, 10, 100, 100]], [0.9], [0]))
        AIService.leaf_model = _LeafModel()
        AIService._leaf_load_failed = False
        AIService.predict = _predict
        image = Image.open(BytesIO(_jpeg_bytes()))

        leaves = self.service.predict_leaves(image)

        self.assertEqual(len(leaves), 1)
        self.assertEqual(called['leaf'], 1, '应当调用独立逐叶分类器')
        self.assertEqual(called['predict'], 0, '不应再走整图模型')
        self.assertEqual(leaves[0]['identifier'], 'Tomato___Early_blight')

    @override_settings(LEAF_CLASSIFIER_ENABLED=False)
    def test_classifier_skipped_by_default(self):
        """默认不跑 39 类分类器：实测它在裁图上 top-3 命中 0/8、置信度却到 0.95。"""
        called = {'count': 0}

        def _boom(*args, **kwargs):
            called['count'] += 1
            return {'status': 'success', 'identifier': 'x', 'confidence': 0.9}

        AIService.detect_model = _FakeDetectModel(
            _FakeBoxes([[10, 10, 100, 100]], [0.9], [0]))
        AIService.predict = _boom
        image = Image.open(BytesIO(_jpeg_bytes()))

        leaves = self.service.predict_leaves(image)

        self.assertEqual(len(leaves), 1)
        self.assertEqual(called['count'], 0, '默认不应调用分类器')
        self.assertEqual(leaves[0]['identifier'], '')
        self.assertEqual(leaves[0]['detector_identifier'], 'leaf')

    def test_respects_max_leaves(self):
        AIService.detect_model = _FakeDetectModel(
            _FakeBoxes([[0, 0, 100, 100]] * 5, [0.9, 0.8, 0.7, 0.6, 0.5], [0] * 5))
        AIService.predict = self._fake_predict
        image = Image.open(BytesIO(_jpeg_bytes()))
        self.assertEqual(len(self.service.predict_leaves(image, max_leaves=3)), 3)

    def test_skips_too_small_boxes(self):
        AIService.detect_model = _FakeDetectModel(
            _FakeBoxes([[10, 10, 15, 15]], [0.9], [0]))
        AIService.predict = self._fake_predict
        image = Image.open(BytesIO(_jpeg_bytes()))
        self.assertEqual(self.service.predict_leaves(image), [])

    def test_detection_failure_returns_empty(self):
        class _Boom:
            names = {}

            def __call__(self, image, **kwargs):
                raise RuntimeError('boom')

        AIService.detect_model = _Boom()
        image = Image.open(BytesIO(_jpeg_bytes()))
        self.assertEqual(self.service.predict_leaves(image), [])


@override_settings(DETECT_MODEL_PATH='')
class DetectApiLeavesTests(TestCase):
    """`/api/detect/` 的两段式接线：默认关闭 / 开启后落库。"""

    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            username='zz_leaves', password='pw12345678', role='USER',
            email='zz_leaves@example.invalid')
        self.token = Token.objects.create(user=self.user)
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

    def tearDown(self):
        DetectionHistory.objects.filter(user__username='zz_leaves').delete()
        get_user_model().objects.filter(username='zz_leaves').delete()

    def _post(self):
        upload = SimpleUploadedFile('leaf.jpg', _jpeg_bytes(), content_type='image/jpeg')
        return self.client.post('/api/detect/', {'image': upload}, format='multipart')

    def test_default_off_has_empty_leaves(self):
        fake_service = type('S', (), {
            'model': object(),
            'predict': lambda self, f: {'status': 'success', 'disease': '苹果黑星病',
                                        'identifier': 'Apple___Apple_scab', 'confidence': 0.9},
        })()

        with patch('api.views.get_ai_service', return_value=fake_service):
            response = self._post()

        self.assertEqual(response.status_code, 200, response.content)
        payload = response.data['data']['detection']
        self.assertEqual(payload['leaves'], [], '默认关闭时 leaves 必须是空数组')
        self.assertIn('disease', payload, '老字段不能少')

    @override_settings(DETECT_MODEL_PATH='/fake/best.pt')
    def test_enabled_records_leaves_into_history(self):
        fake_service = type('S', (), {
            'model': object(),
            'predict': lambda self, f: {'status': 'success', 'disease': '苹果黑星病',
                                        'identifier': 'Apple___Apple_scab', 'confidence': 0.9},
            'predict_leaves': lambda self, src, max_leaves=None: [
                {'bbox': [10, 10, 120, 120], 'detector_confidence': 0.88,
                 'detector_class': 0, 'identifier': 'apple_scab',
                 'disease': '苹果黑星病', 'confidence': 0.93, 'status': 'success'},
            ],
        })()

        with patch('api.views.get_ai_service', return_value=fake_service):
            response = self._post()

        self.assertEqual(response.status_code, 200, response.content)
        payload = response.data['data']['detection']
        self.assertEqual(len(payload['leaves']), 1)

        record = DetectionHistory.objects.filter(user=self.user).order_by('-id').first()
        self.assertEqual(len(record.leaves), 1)
        self.assertEqual(record.leaves[0]['identifier'], 'apple_scab')

    @override_settings(DETECT_MODEL_PATH='/fake/best.pt')
    def test_passes_absolute_existing_path(self):
        """回归：`DetectView` 必须把**绝对路径**交给 predict_leaves。

        第 537 批实战踩到：传的是相对 MEDIA_ROOT 的 `detection_uploads/xxx.jpg`，
        PIL 按进程 CWD（容器里是 /app）解析 → 读不到 → 静默返回空列表，
        而健康检查显示检测模型已加载，很容易误判成"模型没装"。
        """
        captured = {}

        def _capture(service_self, src, max_leaves=None):
            # 注意签名：挂到类上后按方法绑定，第一个参数是 service 自身
            captured['src'] = src
            return []

        fake_service = type('S', (), {
            'model': object(),
            'predict': lambda self, f: {'status': 'success', 'disease': '苹果黑星病',
                                        'identifier': 'Apple___Apple_scab', 'confidence': 0.9},
            'predict_leaves': _capture,
        })()

        with patch('api.views.get_ai_service', return_value=fake_service):
            response = self._post()

        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn('src', captured, 'predict_leaves 必须被调用')
        self.assertTrue(os.path.isabs(captured['src']), f'必须是绝对路径，实际 {captured["src"]!r}')
        self.assertTrue(os.path.exists(captured['src']), '传进去的文件必须真实存在')

    @override_settings(DETECT_MODEL_PATH='/fake/best.pt')
    def test_two_stage_failure_does_not_break_detection(self):
        def _boom(src, max_leaves=None):
            raise RuntimeError('detector exploded')

        fake_service = type('S', (), {
            'model': object(),
            'predict': lambda self, f: {'status': 'success', 'disease': '苹果黑星病',
                                        'identifier': 'Apple___Apple_scab', 'confidence': 0.9},
            'predict_leaves': _boom,
        })()

        with patch('api.views.get_ai_service', return_value=fake_service):
            response = self._post()

        self.assertEqual(response.status_code, 200, '两段式炸了也要返回整图结论')
        self.assertEqual(response.data['data']['detection']['leaves'], [])


class LazyDetectModelTests(TestCase):
    """检测模型懒加载（第 537 批）

    起因：生产上 API 返回 `leaves=0`，而同一份代码在新进程里 `leaves=8` ——
    说明 gunicorn worker 里预热没把检测模型装上。与其依赖预热的时序，
    改成"用到时确保加载"，并把状态暴露到 `/api/health/` 便于核对。
    """

    def setUp(self):
        from api import ai_service

        self.ai = ai_service
        self._orig_detect = ai_service.AIService.detect_model
        self._orig_failed = ai_service._DETECT_LOAD_FAILED
        ai_service.AIService.detect_model = None
        ai_service._DETECT_LOAD_FAILED = False
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.weight = pathlib.Path(self._tmp.name) / 'best.pt'
        self.weight.write_bytes(b'fake-weights')

    def tearDown(self):
        self.ai.AIService.detect_model = self._orig_detect
        self.ai._DETECT_LOAD_FAILED = self._orig_failed

    def test_loads_once_with_configured_path(self):
        fake_model = type('M', (), {'names': {0: 'leaf'}})()
        with override_settings(DETECT_MODEL_PATH=str(self.weight)), \
                mock.patch.object(self.ai, 'YOLO', return_value=fake_model) as yolo:
            first = self.ai.AIService.ensure_detect_model()
            second = self.ai.AIService.ensure_detect_model()

        self.assertIs(first, fake_model)
        self.assertIs(second, fake_model)
        self.assertEqual(yolo.call_count, 1, '第二次调用不应重复加载')

    def test_missing_file_fails_once(self):
        with override_settings(DETECT_MODEL_PATH=str(self.weight) + '.nope'), \
                mock.patch.object(self.ai, 'YOLO') as yolo:
            self.assertIsNone(self.ai.AIService.ensure_detect_model())
            self.assertIsNone(self.ai.AIService.ensure_detect_model())

        self.assertEqual(yolo.call_count, 0, '文件不存在时不该调 YOLO')
        self.assertTrue(self.ai._DETECT_LOAD_FAILED, '失败后应标记，避免每请求重试')

    def test_load_error_marks_failed(self):
        with override_settings(DETECT_MODEL_PATH=str(self.weight)), \
                mock.patch.object(self.ai, 'YOLO', side_effect=RuntimeError('boom')):
            self.assertIsNone(self.ai.AIService.ensure_detect_model())
        self.assertTrue(self.ai._DETECT_LOAD_FAILED)

    def test_no_path_is_noop(self):
        with override_settings(DETECT_MODEL_PATH=''), \
                mock.patch.object(self.ai, 'YOLO') as yolo:
            self.assertIsNone(self.ai.AIService.ensure_detect_model())
        self.assertEqual(yolo.call_count, 0)


class HealthModelsTests(TestCase):
    """`/api/health/` 暴露模型加载状态（第 537 批）"""

    def test_health_reports_model_status(self):
        response = APIClient().get('/api/health/')
        self.assertEqual(response.status_code, 200)
        models = response.data['checks'].get('models')
        self.assertIsNotNone(models, '健康检查必须带 models 块')
        for key in ('classifier_loaded', 'detector_configured', 'detector_loaded', 'detector_classes'):
            self.assertIn(key, models)


class DetectQualityIntegrationTests(TestCase):
    """识别接口带质量字段、且质量差也不拦截（第 577 批）"""

    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(username='q_int', password='pw123456')
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def _post(self):
        from io import BytesIO

        from PIL import Image

        img = Image.new('RGB', (320, 320), (10, 10, 10))   # 很暗：会被判 dark
        buffer = BytesIO()
        img.save(buffer, format='JPEG')
        buffer.seek(0)
        buffer.name = 'dark.jpg'
        return self.client.post('/api/detect/', {'image': buffer}, format='multipart')

    def test_response_contains_quality_and_still_detects(self):
        from .ai_service import AIService

        # 用现有假检测器（不加载真实权重）；整图分类也换成固定返回值
        # 第 630 批：公开仓库不含权重，视图会检查 ai_service.model；给一个真值替身避免提前 503
        old_model = AIService.model
        self.addCleanup(setattr, AIService, 'model', old_model)
        AIService.model = object()
        AIService.detect_model = _FakeDetectModel(_FakeBoxes([[10, 10, 120, 120]], [0.9], [0]))
        AIService.predict = lambda *a, **k: {
            'status': 'success', 'identifier': 'healthy_plant', 'confidence': 0.9,
        }
        resp = self._post()
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.data['data']
        self.assertIn('quality', data)
        self.assertIn(data['quality']['verdict'], ('dark', 'ok', 'flat', 'blurry'))
        self.assertIn('detection', data, '质量差也必须照常返回识别结果（不拦截）')

class ImageQualityTests(TestCase):
    """上传图片质量预检（第 577 批）

    三条必须守住的行为：
      · 只提示、不拦截（质量差也照样识别）；
      · 超硬上限直接拒绝（防压缩炸弹，2 vCPU 扛不住上亿像素）；
      · 任何异常都放行（附加指标不能拖垮识别）。
    """

    def _image(self, size=(320, 320), color=128, noise=0, blur=False, gradient=False):
        from io import BytesIO

        from PIL import Image, ImageFilter

        img = Image.new('RGB', size, (color, color, color))
        if gradient:
            # 平滑渐变：对比度足够高（不会被判 flat），但几乎没有高频细节（会被判 blurry）
            pixels = img.load()
            for x in range(size[0]):
                v = int(255 * x / max(1, size[0] - 1))
                for y in range(size[1]):
                    pixels[x, y] = (v, v, v)
        if noise:
            import random

            pixels = img.load()
            rng = random.Random(42)
            for x in range(0, size[0], 2):
                for y in range(0, size[1], 2):
                    v = max(0, min(255, color + rng.randint(-noise, noise)))
                    pixels[x, y] = (v, v, v)
        if blur:
            img = img.filter(ImageFilter.GaussianBlur(radius=6))
        buffer = BytesIO()
        img.save(buffer, format='JPEG', quality=90)
        buffer.seek(0)
        return buffer

    def _inspect(self, image, **overrides):
        from django.test import override_settings

        from .image_quality import inspect

        import tempfile

        with tempfile.NamedTemporaryFile(suffix='.jpg', delete=False) as handle:
            handle.write(image.read())
            path = handle.name
        try:
            with override_settings(**overrides) if overrides else _nullcontext():
                return inspect(path)
        finally:
            import os

            os.unlink(path)

    def test_sharp_image_is_ok(self):
        result = self._inspect(self._image(noise=120))
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['verdict'], 'ok')
        self.assertGreater(result['metrics']['blur'], 0)

    def test_blurry_image_is_flagged(self):
        # 用"渐变 + 模糊"构造：有对比度（不是纯色）但没有细节 → 应当判 blurry
        result = self._inspect(self._image(gradient=True, blur=True))
        self.assertEqual(result['verdict'], 'blurry')
        self.assertIn('blurry', result['hints'])

    def test_dark_image_is_flagged(self):
        result = self._inspect(self._image(color=5, noise=2))
        self.assertIn('dark', result['hints'])

    def test_solid_color_is_flagged_as_flat(self):
        result = self._inspect(self._image(color=128))
        self.assertEqual(result['verdict'], 'flat')

    def test_oversized_pixels_are_hinted_not_rejected(self):
        """超过 MAX_PIXELS 只标记 oversized，仍然给出结论（不拒绝）。"""
        result = self._inspect(self._image(size=(400, 400), noise=120),
                               IMAGE_QUALITY_MAX_PIXELS=1000)
        self.assertIn('oversized', result['hints'])
        self.assertEqual(result['status'], 'success')

    def test_hard_limit_rejects(self):
        """超过硬上限必须抛 ImageTooLarge（识别接口据此回 400）。"""
        from .image_quality import ImageTooLarge

        with self.assertRaises(ImageTooLarge):
            self._inspect(self._image(size=(400, 400)),
                          IMAGE_QUALITY_HARD_MAX_PIXELS=1000)

    def test_corrupt_file_is_unreadable_not_crash(self):
        from io import BytesIO

        result = self._inspect(BytesIO(b'not an image at all'))
        self.assertEqual(result['verdict'], 'unreadable')
        self.assertEqual(result['status'], 'success')

    def test_disabled_returns_ok(self):
        result = self._inspect(self._image(color=5), IMAGE_QUALITY_ENABLED=False)
        self.assertFalse(result['enabled'])
        self.assertEqual(result['verdict'], 'ok')
