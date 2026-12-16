"""置信度阈值的读取与标注（第 450 批）。

## 为什么单独一层

阈值在**每次识别**都要读一次，但改阈值是低频操作。所以：

- 读：进程内缓存 60 秒（`_CACHE_TTL`），避免每张图都查一次表；
- 写：管理端保存后**主动失效缓存**，所以"改完立刻生效"。

## 语义

`threshold_for(identifier)` 返回该类别的最小置信度：有配置用配置，否则用全局默认
（`settings.AI_MIN_CONFIDENCE`）。`describe()` 把它和本次置信度一起算成
`low_confidence` 标记 —— **阈值只影响标注，不影响是否返回结果**（见 models_threshold）。
"""
from __future__ import annotations

import time

from django.conf import settings

#: 缓存有效期（秒）。改阈值时 `invalidate()` 会立刻失效，不依赖这个时长。
_CACHE_TTL = 60.0

_cache: dict[str, float] = {}
_cache_at: float = 0.0


def default_min_confidence() -> float:
    """全局默认阈值（可在 .env 里用 `DJANGO_AI_MIN_CONFIDENCE` 调）。"""
    try:
        return float(getattr(settings, 'AI_MIN_CONFIDENCE', 0.35))
    except (TypeError, ValueError):
        return 0.35


def thresholds() -> dict[str, float]:
    """`{identifier: min_confidence}`（带 60 秒进程内缓存）。"""
    global _cache, _cache_at
    now = time.time()
    if _cache and now - _cache_at < _CACHE_TTL:
        return _cache

    from .models_threshold import ModelThreshold

    try:
        _cache = {
            row['identifier']: float(row['min_confidence'])
            for row in ModelThreshold.objects.values('identifier', 'min_confidence')
        }
        _cache_at = now
    except Exception:  # pragma: no cover - 表还没迁移时不要让识别 500
        _cache = {}
        _cache_at = now
    return _cache


def invalidate() -> None:
    """保存/重置阈值后调用 —— 保证"改完立刻生效"，不用等缓存过期。"""
    global _cache, _cache_at
    _cache = {}
    _cache_at = 0.0


def threshold_for(identifier: str) -> float:
    identifier = (identifier or '').strip()
    return thresholds().get(identifier, default_min_confidence())


def describe(identifier: str, confidence: float) -> dict:
    """返回 `{'threshold': float, 'low_confidence': bool}`。

    `confidence` 兼容 0~1 与 0~100 两种量纲（历史数据里两种都出现过）。
    """
    threshold = threshold_for(identifier)
    value = float(confidence or 0)
    if value > 1:  # 0~100 的量纲
        value = value / 100.0
    return {'threshold': round(threshold, 4), 'low_confidence': value < threshold}
