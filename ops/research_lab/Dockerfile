# Memory-capped research worker image. Code and data are bind-mounted at run time, nothing is copied in.
FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
# uid/gid 1000 = host user noroot, so files written to trading_data keep the host owner.
RUN groupadd --gid 1000 lab && useradd --uid 1000 --gid 1000 --no-create-home --shell /bin/bash lab
COPY requirements-lab.txt /tmp/requirements-lab.txt
RUN pip install --no-cache-dir --only-binary=:all: -r /tmp/requirements-lab.txt \
    && pip check && rm /tmp/requirements-lab.txt
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 ARROW_NUM_THREADS=1
USER lab
WORKDIR /home/noroot/CODE/Coin_Trade
ENTRYPOINT ["/home/noroot/CODE/Coin_Trade/ops/research_lab/entrypoint.sh"]
