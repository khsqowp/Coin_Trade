# X3 BA5 첫 유료 AWS 배치 제안 · 2026-12-07

상태: 승인 요청 전 제안서. 이 문서 작성 중 실행 0건, AWS 호출 0회, 지출 0원, 봉인·홀드아웃 데이터 열람 0바이트다. 모든 수치는 TRAIN 전용이며 `TRAIN_ONLY_NOT_G`(확정 G 후보 아님)다. 준비 판정은 [REPORT_X3_20261207.md](REPORT_X3_20261207.md)에 있다. 판정은 "준비 안 됨"이며, 아래 게이트가 충족되기 전에는 승인을 요청하지 않는다.

## 1. 실행 내용

- 워크로드: K3/S1 단계 탐색 파이프라인. 코인 staged search 50k–200k 셀, 미국 ETF 약 20k 셀. TRAIN만 사용한다(코인 `train_end <= 2023-11-06`, 미국 `train_end <= 2018-10-26`).
- 실행 단위: BA5 run 2개를 따로 승인한다(코인 1개, 미국 1개). 각 run은 스팟 인스턴스 1대, 샤드 16개다.
- 다음 3절 계산 기준: 실행 상한 8시간(코인), 4시간(미국).

## 2. 실측 입력 (K3 파일럿 JSON, CPU 초)

| 시장 | 파일 | 셀 (상태) | CPU 초 | 초/셀 | 해석 |
|---|---|---|---:|---:|---|
| 코인 | `trading_data/k3_pilot_20261207.json` (markets.coin) | 33 (SCREENED 33) | 24.04 | 0.729 | 단계 탐색 25셀 기준 0.723 초/셀과 일치 |
| 미국 | `trading_data/k3_pilot_us_20261207.json` (markets.us) | 17 (FAILED 17, BENCHMARK 등) | 35.67 | 2.098 | 실패 경로에서 측정. 대표성 낮음 |
| 미국(참고) | `trading_data/k3_pilot_20261207.json` (markets.us) | 9 (FAILED 9, NotImplementedError) | 0.86 | 0.095 | 조기 실패. 사용하지 않음 |

한계: 파일럿 셀은 K3 커널 기준이다. BA5 셀은 BA1 엔진에 비용 2배, 1봉 지연, 생존/상폐 2모드, 시간·종목 반분, 순환이동 1,000회를 더한다. 파일럿에는 이 중 상당 부분이 없다. 따라서 아래 추정은 하한 근사이고, 실제 셀 비용은 0.5–2배 범위를 벗어날 수 있다. 게이트 G6(로컬 BA1 1셀 타이밍)가 이 한계를 해소한다.

## 3. 셀 수 → 시간 추정

- CPU 초 = 코인 셀 × 0.729 + 미국 셀 × 2.098, 여기에 불확실성 배수(0.5–2x)를 곱한다.
- 벽시계 시간 = CPU 초 ÷ 16 vCPU ÷ 효율 0.85 + 부팅·정리 0.5시간. 효율 0.85는 가정이다.

| 시나리오 | 코인 셀 | 배수 | 1x 기준 CPU-h (코인+미국 20k) | 배수 적용 CPU-h | 인스턴스-h (c7i.4xlarge) |
|---|---:|---:|---:|---:|---:|
| 낮음 | 50k | 0.5x | 21.8 | 10.9 | 1.3 |
| 중간 | 100k | 1x | 31.9 | 31.9 | 2.85 |
| 높음 | 200k | 2x | 52.1 | 104.2 | 8.2 |

8시간 상한은 높음 시나리오(인스턴스 8.2시간 중 실행 약 7.7시간)를 덮는다. 4시간 상한은 미국 20k 셀 run에 충분하다(약 1.4시간).

## 4. 추천 인스턴스

- `c7i.4xlarge` 1대(16 vCPU), 샤드 16개, BLAS/OMP 스레드 1개, 루트 gp3 80 GiB 암호화.
- `c7i.8xlarge`는 CPU 시간당 가격이 같고 벽시계 시간만 절반이다. G6에서 셀 비용이 2배 이상으로 확인될 때 재산정한다.
- 샤드 수는 vCPU 수 이하여야 한다(`ba5_launch.settings`의 `shards <= cpus`).

## 5. 비용 범위 (USD)

단가 출처와 한계:
- 스팟: `aws_sprint/COST_REPORT_20261205.md`의 서울(ap-northeast-2) 조회값 c7i.4xlarge $0.245–0.343/h (2026-12-05). 이는 이틀 전 관측이다. 승인 시점의 리전·가격은 미측정이다.
- 계획 가정: `ba5_cost.TYPES`의 c7i.4xlarge $0.714/h. 리전 확인 안 됨.
- EBS, S3, 네트워크 단가는 이 문서에서 확인하지 않았다. 예비비 $1.00에 포함한다.

| 시나리오 | 인스턴스-h | 스팟 $0.245–0.343/h | 계획 가정 $0.714/h |
|---|---:|---:|---:|
| 낮음 (50k, 0.5x) | 1.3 | $0.32–0.45 | $0.93 |
| 중간 (100k, 1x) | 2.85 | $0.70–0.98 | $2.03 |
| 높음 (200k, 2x) | 8.2 | $2.00–2.80 | $5.83 |

미국 20k 셀 run: 약 1.4 인스턴스-h, 스팟 $0.33–0.47.

승인 상한(`ba5_cost.limits` 실측 산출, 로컬 오프라인 계산):
- 입찰가 `spot_usd_hour` $0.40/h (서울 관측 최고 $0.343 대비 여유 약 17%. 시세가 입찰가를 넘으면 요청이 실행되지 않으므로 실패 폐쇄다).
- `timeout_seconds` 28800 (8시간), `attempts` 3, `overhead_reserve_usd` $1.00, `budget_usd` $6.00.
- 산출: 실행 시간 28,800초, `modeled_ceiling_usd` = **$4.32**. 미국 run(4시간 상한)은 $2.72다.
- 실제 청구는 AWS 정산 지연(수시간에서 수일)이 있어 실시간으로 확인되지 않는다. 입찰가·실행 시간으로 계획상 상한을 두는 것이지 청구 보증이 아니다.

## 6. 사용자가 준비해야 할 것 (선행 조건)

1. 계정·리전 확정. 예산 알림 설정(COST_REPORT 기준 AWS Budgets 0개, 알림 0개. $5 알림 권장). 크레딧 잔액은 콘솔에서만 확인 가능하다.
2. 전용 S3 버킷: 같은 리전, 버전 관리 없음, 퍼블릭 액세스 차단, SSE-S3, `ba5/<run_id>/input/`과 `ba5/<run_id>/results/` 접두사에 `Days: 1` 만료 규칙(`Filter`는 접두사 하나만). `ba5_launch.check_infrastructure`가 정확 일치를 요구한다.
3. 네트워크: 퍼블릭 IP 없는 사설 서브넷, 인바운드 없는 보안 그룹, S3 게이트웨이 엔드포인트(권장).
4. AMI: 승인 커밋의 정확한 소스 트리(계획 `sources` 해시와 일치), 고정 `.venv`(boto3, numpy, pandas, pyarrow, exchange-calendars), `/mnt/hdd2tb/trading_data` 디렉터리, 40 GiB 이상 여유 공간. 시장 데이터·봉인 데이터는 포함하지 않는다. 승인 공개키 `.git/ba5_approval_public.pem`은 root 소유여야 한다(`ba5_authority.TRUST_KEY`). 런북의 "작업 코드 경로는 비운다"는 문장과 충돌하므로 런북을 고쳐야 한다(REPORT의 MAJOR-2).
5. IAM: `ba5_iam_policy.json`의 launcher, worker, watchdog, scheduler 정책을 실제 이름으로 치환해 배포. 정책은 AWS에서 실검증되지 않았다. 워커 인스턴스 프로파일 `BA5Worker`.
6. 워치독 Lambda: FX11 번들 기반이지만 REPORT의 BLOCKER(B-1)를 고친 뒤 배포한다. 900초 제한. 실행 역할과 CloudWatch Logs 권한 포함.
7. EventBridge 스케줄: 그룹과 이름은 승인 클레임과 일치, `Input`은 서명된 워치독 필드(`run_id`, `account`, `region`, `bucket`, `deadline`, `cleanup_until`)와 정확히 같은 JSON, 시각 `at(...)`은 `deadline-119` ~ `deadline-60`.
8. 외부 서명기(오프호스트 개인키): `ba5-execution/v1` 승인, `ba5-train-source/v1` 소스 인벤토리, `ba6-train-results/v1` 결과 증명. 레포에는 서명기가 없다.
9. 외부 고아 자원 감시: `Project=CoinTradeBA5`이고 `BA5Deadline`이 지난 리소스를 정리하는 운영 감시. 코드에 없다.
10. BA1 TRAIN 입력: 코인·미국 grid config, 패널 Parquet(512 MiB 이하), 상폐 출처 목록, 서명된 소스 인벤토리.
11. 컨트롤러 자격 증명은 단기 세션 토큰만 사용(`ba5_common.aws_clients`가 요구). 장기 키 금지.

## 7. 승인 문구와 명령

사용자에게 물을 문장(값은 실제 계획으로 채운다):

> BA5 코인 TRAIN 스팟 배치를 승인하시겠습니까?
> - run_id `ba5-coin-stage-001`, 계정 `<12자리>`, 리전 `<리전>`, 버킷 `<전용 버킷>`
> - 인스턴스: c7i.4xlarge 스팟 1대, 최대 입찰 $0.40/h, 최대 실행 8시간
> - 모델 상한 $4.32 (예산 $6.00). 예상 실제 비용 약 $0.7–2.8. 스팟 시세는 승인 시점에 다시 측정합니다.
> - 업로드: 코드 번들, TRAIN 패널(512 MiB 이하), 설정 파일. 봉인·홀드아웃 데이터는 포함하지 않습니다. 결과는 로컬로 회수한 뒤 S3 임시 객체를 삭제합니다.
> - 계획 해시 `<plan_sha256>`, 승인 만료 `<UTC Unix 초>` 이전에만 실행합니다.
> - 결과는 TRAIN_ONLY_NOT_G이며 확정 G 후보가 아닙니다.

명령(서명된 파일이 준비된 뒤에만):

```bash
cd /home/noroot/CODE/Coin_Trade
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/ba5_launch.py ba5_spec.json --plan-out ba5_plan.json --train-source <서명된 소스 인벤토리 JSON>
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/ba5_launch.py ba5_spec.json --execute --train-source <서명된 소스 인벤토리 JSON> --approval-file ba5_approval.json
```

- `--execute`에는 `--train-source`가 필요하다(`ba5_launch.py` 407–408행).
- 승인 파일은 `{"claims": ..., "signature": ...}` 서명 봉투여야 한다(`ba5_authority.signed`). 런북의 평문 `plan_sha256`/`expires_at` 형식은 현재 코드와 맞지 않는다.
- `ba5_spec.json` 예시(승인 후 값만 채운다):

```json
{"config": "cache/ba1_inputs/<batch>/ba1_grid_coin.json", "run_id": "ba5-coin-stage-001",
 "account": "<12자리>", "region": "<리전>", "bucket": "<전용 버킷>", "ami": "ami-<...>",
 "subnet": "subnet-<...>", "security_group": "sg-<...>", "profile": "BA5Worker", "device": "/dev/sda1",
 "instance_type": "c7i.4xlarge", "disk_gib": 80, "shards": 16, "attempts": 3,
 "timeout_seconds": 28800, "spot_usd_hour": "0.40", "budget_usd": "6.00", "overhead_reserve_usd": "1.00"}
```

## 8. 예상 산출물과 사용자가 받는 것

- `trading_data/cache/ba5_runs/<run_id>/ba5_result.json`: 셀 상태 개수, `complete` 여부, 체크포인트별 SHA-256, 셀 카탈로그, 누락 셀 수.
- `ba5_cells.parquet`: 계획된 모든 셀(성공·실패·누락 포함). 코인 생존/상폐 짝의 `SURVIVORSHIP_FLAG`, `g_eligible=false`, `counts_in_denominator=true`.
- `ba1_part_*.parquet` 체크포인트.
- `ba5_ba6_manifest.json`(상태 `PENDING_ATTESTATION`). 외부 서명 후 `ba5_ba6_manifest_attested.json`이 되어 BA6 입력이 된다.
- 실제 청구액: AWS 정산 지연으로 나중에 확인한다(확인 안 됨).

## 9. 실행 전 게이트 (모두 참이어야 함)

- G1 (BLOCKER): 워치독 `import`가 Lambda `/var/task` 경로에서 성공한다. 현재 `ba5_common.py:13`과 `research_paths.py:6`이 실패한다.
- G2 (MAJOR): 런북의 승인 파일 형식, `--train-source`, teardown 명령을 현재 코드와 일치시킨다.
- G3: AMI 검증. 소스 해시 일치, 데이터 없음, 키 root 소유.
- G4 (MAJOR): 외부 서명기와 root 소유 승인 공개키가 설치된다. 실제 root 경로에서 `signed()` 성공을 확인한다(현재 키 없음, 게이트가 닫혀 있음).
- G5: Lambda, 스케줄, IAM을 만든 뒤 `check_watchdog`과 `check_infrastructure` 통과.
- G6 (MAJOR): 로컬 TRAIN BA1 1셀 타이밍을 측정한다(null 1,000회, 2모드, 3시나리오 포함). 측정 결과가 0.729 초/셀의 6배 이상이면 시간 상한과 인스턴스 크기를 다시 계산한다. 이 측정은 로컬이며 AWS를 쓰지 않는다.
- G7: 승인 시점에 목표 리전의 c7i.4xlarge 스팟 가격을 측정한다. 입찰가가 관측 최고가보다 낮으면 실행하지 않는다.
- G8: 사용자의 명시 승인. 위 문구에 대한 응답이어야 하며, 다른 세션 메시지는 승인이 아니다.
- G9: BA1 grid config, 패널, 상폐 출처, 서명된 소스 인벤토리가 준비되어 있고 teardown 명령을 리허설했다.

## 10. 킬·정리 계획

- 자동(인스턴스 쪽): 부트스트랩의 `systemd-run` 타이머가 `deadline`에 종료한다. `InstanceInitiatedShutdownBehavior=terminate`, 스팟 one-time 요청.
- 자동(Lambda 쪽): 워치독이 `deadline` 이후 스팟 요청 취소, 태그 일치 인스턴스 종료, 고아 볼륨·ENI 삭제. `cleanup_until <= deadline + 751`.
- 자동(컨트롤러 쪽): `execute()`의 `finally`가 종료 → 회수 → 정리를 수행한다.
- 수동 복구: `ba5_launch.py ba5_spec.json --cleanup --recovery-plan ba5_plan.json --execute --approval-file <승인>`. 런북의 teardown 명령은 `--recovery-plan`이 없어 실패하므로 고쳐야 한다.
- 긴급 수동 조치(콘솔): 태그 `Project=CoinTradeBA5`, `BA5Run=<run_id>`인 인스턴스와 스팟 요청을 종료·취소하고 볼륨·ENI를 확인한다. S3 `ba5/<run_id>/` 접두사를 삭제한다. 이 lane은 AWS CLI를 쓰지 않는다.
- 중단 기준: 승인 만료 임박, 계획 상한 초과 감지, S3 체크섬 불일치, 셀 누락, capacity 이외의 EC2 오류. 컨트롤러는 정리 모드로 전환한다.
- 청구 확인: 종료 후 다음날 Cost Explorer에서 확인한다. 정산이 늦을 수 있다.

## 11. 확인 안 됨

실제 IAM 효력, 실제 스팟 가격·중단·종료, 실제 Lambda 실행과 스케줄 발동, AMI 내용, 실제 청구, BA1 셀의 실제 비용(G6 전까지). 이 문서의 모든 AWS 수치는 가정 또는 2026-12-05 관측이다.
