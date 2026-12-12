FROM python:3.13-slim-trixie AS whisper
RUN apt-get update && apt-get install -y --no-install-recommends git cmake build-essential ca-certificates && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch v1.9.6 https://github.com/ggml-org/whisper.cpp /src \
 && cmake -S /src -B /build -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DWHISPER_BUILD_TESTS=OFF -DCMAKE_BUILD_TYPE=Release \
 && cmake --build /build -j --target whisper-cli

FROM python:3.13-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-noto-cjk libgomp1 && rm -rf /var/lib/apt/lists/*
COPY --from=whisper /build/bin/whisper-cli /usr/local/bin/whisper-cli
COPY requirements.txt requirements-edit.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements-edit.txt
ENV HOME=/tmp \
    NUMBA_CACHE_DIR=/tmp/numba \
    MPLCONFIGDIR=/tmp/matplotlib \
    MEDIA_FONT=/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc \
    MEDIA_FONT_INDEX=2 \
    MEDIA_WHISPER_MODELS=/models \
    PYTHONPATH=/engine \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
ENTRYPOINT ["python"]
