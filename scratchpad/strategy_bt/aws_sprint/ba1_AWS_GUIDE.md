# BA1 AWS 실행 가이드

이번 작업은 서버 코드와 합성 스모크만 수행했다. 아래 절차는 **사용자가 별도로 AWS 지출과 데이터 반출을 승인한 뒤** 사용할 운영 문서다.

## 용량과 비용

초기 기준은 온디맨드 Linux x86 **c7i.4xlarge**(16 vCPU, 메모리 32 GiB)다. 작업자 1개가 샤드 1개를 처리한다. BLAS 스레드는 작업자당 1개로 두고, 먼저 작업자 16개의 합산 최대 메모리와 셀당 CPU초를 측정한다. 합산 메모리가 부족하면 호스트당 작업자를 줄인다. [AWS C7i 사양](https://aws.amazon.com/ec2/instance-types/c7i/)

아래는 셀당 **2~20 CPU초**, 서버당 유효 병렬도 **8~16**, 인스턴스당 준비·종료 **0.25~0.75시간**, 버지니아 북부 시간당 **$0.714**를 가정한 계획 범위다. 합성 70일 스모크에서 실패널 처리량을 추정하기 어렵다. 실제 리전 요금은 구매 전에 다시 확인한다. [AWS 요금 예시, 슬라이드 5](https://d1.awsstatic.com/onedam/marketing-channels/website/aws/en_US/events/approved/reinvent-2025/reinvent/2024/slides/dop/DOP323_NET-application-modernization-to-Linux-using-Amazon-Web-Services.pdf)

| 셀 수 | 인스턴스 | 논리 샤드 | 전체 CPU시간 | EC2 컴퓨팅 추정 |
|---:|---:|---:|---:|---:|
| 1,000 | 1 | 16 | 0.56~5.56시간 | $0.20~$1.04 |
| 10,000 | 4 | 64 | 5.56~55.56시간 | $0.96~$7.10 |
| 50,000 | 8 | 128 | 27.78~277.78시간 | $2.67~$29.10 |

스토리지, 요청, 전송, 로그, 세금과 재시도를 별도 계산한다. 추정 식은 `0.714 × (총 CPU시간 / 인스턴스당 유효 병렬도 + 인스턴스 수 × 준비·종료 시간)`이다. 순환이동 횟수, 펀딩 처리, 패널 폭과 리밸런스 빈도에 따라 범위를 초과할 수 있다. 승인 후 작은 작업에서 측정한 CPU시간과 메모리로 본 작업의 한도를 산정한다.

## 입력 준비와 동기화

1. 동일 Git 커밋 및 고정 의존성으로 호스트를 준비한다. Python은 `/home/noroot/CODE/Coin_Trade/.venv/bin/python`을 사용한다. 경로 가드는 `/home/noroot/CODE/Coin_Trade/trading_data` 링크가 `/mnt/hdd2tb/trading_data`를 가리킬 때만 동작하므로, 승인된 볼륨을 이 레이아웃으로 마운트한다. 런타임 임시 디렉터리와 라이브러리 캐시도 해당 데이터 루트의 `cache/ba1_runtime`에 둔다.
2. 승인된 **TRAIN 전용** 원천으로 한 개의 패널을 준비한다. 코인은 2023-11-06까지, 미국·한국은 2018-10-26까지 전부 포함 가능한 상한이다. 코인 상폐 종목의 출처는 `external/crypto/binance_delisted` 아래 원천으로 기록한다. 원천과 터미널 정산 근거를 사람이 확인한 뒤 준비된 산출물의 날짜 범위·행 수·SHA-256을 목록에 적는다. 엔진은 이 목록의 상폐 출처 문자열과 데이터 형식을 확인한다. 원천의 전수성·거래소 정산가의 진위 확인은 데이터 준비 단계에 남는다.
3. 패널은 `cache/ba1_inputs/<배치>/`의 ZSTD Parquet으로 준비한다. `date`는 세션 마감일을 나타내는 Arrow `date32`다. 각 행 그룹에는 날짜 min/max와 null count 통계가 필요하다. `date,symbol` 키는 중복 없이 사각형을 이뤄야 한다. 나머지 열은 `open,close,high,low,volume,qvol,funding,settle0,settle8,settle16,active,exit`다. 상장 전과 정산 후는 `active=0`이고, 정상 거래일은 `active=1,exit=0`이다. 마지막 거래 다음 패널 세션에 `active=0,exit=1`을 두고 `open`에 유효한 청산 단가, `settle0`에 그 시점에 정산되는 펀딩의 단위당 현금액을 넣는다. `settle0/8/16`은 포지션 수량에 곱할 금액이며 `funding`은 시그널용 비율이다. 미국 주식은 가격을 같은 기준으로 조정하고 펀딩 열 4개를 0으로 둔다. 마지막 세션 시가에 전체 포지션을 청산한다.
4. 사전 합의된 전송 목적지에 코드 릴리스 식별자, 고정 의존성, 패널 목록에 적힌 파일, YAML/JSON 설정만 전송한다. S3 사용이 승인됐다면 전용 비공개 prefix에 **파일별로** 업로드하고 인스턴스에 같은 파일만 내려받아 행 수와 SHA-256을 확인한다. 전체 `trading_data` 디렉터리 동기화는 봉인 구간을 반출하므로 대상에 포함하지 않는다.
5. 노드별 출력의 `ba1_shard_<i>_of_<N>` 폴더를 수집한다. 복사 중 끊긴 파일은 외부로 게시하기 전 체크섬을 비교하고, 완료된 `.jsonl`만 같은 데이터 루트 아래 집계 디렉터리에 설치한다. 이름이 같은 파일의 내용이 다르면 배치 원인부터 확인한다.

## 설정과 샤드

```yaml
market: crypto
train_end: '2023-11-06'
universe_modes: [survivor_only, with_delisted]
survivorship_gap: 0.05
prior_trials: 0
null_draws: 1000
scenarios:
  - {cost: 1, delay: 0}
  - {cost: 2, delay: 0}
  - {cost: 1, delay: 1}
  - {cost: 2, delay: 1}
families:
  CR-XSREV-DN:
    lookback: [1, 2, 3]
    rebal_step: [1, 2, 3]
panel:
  path: cache/ba1_inputs/ba1_train/ba1_train_panel.parquet
  sha256: '<64자리 실제 SHA-256>'
  universe: um
  delisted:
    DELSYMBOL: external/crypto/binance_delisted/data/futures/um/monthly/klines/DELSYMBOL
```

`survivorship_gap: 0.05`는 누적 순수익 격차 5%p다. `prior_trials`에는 총괄이 확정한, 기존 시도 중 이번 셀과 중복되지 않는 건수를 넣는다. `earlier_end`를 지정하면 TRAIN 전반 안에서 더 이른 종료일로 추가 검사한다. 코인은 가변 유니버스를 지원하는 C01~C05 UM 플러그인, 미국은 그 가변 유니버스 순위 플러그인과 기존 고정 ETF 플러그인을 제공한다. 미국 고정 ETF는 종목 반분 시 필수 참조 ETF를 공유하므로 그 게이트는 실패로 기록한다. 한국 컷오프는 적용되며 한국 실행기는 방향별 수수료 어댑터가 준비될 때까지 시작 단계에서 오류를 반환한다.

승인 후 호스트에서 사용할 명령이다. 설정은 위에서 검증한 파일을 사용하고, 예시는 논리 샤드 64개 중 0번이다.

```bash
cd /home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data
mkdir -p "$TRADING_DATA_DIR/cache/ba1_runtime"
export TMPDIR="$TRADING_DATA_DIR/cache/ba1_runtime"
export XDG_CACHE_HOME="$TMPDIR" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
runner=scratchpad/strategy_bt/aws_sprint/ba1_batch.py
spec=cache/ba1_inputs/ba1_train/ba1_grid.yaml
out=cache/ba1_train
.venv/bin/python -B "$runner" grid "$spec" "$out"
.venv/bin/python -B "$runner" run "$spec" "$out" --shard 0/64
# 각 인덱스 0..63를 배치하고 완료된 파일을 모은 다음 집계
.venv/bin/python -B "$runner" merge "$spec" "$out" --shard 0/64
```

셀 ID를 16진 정수로 해석한 뒤 `% N`으로 배정한다. 완료된 JSONL은 다시 읽어 배치·셀 ID와 점수 형태를 검사하고 그대로 재사용한다. 프로세스가 중단되면 같은 `i/N`로 재시작한다. 기본 실행은 실패 행도 보존하며 명시적 `--retry-failed`로만 재평가한다. 설정 또는 코드가 바뀌면 새 출력 디렉터리를 사용한다. 합친 JSON의 `status_counts`에서 실패·누락 수를 확인한다. 둘 다 보정 분모에 포함된다.

## 판정 해석

순환이동은 고정 신호 시계에서 목표 비중과 주문 일정을 함께 이동시키고, 시나리오와 상폐 처리는 유지한다. 경험적 p값은 `(1 + 관측 초과수익 이상 횟수) / (B + 1)`이다. 1,000회에서 최솟값은 1/1,001이다. 보정 분모가 50을 넘으면 이 설정으로 Bonferroni 5%를 통과할 수 없다. 추출 횟수를 늘려도 같은 TRAIN 창의 서로 다른 이동량 개수는 늘지 않는다. DSR은 저장소 기존 구현을 사용하며 독립 시도 가정에서 계산한 진단값이다.

비용 2배와 1봉 추가 지연은 각각 독립 스트레스 셀이 있어야 해당 게이트가 열린다. 첫 매수 시점의 동일가중 매수·보유를 비교 기준으로 삼고 상폐 후 해당 지분의 청산 대금은 현금으로 유지한다. 시간 반분은 각 구간에서 포지션을 새로 시작하며 신호 워밍업에는 앞선 TRAIN 이력을 쓴다. 종목 반분은 전체 패널의 고정 난수 순서로 한 번 배정하고 생존 전용 모드는 상폐 열만 제거한다. 연도 및 반기별 양의 로그수익 집중도는 각각 70% 이하여야 한다. 모든 셀은 TRAIN 스크리닝 결과로 기록한다.
