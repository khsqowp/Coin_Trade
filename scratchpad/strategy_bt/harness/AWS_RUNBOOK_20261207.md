# BA5 AWS 실행 런북 · 2026-12-07

BA5는 스팟 인스턴스 한 대에서 BA1 샤드를 병렬 처리한다. 기본 실행은 서버의 오프라인 계획 출력이다. 실제 실행에는 사용자의 비용·데이터 반출 승인, `--execute`, 계획 해시와 유효기간이 맞는 로컬 승인 파일이 모두 필요하다.

## 실행 전 인프라

- 운영자가 준비한 동일 계정의 Linux x86_64 AMI, 사설 서브넷, 보안 그룹, 인스턴스 프로파일, 비공개 S3 버킷을 사용한다. AMI는 루트 EBS 매핑 한 개, `cloud-init`, `systemd`, `bash`, 고정 버전의 Python 의존성을 포함한다. `/home/noroot/CODE/Coin_Trade/.venv/bin/python`에 boto3, NumPy, pandas, PyArrow, exchange-calendars가 필요하다. AMI의 작업 코드 경로는 비워 둔다. 실행 중 패키지를 다운로드하지 않는다.
- AMI는 `/home/noroot/CODE/Coin_Trade/trading_data → /mnt/hdd2tb/trading_data` 링크와 해당 디렉터리를 제공한다. 클라우드의 대상 디렉터리는 암호화된 루트 EBS에 두고, 파일 시스템을 디스크 크기까지 확장해 작업 시작 시 40 GiB 이상을 비워 둔다.
- S3는 인스턴스와 동일 리전, 버전 관리 이력 없음, 외부 공개 차단, SSE-S3, `input/`과 `results/`에 보존 한도를 설정한다. 작업자는 S3 엔드포인트를 통해 접근한다. 워커의 S3 정책과 실행자 권한은 해당 실행 ID로 한정한다. `ba5_iam_policy.json`의 세 블록을 각각 배포용 정책으로 추출해 대문자 자리표시자를 치환한다. 서비스 연결 역할과 인스턴스 프로파일은 사전 준비 대상이다. 정책 JSON은 AWS 계정에서 실검증되지 않았다.
- AMI 운영자는 부팅 시각 동기와 독립 종료를 확인한다. 인스턴스 부팅 전 장애와 제어기 동시 장애에 대비해, 별도 운영 감시에서 `Project=CoinTradeBA5`와 만료된 `BA5Deadline` 태그를 찾아 해당 실행을 정리한다. AWS 정산은 지연될 수 있으므로 실제 청구를 보증하는 상한으로 취급할 수 없다.

## 승인할 입력과 용량

| 대상 | 승인을 받는 내용 |
|---|---|
| `input/code.tar` | `ba5_launch.py`의 고정 소스 목록. 로컬 미추적 동결 의존 파일도 개별 SHA-256으로 계획에 포함 |
| `input/config.json` | BA1 격자, TRAIN 종료일, 비교군, 스트레스, 파일 상대 경로와 SHA-256. 최대 1 MiB |
| `input/panel.parquet` | 준비된 `cache/ba1_inputs/` 아래 TRAIN 전용 Parquet 한 개. 최대 512 MiB. 계획에 크기·행 수·마감일 범위·SHA-256 기재 |
| `input/job.json` | 계획과 공유 절대 종료 시각 |
| `results/ba1_part_*.parquet` | BA1의 ZSTD Parquet 체크포인트. 객체당 최대 128 MiB. 실제 총량은 회수 시 매니페스트에 기록 |

로컬 검증기는 전체 파일을 해시하기 전에 Parquet 헤더와 footer 바이트만 읽는다. 모든 행 그룹에 세션 마감일 `date32`의 최소·최대 및 null 개수 통계가 있어야 한다. 코인은 2023-11-06, 미국·한국은 2018-10-26까지 허용한다. 한국은 현재 BA1 비대칭 비용 어댑터가 없어 실행을 거부한다. footer는 승인된 TRAIN 생성 과정에서 만들어졌다는 가정이 필요하다. 위조된 통계나 출처 자체의 정확성까지 증명하지 않는다. 상폐 원천·정산 근거와 반출 권한은 업로드 전에 확인한다. 상폐 출처 문자열은 설정에만 남고 원천 파일 자체는 전송하지 않는다.

`ba5_spec.json`은 `trading_data` 아래에 둔다. 값은 운영 환경에 맞게 바꾼다.

```json
{
  "config": "cache/ba1_inputs/ba5_sample/ba5_grid.json",
  "run_id": "ba5-sample-001",
  "account": "123456789012",
  "region": "us-east-1",
  "bucket": "ba5-example-training",
  "ami": "ami-12345678",
  "subnet": "subnet-12345678",
  "security_group": "sg-12345678",
  "profile": "BA5Worker",
  "device": "/dev/sda1",
  "instance_type": "c7i.4xlarge",
  "disk_gib": 80,
  "shards": 16,
  "attempts": 3,
  "timeout_seconds": 7200,
  "spot_usd_hour": "0.50",
  "budget_usd": "2.00",
  "overhead_reserve_usd": "0.50"
}
```

BA1 설정은 [BA1 가이드](../aws_sprint/ba1_AWS_GUIDE.md)의 입력 형식을 사용한다. 단, BA5는 JSON 설정, `checkpoint_groups` 1~128, `survivorship_gap=0.05`, 기본·비용 2배·1봉 지연, 순환이동 최소 1,000회를 요구한다. 코인은 생존 전용과 상폐 포함을 같은 설정으로 실행한다. 미국 생존 전용은 상폐 대조가 없으면 `UNPAIRED`이며 G 후보 적격은 모든 행에서 false다.

## 오프라인 계획과 승인 후 한 줄 실행

```bash
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/ba5_launch.py ba5_spec.json --plan-out ba5_plan.json
```

계획의 `input_bytes`, 파일 목록, 상한, 예상 비용, `plan_sha256`을 확인한다. 사용자가 승인했다면 본인 소유 권한 0600의 `trading_data/ba5_approval.json`에 `plan_sha256`과 UTC Unix 초 정수 `expires_at`을 기록한다. 코드를 포함한 계획이 달라지면 새 승인 파일이 필요하다. 이 파일은 인스턴스나 S3로 전송하지 않는다.

```bash
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/ba5_launch.py ba5_spec.json --execute --approval-file ba5_approval.json
```

S3 조건부 기록으로 실행 ID를 선점하고, 허용 파일을 업로드한 뒤 스팟 한 대를 시작한다. 부트스트랩이 코드 해시 확인과 종료 타이머 설정을 맡는다. 샤드별 완료 블록만 올리며, 새 인스턴스는 같은 종료 시각·동일 입력·동일 샤드 번호로 이미 올라간 블록을 복원한다. 스팟 중단에 걸린 미게시 블록은 다시 계산된다. 전송 중 파일 손상, 다른 배치 ID, 셀 ID 불일치는 실패 처리한다.

완료 또는 종료 시각 도달 후 태그가 일치하는 스팟 요청·인스턴스를 정리하고 유휴 볼륨·네트워크 인터페이스도 확인한다. Parquet과 `ba5_result.json`은 `trading_data/cache/ba5_runs/<run_id>/`로 회수한다. 완료된 체크포인트 파일별 해시를 남긴다. `ba5_cells.parquet`에는 실패·미실행까지 모든 셀의 짝 대조와 G 제한을 기록한다. 회수 검증 뒤 실행의 임시 S3 객체가 삭제된다. 작은 `claim.json`은 실행 ID 재사용을 막는다.

제어기가 중단되거나 정리가 미확인인 경우 원래 입력·코드·승인 계획을 유지한 상태에서 아래 명령을 사용한다. 승인이 만료됐으면 동일 계획에 대한 새 유효기간으로 사용자가 승인 파일을 갱신한다. 누락 셀이 있으면 부분 보고서를 보존하며 비정상 종료 코드를 반환한다.

```bash
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/ba5_teardown.py ba5_spec.json --execute --approval-file ba5_approval.json
```

## 계획 비용

아래 예시는 10,000셀, 최대 16샤드, 셀당 2~20 CPU초, 부팅·정리 0.25~0.75시간을 가정한 단일 인스턴스 범위다. 단가는 계획 입력 예시이며 현재 리전 단가나 측정 결과는 확인 안 됨이다.

| 유형 | vCPU | 가정 USD/h | 시간 | 컴퓨팅 USD |
|---|---:|---:|---:|---:|
| c7i.2xlarge | 8 | 0.357 | 0.94~7.69 | 0.34~2.75 |
| c7i.4xlarge | 16 | 0.714 | 0.60~4.22 | 0.43~3.01 |
| c7i.8xlarge | 32 | 1.428 | 0.60~4.22 | 0.85~6.03 |

실행 시간은 `min(사용자 시간 제한, floor(3600 × (예산 − 부대비용 예비분) / 스팟 입찰가) − 60 × 시도 수 − 120)` 초다. 승인 만료 시각이 더 이르면 그것을 적용한다. 입찰가로 EC2 시간당 비용을 제한하고, 위 식으로 계획상의 초과 지출을 차단한다. 예비분에는 EBS, S3 요청·저장·전송, 세금과 청구 지연을 반영한다. 실시간 청구 모니터나 계정의 강제 지출 한도는 제공되지 않는다. [AWS Spot 옵션](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_SpotMarketOptions.html), [S3 조건부 기록](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html), [EC2 스팟 요청 태그](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/concepts-spot-instances-request-tags.html)
