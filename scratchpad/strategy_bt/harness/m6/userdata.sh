#!/bin/bash
# M6 worker (c7i.16xlarge, 64 vCPU): one job, uploads, then powers off (launched with terminate-on-shutdown). Hard stop after 8 hours.
shutdown -h +480
B=s3://coin-sprint-302263081555-apne2/z12/m6_20261227; export AWS_DEFAULT_REGION=ap-northeast-2 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
mkdir -p /work/out; cd /work; exec >out/boot.log 2>&1
( while sleep 60; do aws s3 sync /work/out $B/results/ --only-show-errors; done ) &
( set -e
  dnf -y -q install python3.12 python3.12-pip libgomp
  aws s3 sync $B/input/ input/ --only-show-errors; (cd input && sha256sum -c SHA256SUMS)
  python3.12 -m venv venv; venv/bin/pip -q install --only-binary=:all: numpy==2.5.5 scipy==1.18.1 lightgbm==4.7.0
  cd input; ../venv/bin/python -B test_m6.py
  ../venv/bin/python -B -u run.py panel.npz /work/out --null-reps 200 --workers $(nproc --all) --prefix-result prefix_result.json
) > out/run.log 2>&1
echo "{\"exit_code\":$?,\"end\":$(date +%s)}" > out/STATUS
(cd out && sha256sum $(ls | grep -v SHA) > SHA256SUMS); for i in $(seq 30); do aws s3 sync /work/out $B/results/ && break; sleep 20; done; shutdown -h now
