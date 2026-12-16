# ============================================================================
# 后端镜像（第 94 批）
# ----------------------------------------------------------------------------
# 构建：
#   docker build -t crop-disease-backend ./backend
# 运行（与 docker-compose.yml 二选一）：
#   docker run --rm -p 8000:8000 -v $(pwd)/backend/media:/app/media \
#     -e DJANGO_DEBUG=False -e DJANGO_SECRET_KEY=... \
#     -e DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1 crop-disease-backend
#
# 两点刻意选择：
#   1. **不装 requirements-dev.txt**（faker/tabulate 只有造数据的命令用）；
#   2. **带上 requirements-prod.txt**（gunicorn + whitenoise）—— 容器里没有 Nginx
#      托管静态文件，WhiteNoise 是必须的。
#
# 镜像体积提示：torch 的 CPU 轮子本身就有几百 MB，这是识别模型的代价；
# 若要多阶段瘦身，可以在 builder 阶段装依赖、运行阶段只拷 site-packages。
# ============================================================================
FROM python:3.11-slim

# ── 第 557 批续：国内构建源收敛成 ARG ──────────────────────────────────────
# 服务器上曾手工把 apt/pip 换成腾讯云镜像，并用 `git update-index --skip-worktree`
# 锁住 Dockerfile —— 于是**任何上游对 Dockerfile 的修改都会被 merge 拒绝**
# （这次就撞上了）。现在把镜像源做成构建参数：默认值仍是官方源，国内构建只要
#   docker compose build --build-arg APT_MIRROR=mirrors.tencentyun.com \
#                        --build-arg PIP_INDEX_URL=http://mirrors.tencentyun.com/pypi/simple \
#                        --build-arg PIP_TRUSTED_HOST=mirrors.tencentyun.com
# 或者直接在 compose 的 build.args 里写死（推荐，机器相关配置留在 compose）。
ARG APT_MIRROR=""
ARG PIP_INDEX_URL="https://pypi.org/simple"
ARG PIP_TRUSTED_HOST=""

# OpenCV / torch 在 slim 镜像里缺的系统库（不装会在 import cv2 时报 libGL 缺失）
RUN if [ -n "$APT_MIRROR" ]; then \
        sed -i "s/deb.debian.org/${APT_MIRROR}/g" \
            /etc/apt/sources.list.d/debian.sources /etc/apt/sources.list 2>/dev/null || true; \
    fi; \
    apt-get update && apt-get install -y --no-install-recommends \
        libglib2.0-0 \
        libgl1 \
        libsm6 \
        libxext6 \
        libxrender1 \
        fontconfig \
        fonts-wqy-zenhei \
        curl \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 先装依赖（利用层缓存：改代码不必重装 torch）
COPY requirements.txt requirements-prod.txt ./
RUN pip install --upgrade pip \
        --index-url "${PIP_INDEX_URL}" \
        ${PIP_TRUSTED_HOST:+--trusted-host "${PIP_TRUSTED_HOST}"} \
    && pip install -r requirements.txt -r requirements-prod.txt \
        --index-url "${PIP_INDEX_URL}" \
        ${PIP_TRUSTED_HOST:+--trusted-host "${PIP_TRUSTED_HOST}"}

# 再拷代码
COPY . .

# 生产默认值：容器里必须显式传 DJANGO_SECRET_KEY，否则启动会直接拒绝（settings 里有守卫）
ENV DJANGO_DEBUG=False \
    DJANGO_ALLOWED_HOSTS=* \
    DJANGO_WHITENOISE=True \
    DJANGO_SERVE_MEDIA=True \
    GUNICORN_BIND=0.0.0.0:8000 \
    GUNICORN_WORKERS=2

# collectstatic 需要 STATIC_ROOT 存在；媒体目录用卷挂出去。
#
# 第 557 批：**去掉 `|| true`**。原来那句会把"生产配置校验失败"吞掉 ——
# 构建日志里滚过去一段 Traceback，镜像照样产出，只是 staticfiles 是空的。
#
# 构建期没有运行时的环境变量，所以要显式给两个"仅构建期"的值：
#   · DJANGO_ALLOW_INSECURE=1  —— 跳过 PROD_GUARD（ALLOWED_HOSTS '*' 那条）；
#   · DJANGO_SECRET_KEY=假值   —— settings 里 DEBUG=False 且密钥仍是占位符时
#     会直接拒绝导入，这一条**在** PROD_GUARD 之前，ALLOW_INSECURE 管不到它。
# 两个值都只作用于这条 RUN，运行时会由 compose 的 env_file 覆盖。
# 真出错就让构建失败，不要再静默产出坏镜像。
RUN mkdir -p /app/staticfiles /app/media \
    && DJANGO_ALLOW_INSECURE=1 \
       DJANGO_SECRET_KEY="build-only-dummy-secret-for-collectstatic" \
       python manage.py collectstatic --noinput

# 自检：staticfiles 里至少要有东西（Django admin / DRF 的静态资源）
RUN test -n "$(ls -A /app/staticfiles)" || (echo 'collectstatic 没有产出任何文件' && exit 1)

EXPOSE 8000

# 健康检查：用项目自己的 /api/health/（不依赖任何第三方工具）
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/health/ || exit 1

# 入口：先跑迁移（幂等），再起 gunicorn
# 说明：把 migrate 放在这里是为了"一条命令能起"；多副本部署时应改成独立的 init job，
# 否则多个副本会同时跑迁移（Django 的迁移表有锁，通常没事，但不该依赖它）。
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn -c gunicorn.conf.py crop_disease_backend.wsgi:application"]
