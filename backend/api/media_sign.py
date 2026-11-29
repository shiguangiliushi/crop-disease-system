"""私有 media 的签名 URL（第 258 批）。

## 为什么需要签名

`/media/` 里的识别照片、咨询配图、反馈附图会**直接渲染在 `<img>` 上**，而 `<img>` 不会带
`Authorization` 头。想给这些图收权，只能把"凭什么允许你读"这一信息放进 URL ——
也就是**签名 URL**：`?sig=<HMAC>&exp=<过期时间戳>`。

## 为什么用时间戳 + HMAC 而不是直接塞 device token

把 token 放进 URL 会被写进 Nginx 访问日志、浏览器历史、Referer（`Referrer-Policy` 只能减少
不能消除）。签名是**只对这个路径、这段时限**有效的凭据：泄露的影响面小得多。
"""
from __future__ import annotations

import hashlib
import hmac
import time

#: 需要签名才能访问的 media 子目录（第 259 批起由 SignedMediaStorage 自动加签名）
PRIVATE_PREFIXES = (
    'assistant_uploads/',
    'detection_history/',
    'consult_images/',
    'feedback_images/',
)

DEFAULT_TTL = 3600  # 1 小时：足够一次页面浏览，又不会长期可用

#: 第 441 批：**可选**私有目录。这些是历史遗留的上传路径（早期版本的
#: `upload_to`,现在还在 serving），默认不私有 —— 因为一旦私有，nginx 必须把
#: 这些前缀回源给 Django（`views_media` 校验签名），只改代码不改 nginx 会让
#: 所有老图片 404。所以做成开关，两处一起改（见 docs/安全加固清单.md 第 5 条）。
PRIVATE_OPTIONAL = ('detection_uploads/',)


def private_prefixes() -> tuple[str, ...]:
    """当前生效的私有前缀清单（每次调用都读 settings，测试可 `override_settings`）。"""
    from django.conf import settings

    if getattr(settings, 'PRIVATE_DETECTION_UPLOADS', False):
        return PRIVATE_PREFIXES + PRIVATE_OPTIONAL
    return PRIVATE_PREFIXES


def _secret() -> bytes:
    from django.conf import settings

    return str(settings.SECRET_KEY).encode('utf-8')


def _digest(path: str, exp: int) -> str:
    message = f'{path}|{exp}'.encode('utf-8')
    return hmac.new(_secret(), message, hashlib.sha256).hexdigest()


def sign_path(path: str, ttl: int = DEFAULT_TTL) -> str:
    """返回 `?sig=…&exp=…` 形式的查询串（不带 `?` 由调用方决定）。"""
    exp = int(time.time()) + max(1, ttl)
    return f'sig={_digest(path, exp)}&exp={exp}'


def verify(path: str, sig: str, exp: str) -> bool:
    """校验签名与有效期。任何解析失败一律返回 False（调用方回 404）。"""
    try:
        exp_int = int(exp)
    except (TypeError, ValueError):
        return False
    if exp_int < int(time.time()):
        return False
    if not sig or len(sig) > 128:
        return False
    return hmac.compare_digest(_digest(path, exp_int), sig)


def signed_url(path: str, ttl: int = DEFAULT_TTL) -> str:
    """把 media 相对路径变成**客户端可直接用的 URL**（第 495 批）。

    ## 为什么需要它

    私有目录（`detection_uploads/` 等）只接受带签名的请求。而有些地方是
    **手拼字符串** `settings.MEDIA_URL + path` 的（识别结果里的原图/标注图），
    私有化之后这些 URL 全部 404 —— 页面看着"图片加载失败"。

    这里统一出口：
      · 私有前缀 → `/media/<path>?sig=...&exp=...`
      · 公开前缀 → `/media/<path>`（不加参数，保持可缓存）

    返回的是**相对路径**，需要绝对地址时由调用方 `request.build_absolute_uri()`。
    """
    from django.conf import settings

    clean = str(path or '').lstrip('/')
    if clean.startswith(settings.MEDIA_URL.lstrip('/')):
        clean = clean[len(settings.MEDIA_URL.lstrip('/')):]
    base = f'{settings.MEDIA_URL}{clean}'
    if any(clean.startswith(prefix) for prefix in private_prefixes()):
        return f'{base}?{sign_path(clean, ttl)}'
    return base
