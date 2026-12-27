FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DEBIAN_FRONTEND=noninteractive

# ffmpeg (encoding + HLS engine), aria2 (aria2c CLI + RPC engines, torrents), fonts for posters.
# Optional aria2 RPC daemon: run `aria2c --enable-rpc --rpc-listen-port=6800` and set ARIA2_RPC.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg aria2 wget2 axel fonts-dejavu-core ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN mkdir -p data data/downloads fonts Templates/fonts

# optional: N_m3u8DL-RE binary (streamdl falls back to ffmpeg when absent).
# The release is a Native-AOT musl build — it runs on this Debian image
# without a .NET runtime.  A GitHub hiccup must not break the image, so the
# fetch is best-effort and the engine simply stays unavailable.
RUN python scripts/fetch_binary.py /usr/local/bin \
    || echo "N_m3u8DL-RE unavailable — the ffmpeg HLS engine will be used"

EXPOSE 8080
CMD ["python", "bot.py"]
