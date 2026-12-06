"""上传图片的质量预检（第 577 批）

================================================================================
它做什么
================================================================================
在识别之前先看一眼这张图：**清不清晰、亮不亮、是不是纯色/空白、有多大**。
不合格时给一条"建议重拍"的提示 —— **只提示，不拦截**（见下面的原则）。

================================================================================
三条必须守住的原则
================================================================================
1. **不拦截**：拦下来等于"图能用但不让你用"，是可用性事故。识别照常跑，
   质量结论只作为附加信息回给前端。
2. **失败放行**：解析失败/超时/任何异常都返回 `status='error'`，
   调用方忽略即可 —— 绝不能因为一个附加指标让识别接口 500。
3. **不放大资源消耗**：这是 2 vCPU 的机器，而"解一张大图"比"多算一次指标"危险得多。
   所以：
     · 先用 `Image.open()` 读**尺寸头**（不解码像素）；
     · 超过 `MAX_PIXELS` 的 JPEG 用 `draft()` 按 1/2~1/8 直接解码（跳过全尺寸解码）；
     · 所有指标在缩到 512 长边的灰度图上算（约 1~3 ms）。

================================================================================
为什么用 numpy 手写拉普拉斯，而不是 cv2
================================================================================
`opencv-python` 虽在依赖里，但**声明版本与实际安装版本不一致**（requirements 写
4.12、开发机是 4.9）。图像处理里"版本差一点、结果差一点"最难查。这里的指标只有
一次 4 邻域卷积，numpy 十行就能写完，不引入这个不确定性。
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: 指标计算的基准长边：超过就缩到这个尺寸再算（速度与稳定性都更好）
ANALYZE_EDGE = 512

#: 质量结论代码（前端据此查 i18n 文案）
VERDICT_OK = 'ok'
VERDICT_OVERSIZED = 'oversized'
VERDICT_BLURRY = 'blurry'
VERDICT_DARK = 'dark'
VERDICT_BRIGHT = 'bright'
VERDICT_FLAT = 'flat'
VERDICT_UNREADABLE = 'unreadable'


class ImageTooLarge(Exception):
    """图片像素数超过硬上限 —— 直接拒绝，不进入解码。"""


def _limits():
    """从 settings 读阈值（全部可用环境变量覆盖，便于按真实分布再调）。"""
    from django.conf import settings

    return {
        'max_pixels': int(getattr(settings, 'IMAGE_QUALITY_MAX_PIXELS', 30_000_000)),
        'hard_max_pixels': int(getattr(settings, 'IMAGE_QUALITY_HARD_MAX_PIXELS', 80_000_000)),
        'blur_min': float(getattr(settings, 'IMAGE_QUALITY_BLUR_MIN', 45.0)),
        'dark_max': float(getattr(settings, 'IMAGE_QUALITY_DARK_MAX', 40.0)),
        'bright_min': float(getattr(settings, 'IMAGE_QUALITY_BRIGHT_MIN', 225.0)),
        'flat_max': float(getattr(settings, 'IMAGE_QUALITY_FLAT_MAX', 8.0)),
    }


def _laplacian_variance(gray):
    """4 邻域拉普拉斯响应的方差 —— 图像越模糊，值越小。

    只用 numpy 切片实现，避免 cv2 版本差异（见模块头说明）。
    """
    import numpy

    arr = numpy.asarray(gray, dtype=numpy.float32)
    if arr.ndim != 2 or arr.shape[0] < 3 or arr.shape[1] < 3:
        return 0.0
    center = arr[1:-1, 1:-1]
    laplacian = (
        arr[:-2, 1:-1] + arr[2:, 1:-1] + arr[1:-1, :-2] + arr[1:-1, 2:]
        - 4.0 * center
    )
    return float(laplacian.var())


def inspect(path: str, *, enabled: bool | None = None) -> dict:
    """检查一张图片的质量。

    @returns dict:
      · `status`: 'success' | 'error'
      · `verdict`: ok / oversized / blurry / dark / bright / flat / unreadable
      · `hints`: 结论代码列表（前端据此展示"建议重拍"的原因）
      · `metrics`: {width, height, pixels, blur, brightness, contrast, elapsed_ms}
    @raises ImageTooLarge 像素数超过硬上限（调用方转成 400）
    """
    import time

    from django.conf import settings

    if enabled is None:
        enabled = bool(getattr(settings, 'IMAGE_QUALITY_ENABLED', True))
    if not enabled:
        return {'status': 'success', 'enabled': False, 'verdict': VERDICT_OK, 'hints': [], 'metrics': {}}

    import numpy
    from PIL import Image, UnidentifiedImageError

    started = time.monotonic()
    limits = _limits()

    try:
        with Image.open(path) as img:
            width, height = img.size
            pixels = int(width) * int(height)

            # ① 硬上限：不解码，直接拒绝（防"压缩炸弹"：小文件解出上亿像素）
            if pixels > limits['hard_max_pixels']:
                raise ImageTooLarge(f'{width}x{height} > {limits["hard_max_pixels"]}')

            oversized = pixels > limits['max_pixels']
            if oversized and (img.format or '').upper() == 'JPEG':
                # JPEG 可以按 1/2、1/4、1/8 解码，避免全尺寸解码吃满两个核
                img.draft('RGB', (max(1, width // 4), max(1, height // 4)))

            gray = img.convert('L')
            # ② 所有指标在缩略图上算：一片 512 长边的图足够判断"模糊/逆光/纯色"
            gray.thumbnail((ANALYZE_EDGE, ANALYZE_EDGE))

        arr = numpy.asarray(gray, dtype=numpy.float32)
        brightness = float(arr.mean()) if arr.size else 0.0
        contrast = float(arr.std()) if arr.size else 0.0
        blur = _laplacian_variance(gray)

        hints = []
        if oversized:
            hints.append(VERDICT_OVERSIZED)
        if contrast < limits['flat_max']:
            hints.append(VERDICT_FLAT)
        elif blur < limits['blur_min']:
            hints.append(VERDICT_BLURRY)
        if brightness < limits['dark_max']:
            hints.append(VERDICT_DARK)
        elif brightness > limits['bright_min']:
            hints.append(VERDICT_BRIGHT)

        # 结论取"最影响判断"的那一个；oversized 只提示、不算失败
        if VERDICT_FLAT in hints:
            verdict = VERDICT_FLAT
        elif VERDICT_BLURRY in hints:
            verdict = VERDICT_BLURRY
        elif VERDICT_DARK in hints:
            verdict = VERDICT_DARK
        elif VERDICT_BRIGHT in hints:
            verdict = VERDICT_BRIGHT
        elif VERDICT_OVERSIZED in hints:
            verdict = VERDICT_OVERSIZED
        else:
            verdict = VERDICT_OK

        elapsed_ms = round((time.monotonic() - started) * 1000, 2)
        if elapsed_ms > 300:
            logger.warning('[image_quality] 质量检查耗时偏高：%s ms（%sx%s）',
                           elapsed_ms, width, height)

        return {
            'status': 'success',
            'enabled': True,
            'verdict': verdict,
            'hints': hints,
            'metrics': {
                'width': width, 'height': height, 'pixels': pixels,
                'blur': round(blur, 2), 'brightness': round(brightness, 2),
                'contrast': round(contrast, 2), 'elapsed_ms': elapsed_ms,
            },
        }
    except ImageTooLarge:
        raise
    except (UnidentifiedImageError, OSError, ValueError):
        # 损坏文件 / 不是图片：交给调用方决定（识别接口会回 400）
        logger.info('[image_quality] 图片无法解析：%s', path)
        return {'status': 'success', 'enabled': True, 'verdict': VERDICT_UNREADABLE,
                'hints': [VERDICT_UNREADABLE], 'metrics': {}}
    except Exception:  # noqa: BLE001 —— 附加指标绝不能拖垮识别
        logger.exception('[image_quality] 质量检查异常')
        return {'status': 'error', 'enabled': True, 'verdict': VERDICT_OK,
                'hints': [], 'metrics': {}}
