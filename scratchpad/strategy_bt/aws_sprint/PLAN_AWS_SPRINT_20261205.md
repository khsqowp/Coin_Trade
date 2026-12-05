# AWS 스프린트 0단계 · 2026-12-05

0단계는 서버의 로컬 준비와 합성 검증이다. AWS 계정 API 호출 0건, 청구액 $0이다. 기존 계획의 크레딧 약 $90 및 만료 추정일 2026-12-04는 과거 기록이다. 12월 5일 현재 사용할 수 있는 크레딧과 만료일은 확인 안 됐다. 다음 단계는 사용자가 콘솔에서 이를 확인하고 해당 단계 시작을 지시한 뒤 실행한다. 리소스는 생성 시점부터 크레딧을 소진할 수 있다. [기존 S3 계획](../S3_PLAN.md) · [기존 12월 계획](../AWS_PLAN_DEC.md)

## 서버 적재 후보 실측

`TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data`를 사용했다. 이 경로는 서버 HDD를 가리킨다. 아래 표는 경로의 총량이다. `du -sB1`은 디스크 배정 바이트, `du -sb`는 디렉터리 엔트리를 포함한 겉보기 바이트다. 파일 수는 링크를 따라가지 않고 센 일반 파일 개수다. 적재 시 정확한 청구 추정은 승인 매니페스트에 담긴 일반 파일의 바이트 합계로 다시 계산한다.

| 서버 경로 | 후보 키 접두사 | 배정 바이트 | 겉보기 바이트 | 일반 파일 |
|---|---|---:|---:|---:|
| `trading_data/external/crypto` | `raw/crypto/` | 29,209,673,728 | 29,168,300,784 | 18,287 |
| `trading_data/external/equities` | `raw/equities/` | 1,049,333,760 | 1,048,408,317 | 403 |
| `trading_data/tick/parquet` | `raw/tick/parquet/` | 1,368,014,848 | 1,366,099,384 | 315 |
| `scratchpad/strategy_bt/data_long` | `raw/bars/data_long/` | 36,102,144 | 36,072,723 | 11 |
| `scratchpad/bb_stoch_stc/data` | 보류 | 경로 없음 | 경로 없음 | 확인 안 됨 |
| **확인된 합계** | | **31,663,124,480** | **31,618,881,208 (29.45 GiB)** | **19,016** |

암호화폐 경로의 링크 3개는 업로더에서 차단한다. 5 GB를 초과하는 파일 1개는 단일 PUT 범위에서 보류한다. 1단계는 검토된 개별 파일 목록으로 시작한다. 데이터 이용권, 2026-06-01 이후 보류 구간과 혼합된 파일, 기존 매니페스트의 일치 여부를 목록 확정 전에 확인한다. 파일명만으로 데이터 경계를 판별할 수 없는 파일은 보류한다.

## 단계별 비용 및 종료 기준

| 단계 | 작업 및 통과 기준 | 비용 추정 |
|---|---|---|
| 0 · 준비 | 서버 경로·크기 확인, 로컬 어댑터·비용 가드·합성 테스트, IAM 초안. | $0 |
| 1 · 버킷과 적재 | 서울 리전의 전용 버킷 1개, 소유권 강제와 공개 차단 4종. 매 파일의 길이, SHA-256 메타데이터 및 서비스 체크섬을 `HeadObject`로 확인. 검증된 매니페스트를 마지막에 적재. | 총 후보 기준 S3 Standard $0.025/GiB·월 가정 시 약 $0.74/월. 파일당 1 PUT 및 최대 2 HEAD 추정 약 $0.12. 1회 적재 및 한 달 저장 약 $0.86. 업로더의 보수적 1개월 예약 추정 약 $1.08, 입력 상한 최대 $5. |
| 2 · EC2 스모크 | 서울 `c6i.large` 일회성 Spot 1대, 최대 30분 목표, 암호화된 12 GiB gp3 루트만 사용. 공인 IP 없는 격리 서브넷 구성, 마켓플레이스 AMI와 추가 볼륨 거부. | Spot 상한 $0.50/시간 × 0.5시간 = $0.25, gp3 $0.12/GiB·월 가정에서 30분 약 $0.002. 1일치 EBS와 여유분을 포함한 코드 예약 추정 최대 $0.348. `launch.py`가 허용하는 비용 인자 최대 **$5**. |
| 3 · 세팅 검증과 종료 | 게스트 콘솔의 실행 ID별 SHA-256 검사 성공 확인, Spot 요청 취소 및 인스턴스 terminate, 인스턴스·요청 소멸 확인. 별도 읽기 전용 감사로 EBS·스냅샷 잔존 여부 확인. 서버에서 1 MiB 이하 S3 검증 파일 1개를 읽고 영수증을 확인. | 추가 EC2 생성 $0. S3 요청·최대 1 MiB 회수 예비비 $0.01. 남겨 둔 버킷의 저장비는 1단계 요율로 계속 발생. |
| 4 · 본 연구 | **이번 승인 범위 밖**. 연구용 인스턴스, 병렬 계산, 전략 실행, 다운로드, 장부 합병, 최종 보류 구간 개봉은 별도 승인 대상. | 이번 스프린트 실행 예산 $0. |

추정은 세금, 반복 업로드 시도, 저장 기간 연장, 계정별 추가 과금 설정을 제외한다. AWS Budgets 알림에는 지연이 있다. 로컬 입찰가·예약비·실행 시간 가드는 AWS 결제 자체를 잠그지 못한다. AWS 장애, 클라이언트 강제 종료, 부팅 실패 시 종료 및 감사가 확인될 때까지 신규 실행을 중단한다. [S3 요금](https://aws.amazon.com/s3/pricing/) · [Spot 요금](https://aws.amazon.com/ec2/spot/pricing/) · [EBS 요금](https://aws.amazon.com/ebs/pricing/)

## 실행 순서

저장소 루트에서 아래 환경을 사용한다. 로컬 선택 목록과 매니페스트는 `aws_sprint/.runtime/` 아래에만 둔다. 모든 운영 명령의 기본값은 dry-run이다. `--reviewed-selection`은 로컬 매니페스트를 명시적으로 생성하며, `--apply-local`은 로컬 어댑터만 변경한다. 실제 생성·쓰기에는 `--yes-spend`와 해당 예약비를 충족하는 `--max-cost-usd`가 모두 필요하다.

```bash
cd /home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data
cd scratchpad/strategy_bt/aws_sprint
../../../.venv/bin/python -B -m unittest -v test_sprint
```

1. 승인 파일 목록은 줄당 경로 하나다. 데이터 루트 아래 파일은 `external/crypto/…`, `external/equities/…`, `tick/parquet/…` 형식이다. 장기 봉은 `scratchpad/strategy_bt/data_long/…` 형식이다. `upload.py --reviewed-selection .runtime/selection.txt --manifest .runtime/upload.json`으로 SHA-256 매니페스트를 고정하고 `--manifest .runtime/upload.json --bucket "$SPRINT_BUCKET"`으로 추정액을 확인한다. 승인된 적용 때만 두 비용 인자를 추가한다. 첫 버킷 태그 설정에 실패하면 콘솔에서 소유권과 차단 상태를 확인한다.
2. `launch.py --run-id "$SPRINT_RUN" --ami "$SPRINT_AMI" --subnet "$SPRINT_SUBNET" --security-group "$SPRINT_SG" --spot-hour-usd 0.50`으로 스모크를 검토한다. 적용 때는 두 비용 인자를 추가한다. 서버에서 신규 제출을 직렬화하고 실행 ID를 재사용하지 않는다. 게스트는 부팅 직후 OS 종료를 예약하고 호스트는 최대 실행 시간보다 5분 일찍 정리를 시작한다.
3. 종료 경로를 재실행할 때는 `teardown.py --run-id "$SPRINT_RUN" --apply`를 쓴다. `audit.py --query`로 서울 리전의 태그 자산 및 계정 공유 리소스 현황을 확인한다. 공유 리소스 카운트는 스프린트 소유를 의미하지 않는다. 필요하면 `runner.py --bucket "$SPRINT_BUCKET" --input "$SPRINT_PROBE_KEY" --result "results/$SPRINT_RUN/receipt.json"`에 두 비용 인자를 더해 S3 검증 영수증을 올린다. S3 경로는 서버에서 검증하고 EC2는 격리 상태에서 콘솔로 확인한다. 버킷의 보존 기간을 결정하고 삭제가 필요하면 별도로 인벤토리와 체크섬을 확인한 뒤 처리한다.

스모크에서 NAT, 로드밸런서, RDS, EIP, 공인 IPv4, 추가 볼륨, 외부 네트워크를 사용할 수 없다. S3에는 AWS 기본 SSE-S3와 명시적 AES256을 사용하고 업로더는 조건부 PUT으로 기존 객체를 보존한다. AWS CLI에는 격리된 저장소 내부 런타임 디렉터리를 사용한다. [RunInstances 명세](https://docs.aws.amazon.com/cli/latest/reference/ec2/run-instances.html) · [EC2 종료 동작](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-lifecycle.html)
