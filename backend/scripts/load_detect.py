"""识别接口压测 / 性能基线（第 529 批）

    # 打本地开发服务器，5 并发 50 次
    python scripts/load_detect.py --base-url http://127.0.0.1:8000 \
        --token <token> --concurrency 5 --requests 50

    # 同时测"只读接口"（不消耗模型）与"识别接口"，结果写进 JSON
    python scripts/load_detect.py --base-url https://www.shiguangiliushi.com \
        --token <token> --concurrency 5 --requests 50 --json baseline.json

## 为什么要有这个脚本

"单机能不能扛住" 这个问题，**没有数字就只能靠感觉**。有了 P50/P95/错误率，
架构取舍就能用数据说话：

> "5 并发下识别接口 P95 = 1.9 s，错误率 0%；瓶颈在 CPU 推理（单张约 0.4 s），
>  不是数据库 —— 所以 SQLite 不是瓶颈，换 PG 也不会更快。"

## 设计取舍

- **只用标准库**（urllib + ThreadPoolExecutor）：压测脚本不该再引入 requests/httpx
  这类依赖，部署机上不一定有；
- **图片自动生成**：不依赖示例图存在，用 Pillow 合成一张 800×600 的噪声图
  （噪声图的推理耗时与真实叶片图接近，因为都是整图前向）；
- **不打印 token**：输出里只有耗时与状态码。

⚠️ 不要对生产高并发压测：识别是 CPU 密集，5~10 并发已经能吃满小机器，
打太高会真的影响线上用户。建议在低峰期、且只跑几十次。
"""

import argparse
import json
import mimetypes
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor


def build_multipart(fields, file_field, file_name, file_bytes, content_type):
    """手工拼 multipart/form-data（避免依赖 requests）。"""
    boundary = '----loadtest' + uuid.uuid4().hex
    lines = []
    for key, value in fields.items():
        lines.append(f'--{boundary}\r\n')
        lines.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n')
        lines.append(f'{value}\r\n')
    lines.append(f'--{boundary}\r\n')
    lines.append(
        f'Content-Disposition: form-data; name="{file_field}"; filename="{file_name}"\r\n')
    lines.append(f'Content-Type: {content_type}\r\n\r\n')
    body = ''.join(lines).encode('utf-8') + file_bytes + f'\r\n--{boundary}--\r\n'.encode('utf-8')
    return body, f'multipart/form-data; boundary={boundary}'


def make_sample_jpeg(width=800, height=600):
    """合成一张噪声图（不依赖样例图片）。"""
    try:
        import random

        from PIL import Image

        img = Image.new('RGB', (width, height))
        pixels = [
            (random.randint(40, 200), random.randint(80, 220), random.randint(40, 160))
            for _ in range(width * height)
        ]
        img.putdata(pixels)
        import io

        buffer = io.BytesIO()
        img.save(buffer, format='JPEG', quality=85)
        return buffer.getvalue()
    except ImportError:
        print('缺少 Pillow（pip install Pillow），无法生成样例图', file=sys.stderr)
        raise SystemExit(2)


def one_request(url, token, image_bytes, fields):
    body, content_type = build_multipart(fields, 'image', 'sample.jpg', image_bytes, 'image/jpeg')
    request = urllib.request.Request(url, data=body, method='POST')
    request.add_header('Authorization', f'Token {token}')
    request.add_header('Content-Type', content_type)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            response.read()
            code = response.status
    except urllib.error.HTTPError as exc:
        exc.read()
        code = exc.code
    except Exception as exc:  # noqa: BLE001 - 网络错误也算一次失败
        return {'ok': False, 'status': type(exc).__name__, 'seconds': time.perf_counter() - started}
    return {'ok': 200 <= code < 300, 'status': code, 'seconds': time.perf_counter() - started,
            'throttled': code == 429}


def one_get(url, token=''):
    request = urllib.request.Request(url, method='GET')
    if token:
        request.add_header('Authorization', f'Token {token}')
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            response.read()
            code = response.status
    except urllib.error.HTTPError as exc:
        exc.read()
        code = exc.code
    except Exception as exc:  # noqa: BLE001
        return {'ok': False, 'status': type(exc).__name__, 'seconds': time.perf_counter() - started}
    return {'ok': 200 <= code < 300, 'status': code, 'seconds': time.perf_counter() - started,
            'throttled': code == 429}


def percentile(values, p):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((p / 100) * (len(ordered) - 1)))))
    return ordered[index]


def summarize(name, results):
    durations = [r['seconds'] for r in results]
    ok = sum(1 for r in results if r['ok'])
    throttled = sum(1 for r in results if r.get('throttled'))
    statuses = {}
    for r in results:
        statuses[str(r['status'])] = statuses.get(str(r['status']), 0) + 1
    return {
        'name': name,
        'requests': len(results),
        'ok': ok,
        'failed': len(results) - ok,
        'throttled': throttled,
        'error_rate': round((len(results) - ok) / len(results), 4) if results else 0.0,
        'min_ms': round(min(durations) * 1000, 1) if durations else 0,
        'p50_ms': round(percentile(durations, 50) * 1000, 1),
        'p90_ms': round(percentile(durations, 90) * 1000, 1),
        'p95_ms': round(percentile(durations, 95) * 1000, 1),
        'p99_ms': round(percentile(durations, 99) * 1000, 1),
        'max_ms': round(max(durations) * 1000, 1) if durations else 0,
        'mean_ms': round(statistics.fmean(durations) * 1000, 1) if durations else 0,
        'statuses': statuses,
    }


def main():
    parser = argparse.ArgumentParser(description='识别接口性能基线')
    parser.add_argument('--base-url', default='http://127.0.0.1:8000')
    parser.add_argument('--token', default='', help='API Token（单个）')
    parser.add_argument('--tokens-file', default='',
                        help='每行一个 Token。识别接口限流 10/min/人，压测需要多个账号轮转，'
                             '否则 429 会掩盖真实耗时（本地实测过）')
    parser.add_argument('--concurrency', type=int, default=5)
    parser.add_argument('--requests', type=int, default=50, help='识别请求总数')
    parser.add_argument('--warmup', type=int, default=1,
                        help='先串行发 N 次预热（默认 1）：首次推理要加载模型，算进基线会把 P99 拉爆')
    parser.add_argument('--get-requests', type=int, default=100, help='只读接口请求总数（0=不测）')
    parser.add_argument('--detect-endpoint', default='/api/detect/')
    parser.add_argument('--get-endpoints', default='/api/pests/,/api/model-version/')
    parser.add_argument('--json', default='', help='把结果写到这个 JSON 文件')
    parser.add_argument('--image', default='', help='自备图片（默认自动生成噪声图）')
    args = parser.parse_args()

    tokens = []
    if args.tokens_file:
        with open(args.tokens_file, encoding='utf-8') as fh:
            tokens = [line.strip() for line in fh if line.strip()]
    if args.token:
        tokens.insert(0, args.token)
    if not tokens:
        print('必须给 --token 或 --tokens-file', file=sys.stderr)
        raise SystemExit(2)

    base = args.base_url.rstrip('/')
    if args.image and os.path.exists(args.image):
        image_bytes = open(args.image, 'rb').read()
        content_type = mimetypes.guess_type(args.image)[0] or 'image/jpeg'
    else:
        image_bytes = make_sample_jpeg()
        content_type = 'image/jpeg'
    print(f'样例图：{len(image_bytes) / 1024:.1f} KB（{content_type}）')
    print(f'并发 {args.concurrency}，识别 {args.requests} 次，只读 {args.get_requests} 次')

    report = {'base_url': base, 'concurrency': args.concurrency, 'runs': []}

    # ① 只读接口（先测，避免推理把 CPU 占满影响基线）
    if args.get_requests > 0 and args.get_endpoints:
        for path in [p.strip() for p in args.get_endpoints.split(',') if p.strip()]:
            url = base + path
            with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
                results = list(pool.map(
                    lambda index: one_get(url, tokens[index % len(tokens)]),
                    range(args.get_requests)))
            summary = summarize(f'GET {path}', results)
            report['runs'].append(summary)
            print_summary(summary)

    # ② 识别接口
    if args.requests > 0:
        url = base + args.detect_endpoint

        # 冷启动预热：第一次请求包含"加载权重 + 算子初始化"，可能几秒到几十秒。
        # 把它算进基线会让 P99 完全失真（本地实测被拉到 23 s）。
        for index in range(max(0, args.warmup)):
            warm = one_request(url, tokens[0], image_bytes, {'device': 'app'})
            print(f'预热 #{index + 1}：{warm["status"]}，{warm["seconds"]:.2f}s')
            if not warm['ok']:
                print('预热失败 —— 先确认模型与服务正常，再跑基线', file=sys.stderr)
                raise SystemExit(3)
        fields = {'crop_type': '', 'device': 'app'}
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            results = list(pool.map(
                lambda index: one_request(url, tokens[index % len(tokens)], image_bytes, fields),
                range(args.requests)))
        summary = summarize(f'POST {args.detect_endpoint}', results)
        report['runs'].append(summary)
        print_summary(summary)

    if args.json:
        with open(args.json, 'w', encoding='utf-8') as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print(f'\n结果已写入 {args.json}')


def print_summary(summary):
    print(f'\n== {summary["name"]} ==')
    print(f'  请求 {summary["requests"]}，成功 {summary["ok"]}，失败 {summary["failed"]}'
          f'（错误率 {summary["error_rate"]:.2%}）')
    if summary.get('throttled'):
        print(f'  ⚠️ 其中 {summary["throttled"]} 次被限流（429）—— 说明压测频率超过了'
              f'「10/min/人」，请用 --tokens-file 提供多个账号轮转')
    print(f'  P50 {summary["p50_ms"]} ms | P90 {summary["p90_ms"]} ms | '
          f'P95 {summary["p95_ms"]} ms | P99 {summary["p99_ms"]} ms | 最大 {summary["max_ms"]} ms')
    print(f'  状态码分布：{summary["statuses"]}')


if __name__ == '__main__':
    main()
