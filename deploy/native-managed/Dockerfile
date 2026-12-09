# Isolated acceptance runtime, not a production image or native build toolchain.
FROM ubuntu:24.04
ARG FDB_VERSION=7.4.6
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl python3 python3-venv libssl3t64 libstdc++6 libgmp10 libcurl4t64 libjson-c5 libatomic1 \
    && rm -rf /var/lib/apt/lists/*
RUN set -eux; \
    for package in clients server; do \
      curl --fail --silent --show-error --location --retry 3 --max-time 300 \
        "https://github.com/apple/foundationdb/releases/download/${FDB_VERSION}/foundationdb-${package}_${FDB_VERSION}-1_amd64.deb" -o /tmp/fdb.deb; \
      dpkg-deb -x /tmp/fdb.deb /; rm /tmp/fdb.deb; \
    done; ldconfig; \
    test -x /usr/sbin/fdbserver; test -x /usr/bin/fdbcli; test -e /usr/lib/libfdb_c.so; \
    /usr/sbin/fdbserver --version; /usr/bin/fdbcli --version; \
    python3 -c "import ctypes; ctypes.CDLL('/usr/lib/libfdb_c.so')"
COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/peer && /opt/peer/bin/pip install --no-cache-dir -r /tmp/requirements.txt && /opt/peer/bin/pip check \
    && groupadd --gid 10001 lab && useradd --uid 10001 --gid 10001 --create-home lab \
    && mkdir -p /work /out && chown lab:lab /work /out
ENV PATH=/opt/peer/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin HOME=/home/lab
USER 10001:10001
WORKDIR /work
