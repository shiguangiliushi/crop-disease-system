"""模型能力标注（第 610 批）

百科 65 条 ≠ 模型 39 类（含背景）。不标出来，用户翻完「黄瓜霜霉病」拿照片去识别，
会得到"相近病害"或认不出——然后以为是系统坏了。

`model_supported` 与识别流程**同源**：都用 `pest_lookup.find_pest_info()` 把模型类名
映射到词条，所以不会出现"标了能认、实际认不出"。
"""
from django.test import TestCase

from api.model_capabilities import is_model_supported, model_supported_identifiers
from api.models import PestInfo


class ModelCapabilityMappingTests(TestCase):
    def setUp(self):
        # 让匹配有东西可选（真实库里 38 条，这里放两条代表性的）
        PestInfo.objects.create(
            name='苹果黑星病', crop_type='苹果', english_identifier='apple_scab',
            name_en='Apple scab', symptoms='x', description='y')
        PestInfo.objects.create(
            name='黄瓜霜霉病', crop_type='黄瓜', english_identifier='cucumber_downy_mildew',
            name_en='Cucumber downy mildew', symptoms='x', description='y')
        model_supported_identifiers.cache_clear()

    def tearDown(self):
        model_supported_identifiers.cache_clear()

    def test_model_class_entry_is_supported(self):
        # plantvillage 类名 Apple___Apple_scab 能映射到 apple_scab
        self.assertTrue(is_model_supported('apple_scab'))

    def test_entry_outside_model_is_unsupported(self):
        # 新增的 27 条（黄瓜霜霉病等）模型里没有
        self.assertFalse(is_model_supported('cucumber_downy_mildew'))

    def test_empty_identifier_is_unsupported(self):
        self.assertFalse(is_model_supported(''))
        self.assertFalse(is_model_supported(None))

    def test_supported_set_excludes_background(self):
        # 背景类不是病害，不该出现在可识别集合里
        self.assertNotIn('background_without_leaves', model_supported_identifiers())


class ModelSupportedSerializerTests(TestCase):
    def setUp(self):
        self.supported = PestInfo.objects.create(
            name='苹果黑星病', crop_type='苹果', english_identifier='apple_scab',
            name_en='Apple scab', symptoms='x', description='y')
        self.unsupported = PestInfo.objects.create(
            name='黄瓜霜霉病', crop_type='黄瓜', english_identifier='cucumber_downy_mildew',
            name_en='Cucumber downy mildew', symptoms='x', description='y')
        model_supported_identifiers.cache_clear()

    def tearDown(self):
        model_supported_identifiers.cache_clear()

    def test_list_serializer_exposes_flag(self):
        from api.serializers import PestInfoListSerializer

        rows = {item['english_identifier']: item
                for item in PestInfoListSerializer(PestInfo.objects.all(), many=True).data}
        self.assertTrue(rows['apple_scab']['model_supported'])
        self.assertFalse(rows['cucumber_downy_mildew']['model_supported'])

    def test_detail_serializer_exposes_flag(self):
        from api.serializers import PestInfoDetailSerializer

        data = PestInfoDetailSerializer(self.unsupported).data
        self.assertIn('model_supported', data)
        self.assertFalse(data['model_supported'])
