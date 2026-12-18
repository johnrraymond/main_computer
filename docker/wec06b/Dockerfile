# Build the pinned native binding for the actual x86-64 CPU baseline and SM 86.
# No model weights in either stage; compiler tools stay in the build stage.
FROM nvidia/cuda:13.0.2-devel-ubuntu24.04 AS builder
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-venv python3-dev ca-certificates build-essential cmake ninja-build \
    && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/wec06b
ENV PATH=/opt/wec06b/bin:$PATH
RUN python -m pip install --no-cache-dir --only-binary=:all: \
    numpy==2.4.6 jinja2==3.1.6 diskcache==5.6.4 typing-extensions==4.16.0 MarkupSafe==3.0.3
ENV CUDACXX=/usr/local/cuda/bin/nvcc \
    CMAKE_BUILD_PARALLEL_LEVEL=2 \
    CMAKE_ARGS="-DGGML_CUDA=ON -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=OFF -DGGML_CPU_ALL_VARIANTS=OFF -DGGML_SSE42=ON -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_BMI2=ON -DGGML_AVX_VNNI=OFF -DGGML_AVX512=OFF -DGGML_AVX512_VBMI=OFF -DGGML_AVX512_VNNI=OFF -DGGML_AVX512_BF16=OFF -DGGML_AMX_TILE=OFF -DGGML_AMX_INT8=OFF -DGGML_AMX_BF16=OFF -DCMAKE_CUDA_ARCHITECTURES=86"
RUN python -m pip install --verbose --no-cache-dir --no-deps \
    --no-binary=llama-cpp-python llama-cpp-python==0.3.37 \
    && python -m pip check

FROM nvidia/cuda:13.0.2-runtime-ubuntu24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONFAULTHANDLER=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-venv ca-certificates libgomp1 libstdc++6 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=builder /opt/wec06b /opt/wec06b
ENV PATH=/opt/wec06b/bin:$PATH
RUN python -m pip check
WORKDIR /work
ENTRYPOINT ["python", "-u", "-m", "tools.wec06b_token_detection"]
