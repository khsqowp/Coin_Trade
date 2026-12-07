# BA5 AWS 실행 런북 · 2026-12-07 (Y4 개정 2026-12-08)

상태: **승인 요청 준비 안 됨 (NOT READY)**. 아래 명령은 모두 오프라인 테스트(`y4_test.py`)로 현재 코드의 argparse와 대조했다. 그러나 AMI, 서명 키, 외부 서명 TRAIN 소스 인벤토리, IAM, Lambda, 스케줄은 아직 존재하지 않으며 실측되지 않았다. 사용자의 명시 승인 없이는 아무 명령도 실행하지 않는다. 판정 근거는 `REPORT_Y4_20261208.md`에 있다.

공통 접두사: `cd /home/noroot/CODE/Coin_Trade && TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B`. `ba5_launch.py`의 스펙·플랜·승인·소스 인자 경로는 `trading_data` 기준 상대 경로다. `y4_signer.py approve`의 `--out`과 `--plan-out`도 같은 규칙이다. 키 파일과 AMI 루트는 절대 경로다.

## 1. 승인 전 사용자가 해야 할 일

1. AWS 계정·리전 확정, 예산 알림 설정(COST_REPORT 기준 알림 0개).
2. 서명 키 생성과 공개키 설치(3절). 개인키는 레포와 `trading_data` 밖에 둔다.
3. 외부 서명 TRAIN 소스 인벤토리(`ba5-train-source/v1`) 준비. 이 lane에는 생성기가 없다.
4. AMI 굽기와 내용 검증(2절). 검증 통과 전에는 실행하지 않는다.
5. IAM·Lambda·스케줄 생성(`y4_setup_aws.py`, 2절). 기본은 출력만 한다.
6. 승인 문구에 명시적으로 답한다(9절). 다른 세션 메시지는 승인이 아니다.

## 2. 실행 전 인프라

### 2.1 AMI
- 내용은 **승인 커밋의 정확한 소스 트리만**이다. 계획의 `sources`에 든 모든 파일과 해시가 일치해야 한다(워커가 `ba5_worker.py`에서 이를 검사한다). 여기에 고정 `.venv`(boto3, numpy, pandas, pyarrow, exchange-calendars), 루트 소유 신뢰 키 `.git/ba5_approval_public.pem`(0644), `trading_data → /mnt/hdd2tb/trading_data` 링크와 빈 디렉터리를 더한다.
- 시장 데이터, TRAIN 패널, 봉인 데이터, `.git` 객체 저장소는 넣지 않는다. TRAIN 입력은 실행마다 S3로 업로드한다.
- 굽기 후 검사(`"ok": true`여야 한다. 데이터형 파일, 계획에 없는 파일, 해시 불일치가 하나라도 있으면 실패한다):

```bash
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/y4_ami_manifest.py --plan /home/noroot/CODE/Coin_Trade/trading_data/ba5_plan.json --root /mnt/ami-builder-root
```
- 빌더 인스턴스는 스팟이 아닌 일반 인스턴스로 굽고, `aws ec2 create-image`로 만든 뒤 `describe-images`로 x86_64, EBS 루트 한 개 매핑을 확인한다(수동 단계).

### 2.2 S3, IAM, Lambda, 스케줄 (렌더링과 출력)
기본 실행은 파일을 렌더링하고 단계를 출력만 한다. AWS를 호출하지 않는다.

```bash
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/y4_setup_aws.py --account 123456789012 --region us-east-1 --bucket ba5-example-training --run-id ba5-sample-001 --ami ami-12345678 --subnet subnet-12345678 --security-group sg-12345678 --instance-type c7i.2xlarge --launcher-principal arn:aws:iam::123456789012:user/operator --watchdog-function ba5-watchdog-sample --watchdog-version 1 --watchdog-group ba5 --watchdog-name ba5-sample-watchdog --approval-file /home/noroot/.config/ba5-setup/ba5_approval.json --approval-public-key /home/noroot/.config/ba5-signer/approval_public.pem --out-dir /home/noroot/.config/ba5-setup/ba5-sample-001 --deadline 1900000600 --cleanup-until 1900000900
```

- `--apply`는 자동 단계(S3, IAM, 로그 그룹, Lambda 생성, 스케줄 생성)만 실행하며, 확인 문구를 정확히 입력해야 한다. AMI 굽기, `publish-version`, 루트 키 설치는 항상 수동이다.
- 워치독 정책에는 자기 로그 그룹에 대한 CloudWatch Logs 권한이 있다.
- 스케줄 시각은 `deadline-90`초(`at(...)`, UTC)이며 `deadline-119`~`deadline-60` 범위 안에 있어야 한다.
- 스케줄의 `Input`은 서명 클레임의 `run_id, account, region, bucket, deadline, cleanup_until`과 정확히 같아야 한다.
- 워치독 Lambda의 환경 변수 `BA5_WATCHDOG_APPROVAL`에는 그 실행의 서명 봉투가 들어간다(사용자 데이터에는 들어가지 않는다).

## 3. 서명 키 (y4_signer.py)

개인키는 `/home/noroot/.config/ba5-signer/` 아래 0600으로 둔다. 레포와 `trading_data`에 두지 않는다.

```bash
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/y4_signer.py keygen --dir /home/noroot/.config/ba5-signer
```

이 명령은 기본으로 출력만 한다. 실제 생성은 `--execute`를 붙인 같은 명령으로 한다. 공개키 설치는 수동이다.

```bash
sudo install -o root -g root -m 0644 /home/noroot/.config/ba5-signer/approval_public.pem /home/noroot/CODE/Coin_Trade/.git/ba5_approval_public.pem
```

**잔여 위험:** 서명기가 런처와 같은 호스트·같은 사용자에 있으면, 같은 사용자 권한을 가진 프로세스가 개인키를 읽고 스스로 승인할 수 있다. X3 제안처럼 오프호스트 서명이 더 강하다. 어느 쪽을 택할지는 사용자가 정한다.

## 4. 계획 (오프라인, 항상 먼저)

```bash
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/ba5_launch.py ba5_spec.json --plan-out ba5_plan.json --train-source ba5_train_source.json
```

`ba5_spec.json`(trading_data 안, 값은 운영 환경에 맞게 교체):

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
  "instance_type": "c7i.2xlarge",
  "disk_gib": 64,
  "shards": 8,
  "attempts": 3,
  "timeout_seconds": 7200,
  "spot_usd_hour": "0.50",
  "budget_usd": "2.00",
  "overhead_reserve_usd": "0.50"
}
```

- `--train-source`는 필수다(없으면 `--execute`가 거부한다). 실행 때 같은 파일을 써야 한다. 플랜 해시가 그 내용을 덮는다.
- 계획의 `plan_sha256`, `input_bytes`, `modeled_ceiling_usd`, `cost_table`을 확인한다. `cost_table`은 8절의 측정값을 쓴다.

## 5. 승인 (서명 봉투)

승인 파일은 `{"claims": {...}, "signature": "<hex>"}` 형태의 서명 봉투다. 평문 `plan_sha256`/`expires_at` 형식은 이제 거부된다. 아래 명령이 클레임을 플랜에 맞춰 만들고, 서명하고, 공개키로 자기 검증한 뒤 0600으로 쓴다. 검증 실패 시 아무것도 쓰지 않는다.

```bash
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/y4_signer.py approve --plan-out ba5_plan.json --private-key /home/noroot/.config/ba5-signer/approval_private.pem --public-key /home/noroot/.config/ba5-signer/approval_public.pem --start-at 1900000000 --deadline 1900003600 --cleanup-until 1900004000 --watchdog-group ba5 --watchdog-name ba5-sample-watchdog --watchdog-target arn:aws:lambda:us-east-1:123456789012:function:ba5-watchdog-sample:1 --out ba5_approval.json
```

- 시각(UNIX 초)은 예시다. `start < deadline < cleanup_until <= deadline+751`이어야 하고, `deadline-start`는 승인된 실행 시간을 넘지 못한다.
- `--watchdog-target`은 게시된 버전 번호를 포함한 Lambda ARN이다(`publish-version` 결과).
- 승인 파일은 인스턴스나 S3로 보내지 않는다.

## 6. 실행 (승인 후 한 줄)

```bash
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/ba5_launch.py ba5_spec.json --execute --train-source ba5_train_source.json --approval-file ba5_approval.json
```

실행 중 컨트롤러는 승인 파일을 S3의 `input/worker_approval.json`에 올리고, 사용자 데이터에는 그 SHA-256 핀만 넣는다. 워커는 핀을 확인한 뒤 같은 승인으로 권한을 연다. 컨트롤러 작업 단계는 `WORK_CALLS`에 명시된 EC2·S3 작업만 허용한다.

## 7. 회수와 정리

컨트롤러가 중단됐거나 정리가 확인되지 않은 경우, 플랜 영수증과 같은 승인으로 아래 명령을 쓴다. `ba5_teardown.py`는 런북 명령이 아니다. 직접 실행하면 `--train-source` 검사에서 거부된다.

```bash
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/ba5_launch.py ba5_spec.json --cleanup --recovery-plan ba5_plan.json --execute --approval-file ba5_approval.json
```

- 회수된 결과는 `cache/ba5_runs/<run_id>/`에 간다. 누락 셀이 있으면 부분 보고서를 보존하고 비정상 종료한다.
- 정리 후 `Project=CoinTradeBA5`와 `BA5Run=<run_id>` 태그가 붙은 인스턴스, 스팟 요청, 볼륨, ENI가 남지 않았는지 콘솔에서 확인한다.

## 8. 비용 (측정값, 로컬 BA1 타이밍)

`y4_time_ba1.py`는 합성 TRAIN 형태 패널(120 심볼, 1,406일, 단일 스레드)에서 실제 BA1 셀 경로를 돌렸다. 실제 시장 데이터가 아니므로 셀 비용의 실측 근거는 아직 없다. 측정 영수증은 `trading_data/cache/y4_timing/`에 있다.

| 셀 수 | 유형 (vCPU) | 시간 (h, 하한~상한) | 가정 USD/h 기준 컴퓨팅 USD (하한~상한) |
|---:|---|---:|---:|
| 10,000 | c7i.4xlarge (16) | 10.898 ~ 19.32 | 7.781 ~ 13.794 |
| 50,000 | c7i.4xlarge (16) | 53.49 ~ 93.6 | 38.192 ~ 66.83 |
| 100,000 | c7i.4xlarge (16) | 106.73 ~ 186.45 | 76.205 ~ 133.125 |
| 200,000 | c7i.4xlarge (16) | 213.209 ~ 372.15 | 152.231 ~ 265.715 |

CPU초: 20셀 평균 61.33, 상한 106.96 (합성 패널). 가정 단가 $0.714/h는 BA5 계획용 가정이며 리전 실측이 아니다.

`ba5_cost.CELL_CPU_SECONDS`는 20셀 평균(하한)과 최악 값(1셀 콜드 또는 20셀 최대 중 큰 값)을 쓴다. 이전 가정 2~20 CPU초는 쓰지 않는다. 시간 = 셀 수 × CPU초 ÷ 16 vCPU + 부팅·정리(0.25~0.75 h). 따라서 10,000셀도 c7i.4xlarge 한 대로 8시간 안에 끝나지 않는다(추정 10.9~19.3 h). 위 표는 `ba5_cost.estimate`가 산출한 값이다. 이 비용으로는 X3 제안의 50k~200k 셀 배치가 승인 상한(8시간, $6) 안에 들어가지 않는다.

## 9. 중단 기준과 승인 문구

중단 기준: 승인 만료 임박, 계획 상한 초과 감지, S3 체크섬 불일치, 셀 누락, 용량 외 EC2 오류. 중단 시 컨트롤러는 정리 모드로 전환한다.

사용자에게 물을 문장(값은 실제 계획으로 채운다):

> BA5 코인 TRAIN 스팟 배치를 승인하시겠습니까?
> - run_id `<run_id>`, 계정 `<12자리>`, 리전 `<리전>`, 버킷 `<전용 버킷>`
> - 인스턴스: `<type>` 스팟 1대, 최대 입찰 `<$/h>`, 최대 실행 `<h>`시간
> - 모델 상한 `<$>` (예산 `<$>`). 스팟 시세는 승인 시점에 다시 측정합니다.
> - 업로드: 코드 번들, TRAIN 패널, 설정 파일, 서명된 승인. 봉인·홀드아웃 데이터는 포함하지 않습니다.
> - 계획 해시 `<plan_sha256>`, 승인 만료 `<UTC Unix 초>` 이전에만 실행합니다.
> - 결과는 TRAIN_ONLY_NOT_G이며 확정 G 후보가 아닙니다.

## 10. 확인 안 됨

실제 IAM 효력, 실제 스팟 가격·중단·종료, 실제 Lambda 실행과 스케줄 발동, AMI 내용, 실제 청구, 실제 TRAIN 패널에서의 BA1 셀 비용(합성 패널 측정만 있음), 외부 서명 TRAIN 소스 인벤토리. 이 문서의 모든 AWS 수치는 가정이거나 2026-12-05 관측이다.
