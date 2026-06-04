#描述如何构建容器镜
# 第1步:基于哪个系统镜像
FROM python:3.11-slim

# 安装系统依赖（Playwright浏览器需要）
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget \
    gnupg \
    ca-certificates \
    fonts-liberation \
    libasound2 \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libcups2 \
    libdbus-1-3 \
    libdrm2 \
    libgbm1 \
    libgtk-3-0 \
    libnspr4 \
    libnss3 \
    libx11-xcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxkbcommon0 \
    libxrandr2 \
    xdg-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
# 设置工作目录,后续命令都在/app目录下执行，相当于cd /app

# 复制依赖文件
COPY requirements.txt .

# 安装Python依赖:--no-cache-dir 不缓存，减小体积
RUN pip install --no-cache-dir -r requirements.txt

# 安装Chromium浏览器（Playwright）
RUN playwright install chromium --with-deps

# 复制项目代码
COPY . .

# Docker 容器内运行需要的关键参数：
# --no-sandbox          容器内运行Chromium必须（绕过沙箱限制）
# --disable-dev-shm-usage 避免/dev/shm空间不足导致崩溃
ENV PLAYWRIGHT_CHROMIUM_ARGS="--no-sandbox --disable-dev-shm-usage --disable-gpu"
#设置环境变量，告诉 Playwright 启动 Chromium 时加这些参数

# 默认命令：整点调度 + 立即执行一次。容器启动后默认执行的命令
CMD ["python", "main.py", "--schedule", "--now"]
