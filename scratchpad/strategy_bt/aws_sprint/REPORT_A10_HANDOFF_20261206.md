# 레인 A10 · 미국 방어 슬리브 조합 인계 · 2026-12-06

**6개 조합, 3개 체결 경로, 스테이징 입력 3개를 준비했다. 실제 TRAIN은 총괄 서버 1회 실행 대기다.**

## 범위와 분모

- SPY 초기 코어 50%, 60%, 70%마다 잔여분을 NEWI-36에 모두 넣는 조합과 NEWI-36·NEWI-43에 반씩 넣는 조합을 평가한다. 슬리브별 계좌로 계산하며 최초 배정 후 슬리브 사이에 자금을 이동하지 않는다. 구성 슬리브가 직접 보유하는 SPY까지 포함하면 총 SPY 노출은 코어 배정률과 다르다.
- 기존 T 결과의 T36-06(126세션·버킷 캡 0.40), Q 결과의 셀 12(252세션·가파르기 2.0)를 고정했다. 두 결과의 기본 일별 NAV에는 시나리오별 경로가 없어 조합의 실행 입력은 물리 분리 TRAIN 파일로 정했다. 신규 조합과 세 경로를 위한 구성 NAV만 재계산한다.
- 레지스트리 280건에서 A10 조합 중복 0건. 구성 모델 #278 NEWI-36과 #273 NEWI-43은 REJECT다. 레인 X는 기존 NAV 상관 진단, NEWI-16은 방어 원자재 등을 포함한 별도 설계다. 다른 레인과의 작업 양보 건은 없었다.
- **분모 +6 단일 예약**. 18개 경로는 6개 셀의 기본·비용 2배·1봉 지연이며 기준선과 함께 추가 분모 0이다. 전역 누계를 추정해 기록하지 않았다. 총괄이 실행 후 잠금 장부에서 6셀을 대사한다. 이 레인이 장부에 추가한 행은 0이다.

## 동결과 검증

| 산출물 | SHA-256 |
|---|---|
| [PREREG_A10_20261206.md](PREREG_A10_20261206.md), 동결 커밋 c6d7132 | e4d8033cd18f82263a2b28383b2c487f891d2de3755d36537de916c826760eef |
| [a10_defensive_sleeves.py](a10_defensive_sleeves.py) | c78b988805bcc4c854b635594abc704382dda365b9df20c40c824fd87ff25046 |
| [a10_test_defensive_sleeves.py](a10_test_defensive_sleeves.py) | f449f2c26e67bc6d85d601797bbc4e32640acf138ab60c8af3aa53d6517e626d |

- 독립 사전검토 `a10_prereg_review` PASS, BLOCKER 0, MINOR 3건 반영. 검토본 SHA-256 `3042cb62ae0d99a06d91f38c08e51fb4e4b571ff4e60e9f331ebcf8bbb899727`. 반기 집중도, 의존 코드 SHA, 조합별 총 SPY 노출 차이를 동결 전에 명시했다.
- 독립 코드리뷰 `a10_code_review` PASS, BLOCKER 0, MINOR 2. 합성 CLI 테스트의 실파일 로더 모킹은 아래 실파일 QA로 보완했다. 코드·입력 경로는 총괄 실행 중 교체되지 않는 운영 전제다. 리뷰 후 러너·테스트 수정 0건.
- 합성 테스트 8/8 PASS, 독립 재현 8/8 PASS. 6셀 × 3경로, 수기 시가·비용 검산, 인과성, 컷오프·0값·결측 신호 거부, 입력 변조·중복 매니페스트·심볼릭 링크 거부 및 출력 덮어쓰기 차단을 검증했다.

## 스테이징

경로는 `trading_data/aws_sprint/a10/raw/`다. 원본은 `trading_data/cache/orderblock/train_split/2018-10-26/`의 기존 승인 TRAIN 분리본이다. 정규 파일로 복사했으며 심볼릭 링크 0개, 입력 3개 합계 2,066,766바이트다.

| 매니페스트 키 | 바이트 | SHA-256 |
|---|---:|---|
| raw/cache/orderblock/train_split/2018-10-26/us_design_etf.parquet | 1,191,630 | 3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2 |
| raw/cache/orderblock/train_split/2018-10-26/cboe_index_history_train.parquet | 676,317 | 107b7ff639d362a622fc04f8d4f43453e0625ca26249884b69d19521ec60d0bb |
| raw/cache/orderblock/train_split/2018-10-26/treasury_par_yield_curve_train.parquet | 198,819 | c965879c2c605124a97e1d8d881a54fa377655fc454a5fb46b3e12e333e5e21f |

`MANIFEST.csv`는 헤더 포함 4줄, 465바이트, SHA-256 `d0fd734a49f275604b37225b00708dd661a7996064cd1ad944a83d5076bced69`이다. 러너의 입력 검증 함수로 복사본을 다시 읽어 원본 바이트와 대조했다. 실파일 적재 QA에서 ETF 51,226행·승인 11종·공통 3,510세션, 결측·0 이하·비유한 가격 및 중복 0건, 비양수·비유한 변동성 창 0건을 확인했다. VIX·금리 변화의 648개 신호일 계산창에서 결측·비양수 분산 위반은 각각 0건이다. 성과 계산 함수는 호출하지 않았다.

## 총괄 서버 실행 명령

```bash
cd /home/noroot/CODE/Coin_Trade && export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 && /home/noroot/CODE/Coin_Trade/.venv/bin/python -B scratchpad/strategy_bt/aws_sprint/a10_defensive_sleeves.py --data-root="$TRADING_DATA_DIR/aws_sprint/a10/raw" --out="$TRADING_DATA_DIR/a10_defensive_sleeves_train_server_20261206.json"
```

기대 출력은 위 JSON 1개다. `lane=A10`, `scope=TRAIN_ONLY_NOT_G`, `denominator_reserved=6`, `train_cutoff=2018-10-26`, `partial_final_year=true`, 프리레그·코드·의존 코드·매니페스트 SHA와 `input_manifest`, 구성 모델, 데이터 QA가 기록된다. `dates`는 2005-12-16~2018-10-26의 3,238세션이다. `executions`에서 기본·비용 2배의 첫 체결일은 2005-12-19, 지연의 첫 체결일은 2005-12-20, 공통 최종 시가 청산일은 2018-10-26이다. `benchmarks`는 SPY 3경로, `cells`는 A10-01~06 각 3경로다. 각 경로에는 일별 NAV, 순수익, 최대 낙폭, 연도별 수익률, 연도·반기 이익 기여 집중도가 기록된다. 셀 경로별로 2008년과 2018년 부분연도의 SPY 대비 수익 차이와 진단 결과도 기록된다. 입력 검증 실패 또는 출력이 이미 있으면 종료 코드 2로 중단한다.

## 실행 범위와 해석

실제 TRAIN 0회, TEST·홀드아웃 열람 0건, AWS 호출·신규 지출 0이다. 실제 조합 성과와 2022년 방어 성과, 외부 표본, 귀무·다중검정, 독립 엣지, 공식 codex3 재현은 확인 안 됨이다. 기존 TRAIN 승자를 같은 기간에 결합하므로 결과 해석은 TRAIN 내 방어 진단으로 제한한다. 2018년은 10월 26일까지의 부분 연도다.
