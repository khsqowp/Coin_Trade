# 레인 T 서버 실행 인계 (`NEWI-36` · `NEWI-09` · `NEWI-12`) · 2026-12-06

**`PLAN_I` 미국 ETF 신규 3가족(`NEWI-36` · `NEWI-09` · `NEWI-12`, 총 44셀) TRAIN 전용 러너 및 입력 스테이징 준비 완료.** 실제 TRAIN 실행은 총괄(Coin-Trade-Orca)의 서버 1회 실행으로 남긴다. 세 가족 모두 승인 11종 ETF 물리 분리 TRAIN 파일(`<= 2018-10-26`)만 사용하며 `TRAIN_ONLY_NOT_G`, 공식 `codex3` 미승인 상태다.

## 1. 가족 구성, 비중복 확인 및 승인 11종 제약

- **레지스트리 비중복 (`docs/research/registry.jsonl` 275건):** `NEWI-36`, `NEWI-09`, `NEWI-12` 일치 `0`건. 기존 레인 L(`#267 NEWI-35`), 레인 N(`#268 NEWI-42`, `#269 NEWI-24`), 레인 Q(`#272 NEWI-23`, `#273 NEWI-43`)와 겹치지 않는다.
- **승인 11종 ETF 전용 (Yahoo `RIGHTS_HOLD` 0종 · `US-XTREND-V5` 보존 33종 0종):**
  - `NEWI-36` (`ANTI-CONC-ALLWEATHER-TREND-US`, 12셀 `T36-01`..`T36-12`): `PLAN_I` 초안의 `RIGHTS_HOLD` ETF(`DBC, TIP, SHY`)를 전면 제외하고 승인 11종 내 4개 거시 버킷 — 성장(`SPY, QQQ`), 장기 디플레(`TLT`), 인플레(`GLD`), 중기 금리·신용(`IEF, LQD`) — 에 버킷 내부 63세션 공분산 기반 역변동성 리스크패리티 + 추세 틸트(`1.5 / 0.5`) + 단일 버킷 비중 상한 워터필링(`bucket_cap ∈ [0.35, 0.40, 0.45, 0.50]`, `trend_lookback ∈ [63, 126, 252]`, 10세션 주기, 내부점 `T36-06, T36-07`).
  - `NEWI-09` (`US-VOLSTATE-SOFTMAX-100`, 16셀 `T09-01`..`T09-16`): 기각된 `#254 US-VOLSTATE-V1`(42% 노출 현금 대기)의 저노출 실패를 해소하기 위해 승인 11종 전체의 252세션 실현변동성 중간순위 경험적 백분위 `P_i(t)`에 `softmax(-τ · P_i(t))`를 적용해 추세 없이 상시 100% 배분(`vol_window ∈ [10, 20, 40, 60]`, `tau ∈ [1.0, 2.0, 4.0, 8.0]`, 10세션 주기, 내부점 `T09-06, T09-07, T09-10, T09-11`).
  - `NEWI-12` (`US-ONID-MIDTERM-TILT`, 16셀 `T12-01`..`T12-16`): 기각된 `#252 US-ONID-V3`(3종 단타 현금 대기)의 비용 잠식을 해소하기 위해 승인 11종 전체의 중기 누적 오버나이트−장중 로그수익률 괴리(`r_tot - 2·r_id`) 상위 3종 균등 100% 배분(`lookback ∈ [20, 30, 45, 60]`, `rebal_step ∈ [10, 15, 21, 30]`, 내부점 `T12-06, T12-07, T12-10, T12-11`).

## 2. 사전 데이터 품질 QA, 사전등록 동결 및 코드 검증

- **사전 QA 실측 (`us_design_etf.parquet`, TRAIN 물리 분리 파일 `<= 2018-10-26` 전용, 전략 성과 미산출):**
  - 총 `51,226`행(`1993-01-29 ~ 2018-10-26`), 승인 11종(`DIA, EEM, EFA, GLD, IEF, IWM, LQD, MDY, QQQ, SPY, TLT`).
  - `open/close/adj_close` 결측 `0`건, 비양수(`<= 0`) `0`건, 비유한 `0`건, 중복 `(date, ticker)` `0`건, 비자정 `0`건.
  - 공통 구간(`2004-11-18 ~ 2018-10-26`, `exchange_calendars == 4.13.4` XNYS `3,510`세션 × 11종) 누락 `0`건, 사용 변동성 창(`10, 20, 40, 60, 63`세션 및 `NEWI-36` 4버킷 `sigma_B`) 비양수·비유한 `0`건.
  - 실행 시 결측·0값·비유한·중복·세션 누락·`vol <= 0` 발생 시 전 가족 즉시 fail-closed 중단 규약을 사전등록에 명시.
- **사전등록 동결 및 분모 예약:**
  - 문서: [PREREG_US_LANE_T_20261206.md](PREREG_US_LANE_T_20261206.md)
  - 린터: [lint_lane_t.py](lint_lane_t.py) (`prereg_lint.lint_fixed_profile`) **PASS** (SHA-256 `379fee691ad4df747eaa8ceeadd6823b9bf5bd9bde119a3b56c917adec96c829`)
  - 독립 사전검토: 서브에이전트 `ef5729dc` **PASS** (검토본 SHA-256 `3fe5fb62732b15bdfff9513b6c9d7f336390bd1e08848d51a045975649c083ac`, BLOCKER 0 · MINOR 5 전부 반영 후 동결)
  - 동결 커밋·해시: 커밋 `523f3a6`, SHA-256 `11be3796eec84329acd2d3761863e5270008e07800966b50d654437b931c8c92`
  - **분모 단일 예약:** **`+44`** (`NEWI-36` +12, `NEWI-09` +16, `NEWI-12` +16). 3개 경로(`base` 10bp/`t+1`, `cost_2x` 20bp/`t+1`, `delay_1bar` 10bp/`t+2`)는 동일 셀 강건성 검증으로 중복 계상 없음.
- **러너, 합성 테스트 및 독립 코드리뷰:**
  - 러너: [lane_t_us_etf.py](lane_t_us_etf.py) (562줄, SHA-256 `0cf6adff11f1c81ff8587073e41530ca8a318d156793470d7dbd2f4df4ff2f6b`)
  - 합성 테스트: [test_lane_t_us_etf.py](test_lane_t_us_etf.py) (348줄, SHA-256 `31724bdf5ac76e56285c6996b508d56466d9020aa4c4faca7ef5a2ff51fbe475`)
  - 테스트 실행 결과: `unittest` **8/8 PASS** (4.387s) — 워터필링 캡(단일·연쇄·불가), `NEWI-36`/`NEWI-09`/`NEWI-12` 수기 공식·동률 정렬·배당/분할 인자 불변성, 3가족 미래 가격 변조 접두 불변성(`lag ∈ {1, 2}`), 고정점 차감 비용 회계·`t+2 >= final` 지연 주문 생략·음수 연수익 `null` 처리, 컷오프/비자정/결측/0값/음수/`vol==0` fail-closed, 합성 E2E CLI(44셀×3경로)·덮어쓰기 차단·심볼릭 링크 차단(`data_path` 및 `O_NOFOLLOW`)·매니페스트 중복/변조 차단·경로 탈출 및 동결 SHA 불일치 차단 검증 완료.
  - 독립 코드리뷰: 서브에이전트 `dc991909` **PASS** (BLOCKER 0 · MINOR 6).

## 3. 스테이징 입력 및 기대 출력

- **스테이징 입력 루트 (`--data-root`):** `/home/noroot/CODE/Coin_Trade/trading_data/aws_sprint/t/raw` (심볼릭 링크 0개, 전량 정규 파일 확인 및 `lane_t_us_etf.verify_inputs` PASS)

| 스테이징 경로 (`--data-root` 기준) | 매니페스트 키 | 바이트 | SHA-256 |
|---|---|---:|---|
| `MANIFEST.csv` | (매니페스트 자체, 헤더+1키) | 163 | `e4e707be889b00561fbf6fe01e87f0806c52dfc34bfb0b52316baf7334279704` |
| `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` | `raw/cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` | 1,191,630 | `3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2` |

- **기대 출력 JSON 경로 (미존재 확인):** `/home/noroot/CODE/Coin_Trade/trading_data/lane_t_us_etf_train_server_20261206.json`
  - 출력 JSON 최상위 키: `lane` (`"T"`), `scope` (`"TRAIN_ONLY_NOT_G"`), `prereg_file`, `prereg_sha256` (`11be3796...`), `code_sha256` (`0cf6adff...`), `manifest_sha256` (`e4e707be...`), `input_manifest`, `train_start` (`"2004-11-18"`), `train_cutoff` (`"2018-10-26"`), `partial_final_year` (`true`), `denominator_reserved` (`44`), `data_quality`, `families` (`"NEWI-36"`, `"NEWI-09"`, `"NEWI-12"`).
  - 각 가족 객체: `settings` (`12`/`16`/`16`), `grid_shape`, `winner` (`id`, `flatness`, 6항목 `checks`, `diagnostic_pass`), `winner_base_daily_nav` (`days[0]` ~ `2018-10-26` 일별 NAV), `cells` (`base`, `cost_2x`, `delay_1bar` 각 경로별 `net_return`, `max_drawdown`, `annual_return`, `annual_positive_gain_share`, `max_annual_positive_gain_share`, `spy`, `bear_relative` [`2008`, `2018`], `annualized_turnover`, `reallocations`, `first_fill`, `last_fill`).

## 4. 총괄 실행 명령 (서버 1회 TRAIN)

```bash
cd /home/noroot/CODE/Coin_Trade && export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 && /home/noroot/CODE/Coin_Trade/.venv/bin/python -B scratchpad/strategy_bt/aws_sprint/lane_t_us_etf.py --data-root="$TRADING_DATA_DIR/aws_sprint/t/raw" --out="$TRADING_DATA_DIR/lane_t_us_etf_train_server_20261206.json"
```

## 5. 실행 안 함 · 미확인 항목

- 실제 TRAIN 실행 `0회` (총괄 1회 실행 대기), TEST(`> 2018-10-26`)·홀드아웃(`>= 2026-06-01`) 열람 `0건`, AWS 호출 및 지출 `$0`, `TRAIN_TRIALS.csv` 추가 `0행`.
- 11종 전체의 실제 배당·분할 현금장부와 `adj_close` 사후 총수익 환산의 정확한 일치, 기존 가족(`NEWI-35/42/43`, `#252`, `#254`) 및 세 가족 상호 간 실측 상관 `|ρ| < 0.5`, 거래별 PF·EV·Wilson, 무작위·순환이동 귀무검정, 전역 다중검정 보정(RC/SPA/DSR/Bonferroni), 2022년 약세장, 미사용 ETF 코호트, 공식 `codex3` 독립 재현은 모두 **확인 안 됨**이며 `TRAIN_ONLY_NOT_G`로 한정한다.
