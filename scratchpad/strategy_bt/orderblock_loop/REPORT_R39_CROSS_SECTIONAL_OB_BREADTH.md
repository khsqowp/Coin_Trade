# R39 — 교차심볼 오더블록 breadth 단일 TRAIN 진단

**판정: 반려.** breadth 통과 집합은 기준 R14보다 수치가 개선됐지만, 고정 TRAIN 선별선 M2 75%·EV +15bp·PF 1.30을 모두 통과하지 못했다. 이 적응형 필터는 독립 전략·OOS 검증·G 통과 후보가 아니다. 임계값 변경이나 재실행은 하지 않는다.

## 실행·무결성

- 상세 사전등록: `PREREG_R39_CROSS_SECTIONAL_OB_BREADTH.md`; master: `PREREG.md`의 R39 절. 코드: `search_crypto_r39_cross_sectional_ob_breadth.py`.
- 독립 레드팀 판정: 조건부 허용, P1 차단 없음. 조건은 runner 단독 장부 writer, 두 표준 lock 유지, append 직전 writer·행수 재대사였다.
- 실행 전 합성 테스트 15/15 통과. 실행 시작 시 sandbox가 lock 파일을 만들지 못해 데이터 로드 전에 종료됐다. 그 시도는 ledger나 market row에 접근하지 않았고, 권한 승인 후 writer 부재·분모를 재확인해 고정 실행을 단 한 번 완료했다.
- 실행: 2026-11-26, `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`, Binance UM TRAIN 고정 split, 완료봉 종가 cutoff `2023-11-06T16:00:00Z`. OOS/TEST·cutoff 이후 데이터·네트워크는 사용하지 않았다.
- 종료 후 장부 writer 부재, `TRAIN_TRIALS.csv` 4,217줄(헤더 포함), R39 행 1개를 확인했다. 기준 4,215행에 R39 1행이 추가된 상태이며 ledger에 저장된 Bonferroni 기록 분모는 4,216이다.
- Trial ID `R39-crypto-b435af6bfc3647a894bf4d38b617dedb`; grid SHA-256 `52aa30c58df86e9ab9b3ee79092d9b80e3250eff8a00fd5aad425f4b2b14a5ba`; code SHA-256 `ab5399303ca6bbb520d0c90e034eed94fa29569920ec8a0fc142328dc9a940fa`; TRAIN fingerprint `fdf4295ee1e1aa60981afa5bcb0294cf6f3870fd0cd6f1d49532705e3144b3b5`; split SHA-256 `3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45`.
- 사후 대사에서 ledger에 저장된 상세/master prereg hash가 현재 고정 파일과 일치했고, 저장된 code-file hash 전부 현재 코드와 일치했다. 결과를 본 뒤 사전등록을 수정하지 않았다.

## 결과

고정 35개 종목 중 cutoff-safe usable은 32개였다. R14가 7,733개 유효 setup confirmation을 만들었고, 7,729개는 완결 거래, 4개는 우측 검열이었다. setup 신호는 허용 342, 거부 6,658, peer 부족 unscorable 733으로 대사된다. 완결 거래는 허용 342, 거부 6,654, peer 부족 733으로 대사된다.

| 집합 | 완결 거래 | 목표 선도달 M2 (미조정 Wilson 95%) | 순 EV/거래 | PF | 연환산 Sharpe | 누적 일별곡선 손익 | MDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| 기준 R14 전체 | 7,729 | 60.89% (59.79–61.97%) | −20.88bp | 0.826 | −2.334 | −50.44% | 51.66% |
| breadth 허용 | 342 | 66.08% (60.91–70.90%) | +9.67bp | 1.093 | +0.171 | +1.03% | 1.81% |
| breadth 거부 | 6,654 | 60.76% (59.58–61.93%) | −21.47bp | 0.822 | −2.242 | −44.64% | 46.49% |
| peer 부족으로 판정불가 | 733 | 59.62% (56.02–63.11%) | −29.83bp | 0.746 | −1.236 | −6.83% | 6.99% |

누적 손익·Sharpe·MDD는 코드의 고정 심볼 동일가중 일별 진단곡선이다. 실제 포지션 규모·자본 배분을 명시한 실행가능 포트폴리오 수익률이 아니다. Wilson 구간은 동시 신호 군집을 보정하지 않은 기술 참고치로, 유의성·합격 근거가 아니다.

### 왜 통과하지 못했나

- 허용 신호 M2 66.08%는 기준 R14의 60.89%보다 5.19%p 높지만, 75% 기준에 8.92%p 부족하고 구간 상한도 70.90%다.
- EV는 +9.67bp로 양수지만 +15bp 선별선을 5.33bp 밑돌았다. PF 1.093도 1.30 기준에 미달했다.
- 허용 신호는 전체 완결 R14 거래의 4.43%뿐이다. 342건 중 226건 목표 선도달이며, 신호가 81개 UTC 시각·49일에 몰리고 최대 동시 시각 11개, 최대 UTC 날짜 24개였다. 거래별 표본 342개를 독립 관측으로 간주할 수 없다.
- peer eligibility가 20 미만인 유효 setup 733건은 별도 unscorable로 남겼다. 이들을 임의로 허용·거부하거나 baseline에서 지우지 않았다. 추가 4건의 검열 setup도 거래 성과 분모에서는 제외하고 audit에 남겼다.
- 수수료·슬리피지·adverse-only funding은 R14 simulator 조건 그대로다. funding 미판정 거래는 0건이다.

## 범위·다음 단계

R39는 이미 본 R14 TRAIN 신호에서 코인 간 동시 확인 breadth가 결과를 구분하는지 보는 적응형 진단이다. M2와 EV가 일부 개선된 것은 탐색 가치가 있지만 선별선에는 못 미친다. 같은 TRAIN에서 창·breadth 문턱·유니버스·청산법을 조정하지 않는다. 이 결과를 후보 2개 목표에 세지 않으며, 독립 OOS·G 또는 수익 우위라고 주장하지 않는다.

재현 명령(기준 데이터는 변경하지 말 것):

```sh
TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 /Users/user/CODE/Coin_Trade/trading_data/cache/orderblock/venv/bin/python -B scratchpad/strategy_bt/orderblock_loop/search_crypto_r39_cross_sectional_ob_breadth.py
```

사전등록은 단일 실행으로 고정됐으므로 이 명령은 결과 재생성용으로 실행하면 안 된다. 현 장부에 행이 있으므로 runner는 중복 R39를 거부한다.
