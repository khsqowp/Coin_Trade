# [미동결 초안 / UNFROZEN DRAFT] 미국 ETF 고정 로스터 v2 (4셀) 정식 사전등록 (PREREG_US_ROSTER_V2_20261206)

> **문서 상태: `DRAFT_UNFROZEN` (미동결 초안 · 홀드아웃 미열람 · 신규 파라미터 격자 탐색 0건)**
> - 홀드아웃 검정 후보는 신용 `LOWDUR_315`, 상관 `B25X_15`, 실질금리·기대인플레이션 `M123_06`, 달러·국채 COT `M231_13`의 4셀이다. 기존 파라미터로 미접촉 홀드아웃에서 1회 평가한다. 네 슬리브의 등가중 조합은 비교 진단으로만 제시한다.
> - **현시점 확정된 진짜 수익 전략(G)은 `0건`이다.** 미국 누적 탐색 분모 **`N = 3,572`** (`H4 2,475 + H6 8 + H7 79 + M1 402 + M2 596 + N1 조합 12`) 기준 다중검정 보정(`DSR >= 0.95` 또는 누적 Holm `<= 0.05`)을 통과한 후보는 여전히 `0건`이며, TRAIN 조합 수치는 사후 승자 결합 편향을 포함한다.
> - **전략 가설:** 본 로스터 v2는 "강세장 수익 추월기"가 아니라 **"다중 정보원(가격+거시+포지셔닝) 기반 위기 방어 및 낙폭 압축기"** 로 정의하며, H8의 약점이었던 평시 강세장(`2012~2018`) 60/40 대비 열위와 단일 `TLT` 편중을 완화하되, 홀드아웃 판정은 엄격한 10개 반증 관문(`Holm M = 4`)으로 사전 고정한다.

---

## 1. 고정 대상 로스터 v2 (총 4셀, 신규 격자 탐색 금지)

U1의 1990~2004 시간 표본외 진단을 반영해 `B01X_18`을 제외한다. 2000~2002년 닷컴 구간 수익률은 B01X −45.76%, 동기간 60/40 −11.26%, SPX/SPY −37.55%였다. U1은 합성 ETF 대용계열을 포함하며, 이 결과는 후보 선택 근거다. 이번 홀드아웃 검정과 별개다. [U1 진단 보고서](REPORT_U1_20261206.md)

모든 개별 슬리브 파라미터는 H1·H3·M1·M2 결과에서 그대로 고정한다. **이번 라운드와 홀드아웃 검증에서 어떤 파라미터도 새로 탐색하거나 변경하지 않는다.**

- **M2 달러 COT TRAIN 선택 근거 (`M231-13` 채택 · `M218-06` 미실행 대안 기록):** N1 기록은 조합 평가 전에 선택했다고 기술한다. 선택과 조합 분석의 독립적인 선행 시각은 확인되지 않았다. M2 보고서(`REPORT_M2_20261206.md`) 단독 자격만으로 `M231-13`(`DIAG=True` 외곽 내부고원, M2 최강 순환이동 `p=0.0010, z=+3.87`, `0/13` 음수연도, 최저 회전 `2.75x`, `+7일` 지연 `Sharpe 1.11`, `QQQ=0%, TLT=0%`)을 N1의 M2 대표 1개로 기록했다. 대안 `M218-06`은 격자 가장자리(`DIAG=False`)·고회전(`3.7x`)·`2012 -4.8%` 사유로 미채택·미실행(조합 선택에 미사용)했다.
- 기존 N1의 공통 TRAIN에서는 5개 슬리브의 상관이 0.3810~0.6844였다. 이 범위에는 이번에 제외한 B01X도 포함된다. 2012~2018에는 M123↔M231이 0.771, B25X↔M231이 0.744였다. 네 후보를 독립 증거 네 건으로 해석할 수 없다.

| 로스터 ID | 슬러그 | 원천 셀 (군집) | 고정 파라미터 및 인과 신호 규칙 (`t` 종가 확정 → `t+1` 조정 시가 체결) | 목표 비중 (승인 11종 ETF 중 사용 종목) | TRAIN 단일검정 근거 (참고) |
|---|---|---|---|---|---|
| **`ROSTER2-01`** | `LOWDUR_315` | `H3J-14` (신용) | `LQD/IEF` 로그비율 `315일` 변화를 (`63일` 일간차분 표준편차 × √315)로 나눈다(`ddof=1`). 격주(`step=10`). `thr = 0.30`. | `C>=+0.30`: `SPY 60/QQQ 40`<br>`C<=-0.30`: `IEF 80/GLD 20` (`TLT=0%`)<br>그 외: `SPY 60/IEF 30/GLD 10` | 순환이동 `p=0.049`, 연회전 `1.56x`, 12~18 Sh `1.39` |
| **`ROSTER2-03`** | `B25X_15` | `B25X-15` (상관) | `SPY–TLT` 20일 상관 `ρ_20` + `SPY` 63일 수익률 `m_63`. 주간(`step=5`). `corr_thr = -0.50`. | `ρ<=-0.50`: `SPY 45/QQQ 25/TLT 30`<br>`ρ>-0.50 & m63>0`: `SPY 35/QQQ 25/GLD 25/IEF 15`<br>그 외: `IEF 50/GLD 50` | 순환이동 `p=0.009`, ex08 Sh `1.28` (단 12~18 Sh `0.99`, `TLT 30%` 주의) |
| **`ROSTER2-04`** | `M123_06` | `M123-06` (TIPS 거시) | FRED H.15 `T10YIE`·`DFII10` **PIT 2세션 지연(`shift(2)`)** 후 42일 변화량. 격주(`step=10`). `thr = 0.25`. | `ΔBE<=-0.25`: `IEF 80/GLD 20`<br>`ΔRY<=-0.25`: `SPY 50/GLD 50`<br>그 외: `SPY 100` (`QQQ=0%, TLT=0%`) | 순환이동 `p=0.017`, 내부 `DIAG=True`, 평탄 `1.00` (단 12~18 MDD `15.7%`, Sh `0.94`) |
| **`ROSTER2-05`** | `M231_13` | `M231-13` (달러·국채 COT) | CFTC Legacy Futures `DX, ZN, ZB` `spec_net` 78주 z-score (`0.5*(-z_DX) + 0.25*(z_ZN+z_ZB)`). 실제 최초 공표 시각이 거래소 종가까지 도달한 자료만 사용한다. 홀드아웃은 첫날과 금요일 종가에 신호를 내고 다음 거래 세션 시가에 체결한다. `thr = 1.00`. | `S>=+1.0`: `SPY 100`<br>`S<=-1.0`: `IEF 80/GLD 20`<br>그 외: `SPY 60/IEF 30/GLD 10` (`QQQ=0%, TLT=0%`) | 순환이동 `p=0.001 (z=+3.87)`, `DIAG=True`, `0/13` 음수연도, MDD `8.2%`, 12~18 Sh `1.19` |

### 4슬리브 등가중 비교 진단

- `COMBO_4CL_NO_B01X_EW`는 LOWDUR·B25X·M123·M231 목표 비중을 각각 25% 반영한다. 구성 슬리브 신호일의 합집합에서 당일까지 알려진 마지막 목표를 이어받고, ETF별 목표를 합산해 기본·비용 2배·한 봉 지연을 계산한다.
- 이 조합은 비교 진단이다. 별도 귀무검정·Holm·통과 판정 및 분모 예약은 4개 개별 슬리브에만 적용한다. 조합 결과에 따른 후보 승격이나 구성 변경은 금지한다. B01X가 들어간 기존 N1C-05/11 수치는 과거 TRAIN 재현에만 사용한다.
- 비상계 대조는 개별 장부의 첫 매수·매매·청산 비용을 차감한다. 달력 월말 신호의 다음 시가에 등가중으로 자본을 이전하고 이전 비용을 차감한다. 기본·비용 2배 시나리오에 적용한다.

---

## 2. 분모 예약 및 기존 탐색 분모 인정 (다중검정 투명성)

| 구분 | 셀 수 | 비고 |
|---|---:|---|
| 이미 소진된 미국 누적 탐색 분모 (`H4` ~ `H7`) | `2,562` | H4(`2,475`) + H6(`8`) + H7(`79`) |
| 레인 M1 미국 거시·VIX 탐색 추가분 | `+402` | R1(`260`) + R2(`142`) |
| 레인 M2 미국 CFTC COT 탐색 추가분 | `+596` | R1(`252`) + R2(`259`) + R3(`85`) |
| 레인 N1 3~5군집 조합 분석 추가분 (`n1_us_roster_v2_analysis`) | `+12` | 신규 6개 조합 구조 × `{EW, InvVol}` (`H8` 재현 2셀은 `+0`) |
| **현재까지 소진된 미국 누적 탐색 분모 합계** | **`3,572`** | 프로젝트 전체 누적 분모는 총괄 레지스트리 최종 대사 기준 |
| 레인 N1 v2 러너 TRAIN 재현 진단 (`--mode train`) | **`+0`** | 기집계 7셀 재현 및 진단 전용 (`cells_counted_in_denominator = 0`) |
| **동결 이후 홀드아웃 1회 검정 예정** | **`+4`** | `ROSTER2-01/03/04/05`. 미동결 상태의 신규 예약은 0건이다. |

- **사후 선택 편향 명시:** 4셀 선택에는 과거 탐색과 U1 결과가 반영돼 있다. 따라서 **TRAIN 구간 수치는 어떤 경우에도 검증 증거(G)로 사용하지 않으며**, 홀드아웃에서는 4개 동시 검정에 대해 **Holm-Bonferroni(`M = 4`)** 보정을 의무 적용한다.

---

## 3. 데이터 · PIT 규약 · 체결 · 비용 · 승인 게이트 계약

- **실행 환경:** 서버 `/home/noroot/CODE/Coin_Trade` 전용, `TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data`, `.venv/bin/python`, `research_paths` fail-closed 경로 가드 강제.
- **TRAIN 입력:** ETF는 `aws_sprint/t/raw`의 기존 SHA·크기·행 수 고정 분리본을 사용한다. FRED·COT는 `us_roster_v2_train`의 물리적 분리본 두 개만 허용한다. 승인자가 원천·물리 범위·파일 역할을 검증한 뒤 매니페스트의 SHA를 코드에 고정해야 한다. 핀 부재 시 원시 파일과 매니페스트를 열기 전에 중단한다. FRED는 `series,date,value`, COT는 `contract,as_of_date,release_date,oi,spec_net`을 요구하며 전체 행이 2018-10-26 이하이어야 한다. N1 분석의 참조는 별도의 검토된 SHA가 필요하며 날짜와 NAV를 대조한다.
- **홀드아웃 승인:** 고정 `approvals/US_HOLDOUT_V2_OK` 파일에서 승인 여부, 승인자, 타임존 포함 시각, 사전등록 SHA와 매니페스트 SHA가 모두 필요하다. 문서의 기계 판독 동결 계약이 실행 파일·전이 로컬 의존 코드 SHA, Python 및 수치 라이브러리 버전, 시드·입력 역할·종료일과 일치해야 한다.
- **역할 고정 번들:** `us_roster_v2_holdout/MANIFEST.csv`의 승인된 SHA를 객체 읽기 전에 검증한다. 매니페스트의 필드는 `key,size_bytes,sha256`이며 아래 4개 논리 키만 허용한다. 파일은 번들 디렉터리 바로 아래에 둔다.
  1. `raw/us_holdout_etf.parquet`. 승인 11종, 2004-11-18부터 2026-05-29까지 XNYS 거래일 전수, 양수·유한 가격과 고유 날짜·티커. 권리와 시점별 조정가격 계보 승인 필수.
  2. `raw/fred_h15_tips.parquet`. `series,date,value,first_available_at`. ALFRED 최초 빈티지 값 및 시간대 포함 가용 시각을 사용한다. 관측일 기준 두 XNYS 세션과 실제 배포 시각을 모두 충족한 종가부터 사용한다. 늦게 공개된 과거 관측이 이미 공개된 최신 관측을 대체할 수 없다. 2017-11-01부터 최종일까지 두 시리즈 각각 최대 10일의 관측 나이를 적용한다.
  3. `raw/cot_legacy_dx_zn_zb.parquet`. `contract,as_of_date,release_date,oi,spec_net,first_available_at`. CFTC 최초 실제 배포 시각과 XNYS 실제 폐장 시각을 비교한다. 금요일 휴장은 이전 날짜로 신호를 당기지 않는다. 세 종목 모두 관측 공백 및 종료일 후행 간격 최대 10일, 78주 워밍업, 2017-12-29 신호부터 공개 공백 최대 14일을 요구한다. 2018-12-22~2019-03-05와 2025-10-01~2025-12-31은 셧다운 공표 지연에 한해 최대 91일을 허용한다. 이 기간 설정과 실제 공표 계보는 독립 동결 검토 대상이다. 2013년 공지는 CFTC PR 6745-13, 2018~19년 공지는 PR 7864-19이다. 공지의 예정일과 실제 배포 시각은 다른 입력으로 취급한다.
  4. `raw/pit_evidence.json`. `etf`, `fred`, `cot` 각각에 역할별 `standard,sha256,source_record,reviewed_by`를 요구한다. 승인자가 ETF 권리·조정가격, ALFRED 원문 및 CFTC 최초 발표 근거를 실제로 검토한 뒤 번들 SHA를 승인한다.
- **홀드아웃 구간:** 2018-10-29부터 2026-05-29까지 XNYS 세션 전수. 2020년과 2022년은 전 거래일을 요구한다. 봉인은 2026-05-31이다. ETF 누락·초과, FRED·COT 신선도·커버리지 위반은 결과 계산 전에 중단한다. 첫 세션의 NAV는 1.0이다. 이전 이력은 지표 워밍업과 별도 2018년 약세장 검증에만 사용한다.
- **비용과 벤치마크:** 기본 10bp 편도에 다음 시가, 비용 2배 20bp, 지연 10bp에 다음다음 시가, 최종 거래일 시가 청산. SPY와 SPY/IEF 60/40에 동일 체결 규칙을 적용한다. 60/40 월말 신호는 기본·2배 비용에서 다음 달 첫 세션 시가, 지연에서 둘째 세션 시가에 체결한다.

---

## 4. 홀드아웃 정식 통과 기준 (10개 관문 전부 동시 충족 필수)

4개 슬리브 모두 유효한 순환이동 p값을 제공해야 한다. 각 항목은 H8의 8개 관문과 추가 관문 2개를 적용하며 순환이동 p값에는 Holm 4개 보정을 적용한다. **하나라도 실패하면 즉시 `REJECT_FINAL_NO_RETUNE` 확정**이다.

| # | 관문 ID | 정식 통과 조건 (사전 고정, 결과 열람 후 완화 금지) | 검증 목적 |
|---:|---|---|---|
| 1 | `positive_base_and_stress` | 기본 순수익 `> 0` **AND** 비용 2배(`20bp`) 순수익 `> 0` **AND** 1봉 지연(`t+2` 시가) 순수익 `> 0` | 비용·지연 내성 |
| 2 | `mdd_vs_spy` | 기본 `MDD <= 0.75 × SPY MDD` **AND** 비용 2배 `<= 0.80 × SPY MDD` **AND** 1봉 지연 `<= 0.80 × SPY MDD` | SPY 대비 낙폭 압축 |
| 3 | `mdd_vs_60_40` | 기본 `MDD <= BAL_60_40 MDD` | 월간 60/40 대비 방어 우위 |
| 4 | `sharpe_vs_spy_and_60_40` | 기본 `Sharpe > SPY Sharpe` **AND** `Sharpe > BAL_60_40 Sharpe` | SPY·60/40 모두 대비 위험조정 우위 |
| 5 | `bear_2022_relative` | **2022년**: `전략(기본) - SPY >= 0` **AND** `전략(기본) - BAL_60_40 >= 0` **AND** `전략(2배비용) - SPY >= 0` | 2022 금리급등·강달러 충격 직접 반증 (규칙 6) |
| 6 | `covid_2020_defense` | **2020년**: `전략 2020 MDD <= 0.85 × SPY 2020 MDD` | 급성 유동성 충격 방어 |
| 7 | `no_single_event_dependency` | `max_annual_positive_gain_share <= 0.50` **AND** 최우수 상대연도 1개 제외 구간에서 `순수익 > 0`, `Sharpe >= BAL_60_40 Sharpe`, `MDD <= 0.80 × SPY MDD` | 단일 사건 의존 금지 |
| 8 | `circular_shift_null_holm` | 신호 행의 비영점 회전을 최대 1,000개 비복원 추출한다. 가용 오프셋이 1,000개 미만이면 전수 평가한다. 시드 202612069+i. `(1+초과·동률 횟수)/(1+회전 수)` Sharpe p값에 Holm 4개 보정을 적용한 뒤 0.05 이하 | 신호 배치 검증 |
| 9 | `bear_2018_relative` | 2017-12-29 종가에 초기 신호, 2018년 첫 XNYS 시가에 진입하고 2018-12-31 종가까지 별도 장부에서 SPY 대비 수익 차가 0 이상 | 2018년 전체 상대성과 |
| 10 | `random_entry_null` | 첫 신호일과 목표 비중 순서는 고정하고 나머지 진입 신호일을 체결 가능한 세션에서 비복원 무작위 추출한다. 200회, 시드 202612169+i. 순수익 경험 p값 0.05 이하 | 무작위 진입 대비 검증 |

관문 7은 세션이 200개 이상인 달력 연도 중 SPY 대비 초과수익이 가장 큰 해를 제외한다. 동률이면 앞선 연도를 제외하고, 적격 연도가 없으면 판정을 중단한다. 일간 수익률은 수익이 귀속된 거래일의 연도로 구분하고 남은 수익률을 복리로 연결한다. 양의 이익 집중도는 부분 연도를 포함한다.

관문 8은 불규칙한 슬리브 일정에서 시간가중 익스포저와 실현 회전율을 함께 바꿀 수 있다. 오프셋 수·표본 수·최소 p값 분해능을 기록한다. 비유한 값, 범위 밖 p값 및 4개 항목 미충족은 판정 전에 중단한다.

> **구조적 실패 위험 사전 고지 (정직한 한계):**
> 1. **금리급등 위험:** LOWDUR·M123·M231은 방어 국면에 IEF를 최대 80% 편입한다. B25X도 TLT를 최대 30% 편입한다. 주식과 채권이 함께 하락하면 2022년 상대성과 관문에서 탈락할 수 있다.
> 2. **강세장 동조 위험:** 기존 TRAIN 강세장에서 M123↔M231은 0.771, B25X↔M231은 0.744였다. 재정의한 4슬리브 조합의 비용 스트레스 성과는 확인 안 됨이다.
> 3. **탈락 시 사후 변경 금지:** 위 위험이 홀드아웃에서 현실화되어 탈락하더라도 방어 자산을 현금/단기채(`SHY`)로 교체하거나 `TLT=0%` 3군집 조합(`N1C-01`)으로 갈아타 재실행하는 행위를 영구 금지한다.

---

## 5. 판정 결과 및 실패 시 처분 (재튜닝 영구 금지)

1. **`REJECT_FINAL_NO_RETUNE` (관문 1개 이상 실패 시):** 해당 항목은 영구 기각 확정, 동일 홀드아웃 재실행·파라미터/방어자산/가중치 변경 영구 금지, `ERRATA.md`에 1줄 기록 후 종결.
2. **`HOLDOUT_PASS_FORWARD_CANDIDATE` (10개 관문 전부 통과 시):** 실거래 승인 아님. ① 독립 적대 재구현(`< 1e-10`) ② 실시간 포워드 가상매매 사전등록·관찰 ③ 사용자 명시 승인 순서로만 진행.

---

## 6. SHA-256 동결 절차 (홀드아웃 실행 전 필수 순서)

1. 총괄이 지정한 독립 검토에서 차단 항목 0건을 확인한다. TRAIN 분리본 및 참조 계보, PIT 최초 빈티지와 배포 시각 근거, ETF 권리를 확인한다.
2. 코드를 확정하고 아래 동결 계약의 8개 파일 SHA 및 런타임 버전을 갱신한다. 문서와 계약 상태를 `FROZEN`으로 바꿔 커밋한 뒤 사전등록 SHA를 기록한다.
3. 사용자 승인 뒤 고정 승인 경로에 `APPROVED_US_HOLDOUT_V2=1`, `PREREG_SHA256`, `MANIFEST_SHA256`, `APPROVED_BY`, `APPROVED_AT`을 기록한다.
4. 러너가 번들을 읽기 전에 `approvals/US_HOLDOUT_V2_CONSUMED`을 배타적으로 생성한다. 동일 버전의 동시 실행·출력 이름 변경·승인 교체도 재실행할 수 없다. 완료 또는 실패는 `.status` 파일에 기록한다. 강제 중단으로 상태 파일을 쓰지 못해도 예약 파일은 유지한다. 실제 실행 전에 예약을 지우거나 변경하지 않는다.

```json freeze-contract
{
  "status": "DRAFT_UNFROZEN",
  "evaluation_end": "2026-05-29",
  "null_runs": 1000,
  "null_seed": 202612069,
  "roles": {
    "etf": "raw/us_holdout_etf.parquet",
    "fred": "raw/fred_h15_tips.parquet",
    "cot": "raw/cot_legacy_dx_zn_zb.parquet",
    "pit": "raw/pit_evidence.json"
  },
  "python_version": "3.12.3",
  "dependencies": {
    "exchange-calendars": "4.13.4",
    "numpy": "2.5.5",
    "pandas": "3.1.1",
    "pyarrow": "26.0.1"
  },
  "runtime_sha256": {
    "harness/us_roster_v2_runner.py": "03af11d1d765a210d2aae1fecf7b0f70bc03c5432ea19d3e7fea1aac04728e17",
    "harness/us_roster_runner.py": "3fde9088ad45cd3347bd7d887b5a16d2d6983744561d67ec079c74416d93d154",
    "harness/h8_roster_metrics.py": "89c9477104f9a4ba1432bbc73bbaff036862e6528c711c2079589f47489b5f87",
    "harness/m1_data.py": "ec2746d552d8aa564bffd35cafacaf3d01e7abd41f577c683ab9f5fc4ec99b6b",
    "harness/m2_cot_data.py": "6956a964624d0f72515a81f919699dd666398d7d34586b30d341a75d80b7aa9e",
    "harness/hx_us.py": "63f527398407e18397a3da2dcb7bc92756dd43bebc795181f50cc27fadb92db2",
    "aws_sprint/lane_t_us_etf.py": "0cf6adff11f1c81ff8587073e41530ca8a318d156793470d7dbd2f4df4ff2f6b",
    "orderblock_loop/research_paths.py": "c820757b5ab3d4028e90672415d7adc62930b25d27b9fe4ec76f3553f7307a0e"
  },
  "roster_slugs": [
    "LOWDUR_315",
    "B25X_15",
    "M123_06",
    "M231_13"
  ],
  "diagnostic_combo": "COMBO_4CL_NO_B01X_EW"
}
```

---

```prereg-json
{
  "status": "DRAFT_UNFROZEN",
  "prereg_id": "PREREG_US_ROSTER_V2_20261206",
  "lane": "N1",
  "market": "US_ETF_APPROVED_11_PLUS_FRED_H15_AND_CFTC_LEGACY_COT",
  "symbols": [
    "DIA",
    "EEM",
    "EFA",
    "GLD",
    "IEF",
    "IWM",
    "LQD",
    "MDY",
    "QQQ",
    "SPY",
    "TLT"
  ],
  "train_cutoff": "2018-10-26",
  "holdout_start": "2018-10-29",
  "evaluation_end": "2026-05-29",
  "lowdur_volatility_scale_sqrt_sessions": 315,
  "random_entry_trials": 200,
  "seal_cutoff": "2026-05-31",
  "train_diagnostic_cells": 0,
  "exhausted_us_denominator_with_n1": 3572,
  "train_selected_m2_choice": "M231-13",
  "unrun_m2_alternative": "M218-06",
  "roster": [
    {"id": "ROSTER2-01", "slug": "LOWDUR_315", "origin": "H3J-14", "params": {"lookback": 315, "volatility_scale_sqrt_sessions": 315, "thr": 0.3, "vol_win": 63, "step": 10}},
    {"id": "ROSTER2-03", "slug": "B25X_15", "origin": "B25X-15", "params": {"corr_win": 20, "corr_thr": -0.5, "mom_win": 63, "step": 5}},
    {"id": "ROSTER2-04", "slug": "M123_06", "origin": "M123-06", "params": {"lb": 42, "thr_bp": 0.25, "step": 10, "pit_lag_sessions": 2}},
    {"id": "ROSTER2-05", "slug": "M231_13", "origin": "M231-13", "params": {"win_wk": 78, "thr": 1.0, "cadence": "train_week_end_holdout_friday", "pit": "holdout_first_publication_at_close"}}
  ],
  "execution": {
    "signal": "close_t",
    "fill": "adj_open_t+1",
    "delay_fill": "adj_open_t+2",
    "base_fee_bp_oneway": 10,
    "stress_fee_bp_oneway": 20
  },
  "approval_token_relpath": "approvals/US_HOLDOUT_V2_OK",
  "holdout_gates": {
    "positive_base_2x_delay": true,
    "mdd_max_ratio_vs_spy_base": 0.75,
    "mdd_max_ratio_vs_spy_stress": 0.8,
    "mdd_le_60_40": true,
    "sharpe_gt_spy_and_60_40": true,
    "bear_2022_rel_ge_0_vs_spy_and_60_40_and_2x_vs_spy": true,
    "covid_2020_mdd_max_ratio_vs_spy": 0.85,
    "max_annual_positive_gain_share_le": 0.5,
    "ex_best_rel_year_net_gt_0_and_sharpe_ge_60_40_and_mdd_le_0_80_spy": true,
    "circular_shift_null_max_distinct_offsets": 1000,
    "bear_2018_vs_spy_min": 0.0,
    "random_entry_p_max": 0.05,
    "circular_shift_seed": 202612069,
    "holm_alpha_m4": 0.05
  },
  "failure_disposition": "REJECT_FINAL_NO_RETUNE",
  "roster_cells_planned_holdout": 4,
  "roster_cells_reserved_holdout": 0,
  "combo_diagnostic": {
    "slug": "COMBO_4CL_NO_B01X_EW",
    "sleeves": [
      "LOWDUR_315",
      "B25X_15",
      "M123_06",
      "M231_13"
    ],
    "weight_per_sleeve": 0.25,
    "holm_included": false
  }
}
```
