FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/model-cache HF_HUB_CACHE=/model-cache/hub HF_HUB_DISABLE_TELEMETRY=1 \
    PATH=/opt/njhe/bin:$PATH OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
RUN apt-get update && apt-get install -y --no-install-recommends python3.12 python3.12-venv ca-certificates libgomp1 libstdc++6 && rm -rf /var/lib/apt/lists/* \
 && python3.12 -m venv /opt/njhe
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir torch==2.10.0 --index-url https://download.pytorch.org/whl/cpu && \
    pip install --no-cache-dir openfhe==1.5.1.0.24.4 numpy==1.26.4 transformers==4.57.6 psutil==7.2.2 pytest==9.0.3 && \
    python -c 'import openfhe, torch, transformers; print(torch.__version__, transformers.__version__, openfhe.__file__)'
WORKDIR /repo/nanojev
CMD ["python", "-u", "-m", "tools.nanojev_he02_compiler_smoke", "--mode", "full-backbone", "--device", "cpu"]
