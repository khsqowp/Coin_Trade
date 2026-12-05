# 레인 I · 결과 기반 실패 진단 및 신규 연구 계획 44종 · 2026-12-05

> **지위와 실행 경계 (사실 확인):** 이 문서는 **계획 초안**이다. 레인 I에서 백테스트 실행·AWS API 호출·돈 지출·홀드아웃(`>= 2026-06-01`) 열람·신규 사전등록 고정 및 분모 산입은 모두 **0건(비용 $0, 신규 분모 +0)**이다. AWS 크레딧 잔액·만료일(과거 추정 2026-12-04 이후 유효성), 실행 당일 서울 Spot 실시간 단가, `Kraken_OHLCVT_Full.zip` 내부 상폐 페어 완전성, 역사적 `TRAIN_TRIALS.csv` 전체 중복 대사 확정값(`N_hist`)은 현재 **확인 안 됨**이다. 본 계획은 G 통과를 주장하지 않으며, 사전등록 → 독립 사전검토 → 고정 → 경로 가드·합성 테스트 → 독립 코드검토를 모두 통과하기 전에는 단 1건의 잡도 실행하지 않는다.

---

## 0. 레인 경계 및 비중복 보증

- **데이터 루트 고정:** `TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data` (서버 보유분 및 레인 H S3 `s3://coin-sprint-302263081555-apne2/raw/` 기적재 파일만 사용, 신규 유료 구매 $0).
- **레인 E/H([PLAN_AWS_SPRINT_20261205.md](PLAN_AWS_SPRINT_20261205.md), [UPLOAD_REPORT_20261205.md](UPLOAD_REPORT_20261205.md)):** 0단계 인프라 및 S3 `raw/` 14,479개(29.25 GiB) 적재 완료.
- **레인 F([PLAN_F_COMBO_SENSITIVITY_20261205.md](PLAN_F_COMBO_SENSITIVITY_20261205.md)):** 기존 보류 후보 4+1종(`#77 dual_thrust`, `#76 donchian70`, `#79 momentum-rotation`, `#80 regime-overlay-c`, 조건부 `#260 OB-R49`) 민감도·조합 114셀. **레인 I는 이 5종을 단독·조합 어디에도 포함하지 않는다.**
- **레인 G([PLAN_G_NEW_FAMILIES_20261205.md](PLAN_G_NEW_FAMILIES_20261205.md)):** 신규 24종(`NEWG-CR-01~12`, `NEWG-US-01~12`, 536설정). **레인 I 44계획(`NEWI-01~44`)은 레인 G 24종과 입력·경제 가설·조합 구성이 0건 겹치도록 독립 설계했다.**
- **영구 제외 준수:** ① 펀딩비 차익거래(Cash-and-Carry) 0건(`AGENTS.md §2.11`), ② 한국 ETF 0건(`#241 KR-ETF-CLOSURE`, K7 대기), ③ 미국 개별주 생존편향 패널 0건(D10 대기), ④ `US-XTREND-V5` 미사용 보존 33 ETF(`BKF, BND, DBA, DBB, DBE, DBO, DXJ, EMB, FXA, FXB, FXC, FXE, FXF, FXY, GDX, GSG, ITB, KBE, MUB, SHV, UDN, UNG, VB, VBK, VBR, VEA, VGK, VIG, VTV, VUG, VWO, XOP, XRT`) **0종 사용**, ⑤ 차단 입력(XNYS 사후 임시휴장 `#257`, CFTC COT `#258`, CBOE VX 선물 `#259`, ALFRED 미확인 FRED 수정 계열 `#251`, 봉인 홀드아웃 구간인 `tick/parquet` `2026-10~11`) **0건 사용**.

---

## 1. 과거 연구 전수 분석 (`registry.jsonl` 264행 + `TRAIN_TRIALS.csv` 4,344행)

> **근거 파일:** [`docs/research/registry.jsonl`](../../../docs/research/registry.jsonl) (264행: 코인 132 + 주식 132), [`docs/research/INDEX.md`](../../../docs/research/INDEX.md), [`scratchpad/strategy_bt/orderblock_loop/TRAIN_TRIALS.csv`](../orderblock_loop/TRAIN_TRIALS.csv) (사용자 명시 지시로 집계 요약만 열람, 총 4,344행·11열·134 하위그룹), [`REPORT_C_REGISTRY_BACKFILL_20261204.md`](../orderblock_loop/REPORT_C_REGISTRY_BACKFILL_20261204.md), [`REPORT_A_20261204.md`](../orderblock_loop/REPORT_A_20261204.md), [`REPORT_B_20261204.md`](../orderblock_loop/REPORT_B_20261204.md), [`REPORT_D_COIN_DATA_GATES_20261205.md`](../orderblock_loop/REPORT_D_COIN_DATA_GATES_20261205.md), [`REPORT_RB1000_SUMMARY_20261125.md`](../orderblock_loop/REPORT_RB1000_SUMMARY_20261125.md).
> **현재 확정 상태:** 전체 264건 중 G 통과·승격 전략 **0건**(유일 `PASS` #65는 G 도입 전 레거시 라이브 운용 기록이며, #79 레드팀 감사에서 비용·오프셋 민감도 보류 판정).

### 1-1. 실패 원인 분류표 (Failure Taxonomy, `registry.jsonl` 264행 전수 합계 = 264)

| 코드 | 실패 원인 범주 | 전체(264) | 코인(132) | 주식(132) | 대표 증상 및 정량 패턴 |
|---|---|---:|---:|---:|---|
| **T1** | **비용 지배·엣지 부재·다중검정/귀무 실패** | **113** | 84 | 29 | 수수료·슬리피지 차감 후 EV 음수 또는 PF < 1.30, 단순 CI 0 포함, 1봉 지연/비용 2배 붕괴, Bonferroni(`~8e-6`)·순환이동 p95·이웃 평탄도 70% 미달 |
| **T2** | **레짐·종목 집중 및 약세장/MDD 붕괴** | **39** | 10 | 29 | 수익의 80~95%가 단일 연도(2021/2023) 집중(`CR-BASIS`, `COINA-131`), 상위 3~10종목 제외 시 음수 전환, 현금 대기 42% 노출로 SPY 대폭 열위(`US-VOLSTATE`), 주식 모멘텀 MDD > 30~50% |
| **T3** | **표본 부족·커버리지·신호 희소** | **15** | 14 | 1 | 거래 수 < 60 또는 소표본(n=4~106, `OB-R26`, `WONYOTTI-PROXY`), 커버리지 < 10%(`R2/R3`), TEST 120세션·3전환(`VOLREG-R1`) |
| **T4** | **데이터·코드·게이트 결함 (경제 가설 미평가)** | **48** | 16 | 32 | 2017 현물 비정각 ms QA 중단(`CR-SPOTFLOW-V1`), 코드검토 반려(`V2`), `091160` OHLC 위반 184/1020일(`KR-SECTORMOM`), 2018 UM 부재(`R51`), 사후 달력·공개시각 미확인(`CAL/COT/VX/CREDIT`), 상한 초과 철회 |
| **T5** | **생존편향·PIT·기업행위·분배금 결함** | **48** | 7 | 41 | 미국 194종·243종 생존자 패널(`RB500-US`, `RB1000-US-L04`, `US-XSRANK`), 한국 상폐 가격 공백 71.86% 및 미조정 패널(`RB500-KR`, `KR-R2`), 분배금 누락(`KR-ETF-CLOSURE`), 코인 현재 상장 30~35종 한계 |
| **T0** | **레거시 라이브 (G 미검증)** | **1** | 1 | 0 | `#65 momentum-rotation-live` (G 체계 이전 선정, `#79` 감사에서 보류) |
| **합계** | | **264** | **132** | **132** | **REJECT 169 · VALIDATION_REQUIRED 36 · NOT_EVALUABLE 35 · BLOCKED 23 · PASS 1** |

*(참고: 자동 분류 시 1차로 `T6 기타`로 빠졌던 27건 — `P9-E`, `round4~11` CI 0 포함, `RB1000-US` 기계선별 0건 등 23건은 `T1`로, `US-HEDGECONVEX/GOLDVOLUME/CAL/OB-R18` 4건은 `T4`로 내용 대조 후 정확히 귀속해 합계 264를 맞췄다.)*

### 1-2. 10대 전략 가족별 전수 요약 (`registry.jsonl` 264행 + `TRAIN_TRIALS.csv` 4,344행)

| 가족 코드 | 전략 가족 | 레지스트리(264) | 판정 분포 (`R/V/B/N/P`) | `TRAIN_TRIALS` 행수 | 가족별 한 줄 요약 (어디서 가까웠고 왜 죽었는가) |
|---|---|---:|---|---:|---|
| **F01** | 오더블록·SMC·수급존 | 55 | 43 / 2 / 6 / 4 / 0 | ~1,134 | `OB-R21/R26`(PF 1.55~2.01) 제외 전량 비용 잠식 음수(중앙 PF 0.81~0.86, EV -16~-33bp)이며, 유망 2건도 소표본(106~196건)·M2 미달·2018 부재로 종결(`OB-R49`만 데이터 게이트 통과). |
| **F02** | LLM·ML 방향 예측 | 5 | 4 / 1 / 0 / 0 / 0 | 0 (별도로그) | 1m~60m 방향 예측이 무작위(33%/50%) 또는 always-up 베이스라인을 못 넘겼고, 60m continuation(P4b)도 워크포워드·Holm 보정 후 전 폴드 손실로 기각. |
| **F03** | 캔들·기술지표·단일 차트 규칙 | 25 | 24 / 0 / 0 / 1 / 0 | ~240 | 하이킨아시·핀바·도지·엔걸핑·FRVP·SuperTrend·EMA 눌림 전 24건 기각; 1m~4h에서 timeout 75% 또는 방향 오판(stop-first 63~75%)과 왕복 비용에 완전 압도됨. |
| **F04** | 펀딩·베이시스·프리미엄 | 10 | 8 / 0 / 2 / 0 / 0 | ~168 | 단일거래소 펀딩 역배팅(`D1`, #104~105)은 2배 비용·시간청산에서 붕괴했고, `CR-BASIS-XS-V1`은 내부 PF 1.17~1.29 미달 + 2021년 81~95% 집중 + 상위 3종목 제외 음수로 폐기. |
| **F05** | 수급·포지셔닝·OI·거래량·호가 | 41 | 31 / 3 / 2 / 5 / 0 | ~460 | `COINA-131`(L/S 역배팅, PF 1.50·EV +108bp)이 가장 근접했으나 군집 p=0.0046·2023년 87% 집중으로 탈락; `RB500-F8`/`COINA-D6`은 소표본·보정 미달, `CR-SPOTFLOW`는 QA·코드반려로 미평가. |
| **F06** | 추세·돌파·횡단면 모멘텀 | 51 | 16 / 20 / 3 / 11 / 1 | ~1,075 | 전 시장에서 가장 일관된 양의 기대값(`RB500-US F01` PF 1.82~2.23, `COINB-C2` 58/60 양수, `RB500-COIN F4` PF 1.52)을 보였으나, 주식은 생존편향·MDD>30%, 코인은 1봉 지연 붕괴(`RB-246`)·약한 PF(1.20~1.23)로 미통과. |
| **F07** | 변동성·레짐·방어·저변동 팩터 | 37 | 18 / 6 / 5 / 8 / 0 | ~490 | `VOLREG-R1`(VIX-RV20)이 유일하게 120세션 별도 동결(+0.96%p)까지 갔으나 공통 G·다중검정 미충족; `US-VOLSTATE`(PF 2.44)는 42% 저노출로 순환이동 p95 실패, `COINB-C7`(PF 1.85)은 보정 미달, `COT/VX/CREDIT`은 공개시각·빈티지 차단. |
| **F08** | 평균회귀·페어·갭·단기 반전 | 23 | 15 / 3 / 1 / 4 / 0 | ~570 | 고빈도 RSI(2)·VWAP·단기 횡단면 반전(`COINB-C1` -24bp, `RB500-F7` -4bp)은 비용에 완패; `US-PAIRMR/ONID-V3`는 비가장자리 EV 13~17bp·PF 1.12~1.17로 30bp 문턱 미달, 주식 `RB500-US F11`/`KR-REV`는 생존·미조정 패널 한계. |
| **F09** | 달력·계절성·세션 효과 | 11 | 7 / 1 / 1 / 2 / 0 | ~154 | 코인 세션(`F9`, `C8`)·주식 요일/만기(`L02/L12/OPEXP/WKDAY`)는 약하거나 음수; `US-CAL-V3`는 사후 XNYS 임시휴장 오염, `KR-R5-E3-J`(PF 1.73)는 생존자·비용 회계 결함으로 보류. |
| **F10** | 인프라·종결·기타 진단 | 6 | 3 / 0 / 3 / 0 / 0 | ~53 | 한국 ETF 종결(`#241`), PIT 권리 차단(`#35`), 초기 그리드 진단 등 연구 구조적 제약 기록. |

### 1-3. 핵심 근접 실패 (Near-Miss) 정량 진단표 (`TRAIN_TRIALS.csv` + 보고서 실측 대조)

| 출처 ID / 가족 | 시장·주기·데이터 | 최고/대표 성과 (PF · EV · 거래수) | p값 · 이웃 평탄도 | 정확히 어디서 왜 죽었는가 (실패 핵심) | 레인 I 파생 방향 |
|---|---|---|---:|---|---|
| `#156` `COINA-131` (`D2` L/S 역배팅) | 코인 4h, `um_metrics` 35종 | PF **1.50** (`COINA-135` 1.62), EV **+108bp** (+152bp), 거래 **1,000** (271) | 단순 p `2e-7` 통과 / **군집 p `0.0046` 실패** (기준 `1e-5`); 평탄도 미확정 | 1봉 지연(+106bp)·비용2배(+96bp)·상위3제외(+90bp)까지 통과했으나 **동시 진입 군집 + 거래 87%가 2023년 1년 집중(T2)** | `NEWI-01` (스마트머니−리테일 괴리 + 일별 군집 상한) |
| `#237` `VOLREG-R1` (`VIX-RV20`) | 미국 ETF 일봉 (`SPY/QQQ/SHY`, CBOE VIX) | TRAIN V2 초과수익 **+1,369pp**, 전환 **84회**, 2018(+10.9pp)·2022(+3.3pp) 통과; 별도 동결 120세션 +0.96pp | 무작위 p100, 순환이동 **97.1%**, **이웃 평탄도 8/8 (100%)** | 공통 컷오프 초과(2026-06 선택), 왕복 12bp vs 20bp, `N_train` Bonferroni `1.17e-5` 대비 순환 1000회 해상도(`0.001`) 부족, TEST 소진 | `NEWI-10`(조정치격자 진단), `NEWI-23/28`(신규 CBOE·금리축) |
| `#254` `US-VOLSTATE-V1` | 미국 ETF 9종 일봉 (승인 패널) | 비가장자리 PF **1.63~2.44** (최고 2.95), EV **+134~+366bp** (+575bp), 거래 **180~338** | 누적 +64.8~91.8% < **순환이동 p95 +99.2~104.1% 실패** | 1/9 슬롯 현금 대기로 **평균 노출 42%** → SPY(+877.7%) 대폭 열위(T2) + 타이밍 정보 귀무 실패(T1) | `NEWI-09` (100% 상시 소프트맥스 배분) |
| `#111` `US-FOREIGNLEAD-V1` | 미국 ETF 일봉 (`SPY/EFA/IEF`) | 1위(08) PF **1.829** (09번 1.900), EV **+59.05bp** (+77.15bp), 거래 **232**; 2008·2018 통과 | 무작위 p95(+282%) > 실제(+215%); **순환이동 유효 115/1,000**; **이웃 1/3(가장자리)** | 1일 해외 시차 단타 회전율·SPY(+310.7%) 열위 + 이진 전환으로 순환이동 절단 시 비용·노출 보존 붕괴(T1/T3) | `NEWI-07` (주간 확산 폭), `NEWI-43` (연속 틸트) |
| `#106` `CR-BASIS-XS-V1` | 코인 4h, 현물+UM 30종 | 내부 `[24,24]` PF **1.266/1.288** (가장자리 1.484), EV **+30.8/+33.0bp**, 321사이클 | `p_boot` **0.070~0.197** 실패; 평탄도 **0.75** | PF 1.30 미달(X2), **2021년 수익 80.6~94.9% 집중**, 상위 3종목(`SOL/RUNE/CRV`) 제외 시 **EV -12.1bp·PF 0.969 붕괴(T2)** | `NEWI-37` (집중 차단 횡단면), `NEWI-31` (온체인 순유출) |
| `#168` `RB1000-COINB-C7` | 코인 4h/1d, UM 35종 (변동성 레짐) | 최고 PF **1.85** (중앙 1.01), EV **+283.3bp** (중앙 +5.1bp), 거래 **223** | 최소 p **`7.05e-4`** (보정 `1.08e-5` 미달); 평탄도 미확정 | 단일 변동성 비율만으로는 격자 중앙이 평평(+5bp)하고 극소 셀만 고수익 → 다중검정 보정 미달(T1) | `NEWI-02` (이중축 RV × 2018+ Fear&Greed) |
| `#167` `RB1000-COINB-C6` | 코인 4h/1d, UM 35종 (거래량 레짐) | 최고 PF **1.50** (중앙 1.03), EV **+206.1bp** (중앙 +12.7bp), 거래 **380** | 최소 p **`8.61e-4`** (보정 미달) | 거래량 급증 단독 조건의 노이즈·레짐 집중으로 보정 통과 0(T1) | `NEWI-06` (Amihud 비유동성 변화 × 거래대금 가속) |
| `#163/164` `COINB-C2/C3` | 코인 1d/4h, UM 35종 (XS 모멘텀/저변동) | C2: 58/60 양수, 중앙 **+33bp**/최고 **+130bp**, max PF **1.23**; C3: 38/40 양수, 중앙 **+36bp**, max PF **1.21** | 최소 p `0.035~0.050` (보정 미달) | **거의 전 설정이 양수인 고원형 약한 팩터**이나, 단일 팩터 회전 비용 탓에 PF 1.30 문턱 미달(T1) | `NEWI-04` (2팩터 직교 결합 + 히스테리시스 저회전 버퍼) |
| `#193` `RB500-COIN-F4` / `#197` `F8` / `#160` `D6` | 코인 1h/4h, UM 35종 | F4: PF **1.52**·EV **+228bp**(515건); F8: PF **2.08**·EV **+265bp**(59건); D6: PF **1.54**·EV **+85.8bp**(325건) | F4 p `6.4e-8`, D6 p `7.3e-4`, F8 p `0.0082` | F4(`RB-246`)는 **독립 재현 실패 + 1봉 지연 붕괴(T1)**; F8은 거래 59건 소표본(T3); D6은 청산 피드 부재 프록시 한계(T4) | `NEWI-03` (Mark-to-Last 괴리 × 5m OI 급락 동시 캐스케이드) |
| `#139/143` `OB-R21/R26` | 코인 4h, UM 35종 (스윕+OB) | R21: PF **1.548**·EV **+50.6bp**(196건); R26: PF **2.01**·EV **+81.3bp**(106건) | M2 63.3%(기준 미달); 평탄도 미측정(단일셀) | OB 전체 43건 기각 속 스윕 조건만 양수였으나 소표본·2018 부재·M2 미달(T3/T4) | `NEWI-05` (OB 완전 배제, 순수 스윙 스윕 + 2018+ 현물) |
| `#252/253` `US-ONID/PAIRMR-V3` | 미국 ETF 9종 일봉 | ONID 비가장자리 PF **1.17**·EV **+16.9bp** (가장자리 PF 2.12·EV +125.7bp); PAIRMR 비가장자리 PF **1.12**·EV **+13.1bp** (가장자리 1.31·+33.8bp) | X2 즉시 폐기 (30bp 문턱 미달) | 일간 단기 회귀의 고회전 비용 잠식 + 비가장자리 중심에서 EV < 30bp(T1) | `NEWI-12` (20~60일 누적 ON-ID 저회전 팩터) |
| `#221` `EM10` / `#178/185` `US-L01/L08` | 미국 섹터 ETF 일봉 | L01 max PF **1.62**·EV **+87.5bp**; L08 max PF **1.49**·EV **+66.8bp**; EM10 강건성 통과 직전 | EM10 무작위 귀무 **92백분위**(기준 95 미달); L01/L08 p `0.003~0.010` | 저분산 장세 잡음 회전 및 현금 대기 손실로 무작위 귀무 95백분위 근소 미달(T1) | `NEWI-08` (`DSPX` 분산 게이트 + SPY 50% 코어), `NEWI-11` (조정치 격자) |
| `#208~219` `RB500-US F01/F02/F08/F12` & `#181` `L04` | 미국 개별주 194종 일봉 | F01 PF **1.82~2.23**·EV **+336~556bp**; F02 PF **1.88~2.34**; L04 PF **2.00~2.29** | `p < 1e-100`, 평탄도 **0.67~1.00** | **194종 현재 생존자 패널(상폐 0종)** + 무조건 보유 기준선(+110~380bp) 오염 → **전량 `TRAIN_ONLY_NOT_G` 보류(T5)** | 개별주 전면 중단 → `NEWI-15/29/42` (ETF·공식곡선·CBOE 전환) |

### 1-4. 과거 실패에서 도출한 레인 I 6대 설계 원칙

1. **저빈도·저회전 전환(T1 대응):** 1m/15m/1h/4h 고빈도 규칙의 90% 이상이 왕복 비용과 1봉 지연에 붕괴했다. 신규 설계는 **일봉·3일봉·주봉(코인) 및 주간·격주·월간(미국 ETF)**과 **히스테리시스 버퍼(Deadband)**를 표준으로 채택한다.
2. **미국 ETF 상시 투자(85~100% 노출) 강제(T2 대응):** `US-VOLSTATE`(노출 42%)·`ETF-REGIME-HEDGE`의 현금 대기 열위를 피하기 위해, 모든 미국 ETF 계획은 위험자산↔국채/금/실물/방어섹터 **상시 100% 배분**을 기본으로 한다.
3. **종목·연도·진입일 군집 차단 내장(T2 대응):** `COINA-131`(2023년 87%)·`CR-BASIS`(2021년 81%, 상위 3종목 제외 음수)의 재발을 막기 위해 동시 진입 상한, 종목별 리스크 캡, 인플레/디플레 4사분면 균형을 신호 규칙 자체에 내장한다.
4. **서버 미활용 청정 데이터 전면 가동(T4/T5 대응):** 레인 G가 쓰지 않은 서버 보유분 — CBOE **`VIX9D, VIX1Y, VXN, VXD, VXEEM, DSPX, BFLY, CNDR, VPD`**, Yahoo 글로벌 선물 34종(**구리 `HG=F`/금 `GC=F`/원유 `CL=F`/크랙**), 글로벌 선행지수 50종(**`^DJT, ^DJI, ^SOX, ^BKX, ^HGX, ^N225, ^GDAXI`**), **CoinMetrics 거래소 순유출(`FlowInExUSD/FlowOutExUSD`)·해시레이트·MVRV**, **Alternative.me 공포탐욕(2018+)**, **DefiLlama USDC/USDT 비중**, **Binance `um_markPriceKlines_1m` 괴리 및 `um_metrics` 포지션−계정 괴리**, **`Kraken_OHLCVT_Full.zip`(2013+)** — 를 활용한다.
5. **순환이동 귀무 호환성 사전 설계(T3/T4 대응):** `US-FOREIGNLEAD`의 순환이동 115/1000 무효 사고를 피하기 위해, 연속 가중 틸트(`NEWI-43`)와 고정 주기 리밸런싱으로 절단 시 비용·노출 보존을 보장한다.
6. **G 자격 한계 정직 표기(T5 대응):** Binance UM 30종(2020+, 2018 부재) 및 Yahoo 243종 중 승인 11종 외 ETF(`EQUITY_SOURCES.md` `RIGHTS_HOLD`)는 각각 **`TRAIN_ONLY_NOT_G`** / **`RIGHTS_HOLD` 해제 조건부** 꼬리표를 명시해 허위 G 승격을 원천 차단한다.

---

## 2. 파생 신규 연구 계획 44종 (`NEWI-01` ~ `NEWI-44`)

### 2-0. 공통 체결·비용·우선순위 점수 산정 규약

- **인과성 및 체결:** 모든 신호는 봉 `t` 마감 시점까지 가용한 정보만 사용(온체인·DefiLlama·공포탐욕·글로벌 시차는 기본 `+1일` 지연 + `+2일` 스트레스 병행), 체결은 **`t+1` 시가(next-bar-open)**.
- **비용(차감식 고정):** 코인 편도 `6bp`(왕복 `12bp`) + 펀딩(`adverse_only` 주판정, `signed_strict`/`price_only` 병기), 미국 ETF 왕복 `20bp`, 글로벌 선물 진단 편도 `5bp`(왕복 `10bp`, 롤오버 근사 한계 명시). 전 설정에 비용 2배(S1) + 1봉 추가 지연(S2) 동시 적용.
- **우선순위 점수 (100점 만점, 사전 고정 가중):**
  - `데이터·권리 청정도(25)` + `2018·2022 약세장 검증 가능성(20)` + `과거 실패 원인 직접 해소도(25)` + `메커니즘 독립성·신규성(15)` + `비용·분모 효율성(15)`
  - **Tier 1 (83~94점, 20계획):** 최우선 집행 대상 / **Tier 2 (72~82점, 18계획):** 2단계 확장 대상 / **Tier 3 (45~68점, 6계획):** 조정치 격자·대규모 순열·단기/QA 조건부 보류 대상.
- **서울 Spot 비용 가정 (레인 G와 동일 기준):** `c7i.8xlarge`(32 vCPU, 30 활성 슬롯, `$0.68/hr`, 패킹 `1.20×` → `$0.0272/slot-hr`, +20% 재시도·EBS 포함 `$0.03264/slot-hr`), `r7i.4xlarge`(16 vCPU/128 GiB, 12 활성 슬롯, `$0.58/hr`, 패킹 `1.20×` → `$0.0580/slot-hr`, +20% 포함 `$0.0696/slot-hr`). 각 계획의 잡 수 = 기본 `3 × 설정수` (1 base+stress + 2 null batches; `NEWI-39/40/41` 다중시장·대용량은 `4 × 설정수`).

---

### 2-1. 유형 (a): 근접 실패 가족의 실질 변형 10개 + 조정치 격자 2개 (`NEWI-01` ~ `NEWI-12`)

> **기각 재탕 금지 원칙:** `NEWI-01~09, 12`는 근접 실패 가족의 사망 원인을 해소하기 위해 **입력 데이터 또는 경제 메커니즘이 실질적으로 변경된 신규 가설**이다. 반면 `NEWI-10, 11`은 기존 가설의 집행·임계치 조정에 해당하므로 **`a-조정치격자`로 명시 표시**하고, **전 설정을 전역 분모 `N_I_tune`에 100% 산입**하되 부모 가족과 동일 상관 군집(1건)으로 제한한다.

| ID | 유형 | 경제 가설 및 인과적 신호 정의 | 필요 데이터 (서버 경로, `trading_data/` 기준) | 설정 / 잡 / 분 / Spot($, +20%) | 분모 계상 | 중복 점검 (registry · F · G) | 우선순위 점수(근거) · 티어 | 핵심 위험 |
|---|---|---|---|---:|---|---|---:|---|
| `NEWI-01` | `a-변형` | **`COINA-131` 파생 · 스마트머니−리테일 포지셔닝 괴리 + 군집 차단:** `Div_t = z(sum_toptrader_LSR) − z(count_LSR)`(상위 트레이더 포지션 대 전체 계정 수 괴리)로 스마트머니 역행 쏠림만 진입하되, **동일 날짜 최대 2종목·동시 보유 4종목 상한 + 48h 쿨다운**으로 진입일 군집(p=0.0046)을 원천 차단(4h/1d). | `external/crypto/binance/um_metrics/`, `um_klines_1m/`, `um_fundingRate/` (30종) | 16 / 48 / 14m / **$0.37** | `N_I_var +16` | `#156 COINA-D2`(단일 계정비율, 군집 무제한)와 입력·군집구조 상이; `NEWG-CR-05`(OI/Vol, L/S 미사용) 비중복 | **86** (T2 직격 23 + 신규성 13 + 효율 14 + 데이터 18 + 약세 18) · **Tier 1** | 2021-12+ 알트 메트릭 짧음, 2018 부재(`TRAIN_ONLY_NOT_G`), `#156`과 사후 상관 진단 필수 |
| `NEWI-02` | `a-변형` | **`COINB-C7` 파생 · 이중 시간축 RV 비율 × 공포탐욕(2018+) 레짐 전환:** 1h 실현변동성/7d 실현변동성 확장 비율(`RV_1h/RV_7d`)과 `Fear&Greed` 일간 지수(+1일 지연) 2×2 결합으로 공포+변동성 안정 시 현물 코어 롱, 탐욕+변동성 급등 시 방어(현금/축소) — 2018·2022 약세장 정면 검증. | `external/crypto/misc/fear_greed_alternative_me.json` (2018-02~), `external/crypto/binance/spot_klines_1m/` (2018+ 8종) | 16 / 48 / 12m / **$0.31** | `N_I_var +16` | `#168 COINB-C7`(UM 2020+ 가격 RV 단독), `NEWG-CR-01`(Deribit DVOL)과 입력(Fear&Greed+2018현물) 상이 | **88** (2018+약세 20 + 데이터 22 + T1/T2해소 20 + 신규 13 + 효율 13) · **Tier 1** | Fear&Greed 일별 산출 시각 UTC 경계 QA 및 +1/+2일 지연 민감도 확인 필수 |
| `NEWI-03` | `a-변형` | **`RB500-F8 / COINA-D6` 파생 · Mark-to-Last 괴리 × 5m OI 급락 강제청산 탄성 반등:** `(Close_last − Close_mark)/Close_mark` 극단 음수 괴리(시장가 투매)와 5m `sum_open_interest_value` 급감(-3~5% 이상)이 **동시 발생**한 직후 다음 1h/4h 시가 탄성 반등(시간 청산 + ATR 손절). | `external/crypto/binance/um_markPriceKlines_1m/`, `um_klines_1m/`, `um_metrics/`, `um_fundingRate/` (30종) | 16 / 48 / 16m / **$0.42** | `N_I_var +16` | `#197 RB500-F8`(가격 급락만)·`#160 COINA-D6`(OI만)과 달리 **Mark-Last 미시괴리 동시 확인**; G 비중복 | **77** (T3/T4해소 20 + 신규 14 + 효율 12 + 데이터 17 + 약세 14) · **Tier 2** | 2018 부재(`TRAIN_ONLY_NOT_G`), 급락 직후 슬리피지 2~3배 민감도 높음 |
| `NEWI-04` | `a-변형` | **`COINB-C2/C3` 파생 · 변동성조정 횡단면 모멘텀 × 저하방베타 + 히스테리시스 버퍼:** `Rank(r_L / RV_L) + Rank(-β_down,BTC)` 직교 합산 상위 K 롱 / 하위 K 숏하되, **진입 K_in=3 / 유지 K_out=6 히스테리시스 밴드**로 주간 회전율을 60% 절감해 약한 팩터의 비용 잠식 극복. | `external/crypto/binance/um_klines_1m/`, `um_fundingRate/` (30종, 1d 리샘플) | 18 / 54 / 15m / **$0.44** | `N_I_var +18` | `#163/164`(단일 팩터, 무버퍼), `NEWG-CR-04`(2팩터 OLS 잔차)와 직교 축(하방베타+버퍼) 상이 | **84** (T1해소 23 + 효율 14 + 데이터 18 + 약세 16 + 신규 13) · **Tier 1** | 2018 부재(`TRAIN_ONLY_NOT_G`), C2/C3와 상관 ≥0.5 시 군집 1건 제한 |
| `NEWI-05` | `a-변형` | **`OB-R21/R26` 교훈 파생 · 비-OB 순수 다일간 스윙 유동성 스윕 + 거래량 흡수 반전:** 오더블록·BOS 엔진을 완전 폐기하고, 20일 저점/고점을 `>= 1.0 ATR` 이탈 후 거래량 `>= 2×` 동반해 당일 종가가 범위 내 복귀하는 **순수 스윙 스윕**만 2018+ 현물 8종 4h/1d에서 검증. | `external/crypto/binance/spot_klines_1m/` (pre-2019 8종), `scratchpad/strategy_bt/data_long/` | 12 / 36 / 14m / **$0.27** | `N_I_var +12` | `#139/143 OB-R21/R26`에서 OB·BOS 제거 + 2018 현물 이식; 레인 F/G 비중복 | **72** (2018약세 19 + 데이터 20 + T3해소 13 + 신규 9 + 효율 11) · **Tier 2** | 8종 현물 저빈도라 거래 수 60건 충족 여부 사전 확인 필요(표본 부족 위험) |
| `NEWI-06` | `a-변형` | **`COINB-C6` 파생 · Amihud 비유동성 변화율 × 거래대금 가속 조건부 중기 추세:** 7d/30d 거래대금 가속과 함께 Amihud 비유동성(`|r|/quote_vol`)이 감소(유동성 두꺼워짐)하며 상승 돌파하는 종목만 추세 진입(얇은 호가 펌핑 돌파 배제, 4h/1d). | `external/crypto/binance/um_klines_1m/`, `um_fundingRate/` (30종) | 16 / 48 / 14m / **$0.37** | `N_I_var +16` | `#167 COINB-C6`(단순 거래량), `#181 L04`(미국 주식), `NEWG-CR-03`(현물/선물 비중)과 상이 | **74** (T1해소 18 + 데이터 18 + 약세 14 + 신규 12 + 효율 12) · **Tier 2** | 2018 부재(`TRAIN_ONLY_NOT_G`), 거래량 0 봉 예외처리 필수 |
| `NEWI-07` | `a-변형` | **`US-FOREIGNLEAD-V1` 파생 · 글로벌 주간 리드-래그 확산 폭 상시 100% 틸트:** 1일 단타 시차 대신 아시아(`^N225, ^HSI`) + 유럽(`^GDAXI, ^FTSE`) 4대 지수의 **5~20일 누적 수익률 확산 폭**으로 `SPY/QQQ` 60~100% ↔ `IEF/TLT/GLD` 0~40% 주간 상시 리밸런싱(평균 노출 100%, 순환이동 보존). | `external/equities/us/yahoo_daily_indices.parquet` (`^N225,^HSI,^GDAXI,^FTSE`, `t-1` 확정), `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` | 16 / 48 / 11m / **$0.29** | `N_I_var +16` | `#111 US-FOREIGNLEAD`(1일 EFA 단타 스위칭)의 저노출·순환붕괴 해소; `NEWG-US-09`(FX 캐리) 비중복 | **85** (T1/T2/T3해소 22 + 약세 19 + 데이터 19 + 신규 12 + 효율 13) · **Tier 1** | 해외 지수 휴장일 캘린더 정렬(`t-1` 보수 지연 고정), Yahoo `RIGHTS_HOLD` 유의 |
| `NEWI-08` | `a-변형` | **`EM10` 파생 · CBOE 내재분산(`DSPX`) 게이트 결합 섹터 모멘텀 + SPY 50% 코어:** `DSPX`가 최근 1년 상위 50% 이상(섹터 차별화 장세)일 때만 50%를 상위 2~3 SPDR 섹터(`XLB..XLY`) 모멘텀에 배분하고, 저분산 장세엔 `SPY` 100% 유지해 잡음 회전 제거(상시 주식 100%). | `external/equities/vix/cboe_index_history.parquet` (`DSPX`), `external/equities/us/yahoo_daily_us_etf.parquet` (`SPY,XLB..XLY`, XTREND33 외) | 16 / 48 / 11m / **$0.29** | `N_I_var +16` | `#221 EM10`(무조건 섹터 로테이션, 귀무 92% 탈락), `NEWG-US-06/11` 비중복 | **84** (T1해소 21 + 약세 17 + 데이터 19 + 신규 14 + 효율 13) · **Tier 1** | `DSPX` 최초 유효일 사전 QA 필수(2014+ 시작 시 TRAIN 기간 축소 위험 — 확인 안 됨, Stage 0 QA 선행) |
| `NEWI-09` | `a-변형` | **`US-VOLSTATE-V1` 파생 · 순수 변동성 백분위 소프트맥스 상시 100% 배분:** `US-VOLSTATE`의 1/9 현금 대기(노출 42%)를 폐기하고, 승인 9종 ETF의 252일 실현변동성 백분위 역수 `softmax(-τ·P_i)`로 **상시 100% 배분**(추세 미사용, 주간/격주 리밸런싱). | `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` (승인 9종) | 16 / 48 / 11m / **$0.29** | `N_I_var +16` | `#254 US-VOLSTATE`(현금 42%), `NEWG-US-07`(1/RV²×Trend)과 달리 추세 없는 순수 변동성 상태 소프트맥스 | **78** (데이터 24 + 약세 20 + T2해소 16 + 신규 8 + 효율 10) · **Tier 2** | `#254`·`NEWG-US-07`과 사후 상관 ≥0.5 가능성 높음(군집 1건 제한 필수) |
| `NEWI-10` | **`a-조정치격자`** | **`VOLREG-R1` 조정치 격자 (범위 변동성 추정기 × 비대칭 히스테리시스 진단):** `VIX − RV_w`에서 `RV_w`를 `Close-to-Close` vs `Parkinson` vs `Garman-Klass` 범위 변동성으로 바꾸고 `entry/exit` 비대칭 폭 점검. **동일 경제 가설 파라미터 조정치 격자이며 TEST 기소진 → `TRAIN_ONLY_NOT_G` 포워드 강건성 진단 전용(G 제출 불가).** | `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet`, `external/equities/vix/cboe_index_history.parquet` (`VIX`), `yahoo_daily_us_etf.parquet` (`SHY`) | 12 / 36 / 10m / **$0.20** | **`N_I_tune +12` (100% 산입, G 독립 슬롯 0)** | `#237 VOLREG-R1` 동일 가설의 조정치 격자임을 명시; 레인 F/G 제외 영역 | **54** (데이터 22 + 약세 18 + 해소 6 + 신규 2 + 효율 6) · **Tier 3** | G 승격 불가(`TRAIN_ONLY_NOT_G`), 결과 기반 재튜닝 금지, 포워드 강건성 진단용 한정 |
| `NEWI-11` | **`a-조정치격자`** | **`RB1000-US-L01/L08` 조정치 격자 (SPY 상시 대체 + Top-K 히스테리시스 버퍼):** 현금 회피 게이트 대신 `SPY/IEF` 상시 대체 및 `K_in ∈ {2,3} < K_out ∈ {4,5}` 진입/유지 버퍼로 회전 비용 절감 검증. **동일 섹터 모멘텀 가설의 집행 조정치 격자.** | `external/equities/us/yahoo_daily_us_etf.parquet` (`SPY,IEF,XLB..XLY`), `external/equities/macro/treasury_par_yield_curve.parquet` | 12 / 36 / 10m / **$0.20** | **`N_I_tune +12` (100% 산입, L01/L08 동일 군집 1건)** | `#178/185 L01/L08` 동일 가설 집행 조정치 명시; `NEWG-US-01/06` 비중복 | **58** (약세 18 + 데이터 18 + 해소 10 + 신규 3 + 효율 9) · **Tier 3** | Yahoo `RIGHTS_HOLD`, 기존 기각 가족과의 사후 상관 높을 위험(승격 보수 심사) |
| `NEWI-12` | `a-변형` | **`US-ONID-V3` 파생 · 중기 누적 오버나이트−장중 수급 괴리(20~60일 `Σ(r_ON − r_ID)`) 상시 100% 틸트:** 일간 단타(`EV 16.9bp` 비용 잠식)를 폐기하고, 기관 종가·장외 매집을 반영하는 20~60일 누적 `ON−ID` 수익률 횡단면 상위 3종 ETF에 격주/월간 100% 배분(회전율 90% 감축). | `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` (승인 9종 `open/close`) | 16 / 48 / 12m / **$0.31** | `N_I_var +16` | `#252 US-ONID-V3`(일간 단타, 30bp 미달)과 보유 주기·횡단면 포트폴리오 구조 실질 변경; G 비중복 | **75** (데이터 23 + 약세 19 + T1해소 15 + 신규 9 + 효율 9) · **Tier 2** | 승인 패널 분할·배당 조정 시가(`open`) 정합성 QA 필수 |

---

### 2-2. 유형 (b): 서로 다른 신호 `n`개 조합 10개 (`NEWI-13` ~ `NEWI-22`)

> **조합·샘플링·단계 중단 공통 규약:**
> - **레인 F 비중복:** 레인 F(기존 보류 코인 4종) 신호는 0건 사용하며, 레인 I 자체의 직교 신호만 조합한다.
> - **부분집합(`C(n,k)`), 가중, 순서(`n!`) 샘플링 규칙:**
>   1. `n=2, 3`: 부분집합 `k>=2` 전수 + 가중(EW / 60일 InvVol / Signal-Vote) + 순서 의존(`2!=2`, `3!=6`) 전수(**단, 동일비중형이 단독 기준선 대비 TRAIN 내부 3블록 중 2블록 이상 증분 양수 + MDD 악화 <= 2%p + 비용 2배 양수일 때만 순서 잡 개방**).
>   2. `n=4`: 사전 고정 핵심 부분집합(4~6개) × 가중 2~3종 + 순서 `4!=24` 중 **첫 슬롯 균등 순환 4개 + `SHA-256("I-20261205|plan_id|perm|seed=20261205")` 순위 층화 4개 = 최대 8순열**(복원 금지).
>   3. `n=5`: `2^5-6=26` 부분집합과 `5!=120` 순열의 분모 폭발을 막기 위해 **Balanced Incomplete Block Design(BIBD) 10개 부분집합**(각 신호 등장빈도 동일) × 2가중(EW/InvVol) + 조건부 상위 1묶음에 **첫 슬롯 5개 × 각 2개 = 10순열**(동일 SHA-256 층화).
> - **분모 계상:** 실제 동결·평가된 부분집합×가중×순서 셀만 `N_I_combo`에 1건씩 산입. 단계 중단으로 미실행되거나 사전 샘플링에서 배제된 순열은 `0`(미평가).

| ID | 유형 | 조합 대상 `n`개 신호 및 부분집합 · 가중 · `n!` 샘플링 규칙 | 필요 데이터 (서버 경로) | 설정 / 잡 / 분 / Spot($, +20%) | 분모 계상 | 중복 점검 (registry · F · G) | 우선순위 점수(근거) · 티어 | 핵심 위험 |
|---|---|---|---|---:|---|---|---:|---|
| `NEWI-13` | `b-조합` | **미국 ETF 3-신호 직교 조합 (`n=3`):** `NEWI-28`(금리속도 충격) × `NEWI-23`(CBOE `VIX9D/VIX1Y` 곡면) × `NEWI-27`(Dow/SOX/BKX 선행). 부분집합 `C(3,2)+C(3,3)=4` × 가중 3종(EW / 60d InvVol / 2-of-3 Vote) = 12 + 조건부 순서 `3!=6` 전수(위험자산 우선배정 순열) = 최대 **18설정**. | `us_design_etf.parquet`, `treasury_par_yield_curve.parquet`, `cboe_index_history.parquet`, `yahoo_daily_indices.parquet` | 18 / 54 / 12m / **$0.35** | `N_I_combo +12~18` (순서 조건부) | 레인 F(코인)·G 0건 중복; 거시·변동성·실물 3직교 축 | **87** (T2해소 24 + 약세 19 + 데이터 19 + 신규 13 + 효율 12) · **Tier 1** | 구성 신호 간 위기 동조화(`|ρ|>=0.5`) 시 1개 군집으로 축소 |
| `NEWI-14` | `b-조합` | **미국 ETF 4-신호 다축 레짐 조합 (`n=4`):** `NEWI-26`(구리/금 선물) × `NEWI-30`(신용·물가 사다리) × `NEWI-25`(`DSPX` 분산) × `NEWI-07`(글로벌 주간확산). 사전 고정 4개 부분집합(`k=3` 3개 + `k=4` 1개) × 가중 3종(EW/InvVol/Softmax) = 12 + 조건부 `4!=24` 중 층화 **8순열**(순환4+SHA256 4) = 최대 **20설정**. | `us_design_etf.parquet`, `yahoo_daily_futures.parquet`, `cboe_index_history.parquet`, `yahoo_daily_indices.parquet` | 20 / 60 / 13m / **$0.42** | `N_I_combo +12~20` | 레인 F·G 0건 중복; 4개 상이 자산군 데이터 결합 | **80** (T2해소 22 + 신규 14 + 약세 17 + 데이터 16 + 효율 11) · **Tier 2** | `DSPX` 시작일 제약 시 3-신호 부분집합으로 자동 축소 규칙 사전 고정 |
| `NEWI-15` | `b-조합` | **미국 주식 내부 4-팩터 ETF 상시 틸트 (`n=4`):** `MTUM`(모멘텀) × `USMV`(저변동) × `QUAL`(퀄리티) × `VLUE`(가치) + `SPY` 50% 코어. `C(4,2)` 핵심 3쌍 + `k=4` 전체 = 4부분집합 × 가중 3종(EW / 60d InvVol / 팩터모멘텀) + 조건부 순서 4순환 = **16설정**. | `external/equities/us/yahoo_daily_us_etf.parquet` (`SPY,MTUM,USMV,QUAL,VLUE`, XTREND33 외) | 16 / 48 / 12m / **$0.31** | `N_I_combo +12~16` | `#182 RB1000-US-L05`(개별주 생존 194종)·`NEWG-US-08`(스타일 시총)과 대상·구조 상이 | **83** (T5해소 22 + 효율 14 + 데이터 18 + 약세 16 + 신규 13) · **Tier 1** | `MTUM/QUAL/VLUE` 상장일(2013년) → TRAIN 5.3년 단축(2008 미포함, 2018·2022 포함) |
| `NEWI-16` | `b-조합` | **미국 방어자산 3-엔진 동적 헤지 조합 (`n=3`):** 주식 코어(`SPY/QQQ` 50~70%) + 방어 슬리브 30~50%를 **국채(`TLT/IEF`) × 금(`GLD`) × 원자재/달러(`DBC/UUP`)** 3신호로 배분. 부분집합 4 × 가중 3(EW/InvVol/2×2인플레분기) + 조건부 순서 `3!=6` 전수 = **18설정**. | `us_design_etf.parquet`, `yahoo_daily_us_etf.parquet` (`DBC,UUP`), `treasury_par_yield_curve.parquet` | 18 / 54 / 11m / **$0.32** | `N_I_combo +12~18` | `NEWG-US-05`(SPY-TLT 상관 패리티)와 달리 방어 3엔진 우선배정 순열·부분집합 비교 | **79** (T2해소 22 + 약세 19 + 데이터 18 + 신규 10 + 효율 10) · **Tier 2** | 방어 슬리브 과다 시 강세장 SPY 대비 추적오차 확대 위험 |
| `NEWI-17` | `b-조합` | **미국 ETF 5-신호 대규모 앙상블 (`n=5`, BIBD+층화 샘플링):** `NEWI-28` · `NEWI-23` · `NEWI-26` · `NEWI-27` · `NEWI-30` 5신호. **BIBD 사전 고정 10개 부분집합(`k=3,4,5`) × 2가중(EW/InvVol) = 20** + 조건부 상위 1묶음 `5!=120` 중 **층화 10순열**(첫 슬롯 5개×각 2, SHA-256 정렬) = 최대 **30설정**. | `us_design_etf.parquet`, `treasury_par_yield_curve.parquet`, `cboe_index_history.parquet`, `yahoo_daily_futures.parquet`, `yahoo_daily_indices.parquet` | 30 / 90 / 14m / **$0.69** | `N_I_combo +20~30` | 5신호 BIBD 층화 샘플링은 레지스트리·F·G 전무 | **68** (T2해소 20 + 신규 14 + 약세 17 + 데이터 12 + 효율 5) · **Tier 3** | 설정 수(30)가 커 분모 부담 → Tier 1 단독 신호 통과 후에만 조건부 개방 |
| `NEWI-18` | `b-조합` | **코인 2018+ 현물 3-축 이질 데이터 조합 (`n=3`):** `NEWI-38`(주봉 현물 추세) × `NEWI-34`(Fear&Greed 2018+) × `NEWI-31`(CoinMetrics 거래소 순유출). 부분집합 `C(3,2)+C(3,3)=4` × 가중 3종(EW / 2-of-3 Vote / InvVol) = **12설정** (2018·2022 양쪽 약세장 검증!). | `spot_klines_1m/` (2018+ 8종), `misc/fear_greed_alternative_me.json`, `misc/coinmetrics_community_*.csv` | 12 / 36 / 13m / **$0.26** | `N_I_combo +12` | 레인 F(UM 4종)·G 비중복; 가격·심리·온체인 3이질 축 최초 결합 | **86** (2018약세 20 + T2해소 22 + 데이터 18 + 신규 14 + 효율 12) · **Tier 1** | 온체인·심리 +1일 지연 정렬 및 8종 소수 바구니 집중 위험 |
| `NEWI-19` | `b-조합` | **코인 파생·현물 4-축 직교 앙상블 (`n=4`):** `NEWI-01`(스마트−리테일 L/S) × `NEWI-03`(Mark-Last×OI) × `NEWI-04`(모멘텀×저하방베타) × `NEWI-31`(거래소 순유출). 고정 6부분집합(`k=2,3,4`) × 2가중(EW/RiskParity) = 12 + 조건부 `4!=24` 중 층화 **8순열** = 최대 **20설정**. | `um_klines_1m/`, `um_markPriceKlines_1m/`, `um_metrics/`, `um_fundingRate/`, `coinmetrics_community_*.csv` | 20 / 60 / 16m / **$0.52** | `N_I_combo +12~20` | 레인 F·G 0건 중복; 4개 상이 코인 데이터축 결합 | **76** (T2해소 20 + 신규 14 + 데이터 16 + 약세 14 + 효율 12) · **Tier 2** | 공통 시작일(`um_metrics` 알트 2021-12+) 단축 → `TRAIN_ONLY_NOT_G` 명시 |
| `NEWI-20` | `b-조합` | **코인 3-레짐 메타 게이트 조합 (`n=3`):** `NEWI-33`(USDC/USDT 점유율) × `NEWI-32`(채굴 해시·MVRV) × `NEWI-34`(Fear&Greed). 3중 점수 연속 노출(25/50/75/100%) 4부분집합×2가중 = 8 + **우선순위 오버라이드 순열 `3!=6` 전수**(어느 경보가 먼저 노출을 깎는가) = **14설정**. | `misc/defillama_stablecoin_{usdt,usdc}_supply.json`, `misc/coinmetrics_community_btc.csv`, `misc/fear_greed_alternative_me.json`, `spot_klines_1m/` (8종) | 14 / 42 / 13m / **$0.30** | `N_I_combo +8~14` | `NEWG-CR-06`(총공급/TVL) 미사용; 3종 저빈도 매크로 레짐 우선순위 순열 최초 | **75** (2018/2022 18 + T1저회전 19 + 신규 13 + 데이터 15 + 효율 10) · **Tier 2** | 3개 모두 저빈도라 TRAIN 전환 횟수 < 30 위험(최소 거래수 60 미달 시 참고 진단) |
| `NEWI-21` | `b-조합` | **크로스-마켓(미국 ETF + 코인 2018+ 현물) 2-자산군 리스크패리티 (`n=2`):** 미국 상시 ETF 승자 1종(80~90%) + 코인 2018+ 현물 승자 1종(10~20%). 가중 3종(고정 85/15, 60d 역변동성, 목표변동성 12%) × `2!=2` 리밸런싱 우선순위(미국장 기준 vs UTC 기준) × 2리밸주기(주/월) = **12설정**. | `us_design_etf.parquet` + `spot_klines_1m/` (2018+ 8종) — 공통 TRAIN `2018-01~2018-10-26` 및 별도 코인-주식 동기화 진단 | 12 / 36 / 14m / **$0.27** | `N_I_combo +12` | 레지스트리·F·G 전무(주식-코인 결합 포트폴리오 최초) | **81** (T2분산 23 + 신규 15 + 효율 13 + 데이터 17 + 약세 13) · **Tier 2** | **중요 제약:** 미국 TRAIN 컷오프(`2018-10-26`)와 코인 컷오프(`2023-11-06`) 불일치 → 공통 2018-10-26 이전은 10개월뿐이므로 `CROSS_MKT_EXPLORATORY / TRAIN_ONLY_NOT_G`로 엄격 표기 |
| `NEWI-22` | `b-조합` | **신호 결합 연산자(Aggregation Operator) 체계 비교 (`n=3` 고정):** 동일 3개 미국 직교 신호(`NEWI-26` 구리/금, `NEWI-28` 금리속도, `NEWI-23` VIX9D/1Y) 위에서 **Rank-Avg vs Z-Sum vs Majority-Vote vs Hierarchical-Gate** 4연산자 × 3스무딩(1/5/10일) = **12설정**으로 결합 방식 자체의 비용·귀무 강건성 검증. | `us_design_etf.parquet`, `yahoo_daily_futures.parquet`, `treasury_par_yield_curve.parquet`, `cboe_index_history.parquet` | 12 / 36 / 11m / **$0.22** | `N_I_combo +12` | 결합 연산자 자체 비교 실험은 레지스트리·F·G 전무 | **66** (신규 13 + 데이터 18 + 약세 17 + 해소 10 + 효율 8) · **Tier 3** | 구성 신호 3개가 모두 약하면 연산자 비교도 무의미 → Tier 1 결과 확인 후 조건부 개방 |

---

### 2-3. 유형 (c): 완전 신규 메커니즘 12개 (`NEWI-23` ~ `NEWI-34`)

> **전수 비중복 확인:** 아래 12개는 `registry.jsonl` 264건, 레인 F, 레인 G 24종 어디에도 없는 **새로운 데이터 열 또는 새로운 경제 메커니즘**이다.

| ID | 유형 | 경제 가설 및 인과적 신호 정의 | 필요 데이터 (서버 경로, `trading_data/` 기준) | 설정 / 잡 / 분 / Spot($, +20%) | 분모 계상 | 중복 점검 (registry · F · G) | 우선순위 점수(근거) · 티어 | 핵심 위험 |
|---|---|---|---|---:|---|---|---:|---|
| `NEWI-23` | `c-신규` | **`US-CBOE-FRONTBACK-KINK` (초단기 패닉 `VIX9D/VIX` vs 장기 침체 `VIX3M/VIX1Y` 2D 곡면):** `VIX9D/VIX > θ_1`이면서 `VIX3M/VIX1Y < 1`(단기 이벤트 패닉, 장기 안정)이면 주식(`SPY/QQQ`) 100% 유지/역매수; 장기 `VIX3M/VIX1Y > θ_2` 역전(구조적 침체)이면 `IEF/TLT/GLD` 100% 방어 전환. | `external/equities/vix/cboe_index_history.parquet` (`VIX9D,VIX,VIX3M,VIX1Y`), `us_design_etf.parquet` | 16 / 48 / 11m / **$0.29** | `N_I_new +16` | `#135/#259`(VX선물), `NEWG-US-02`(`VIX/VIX3M/6M` 단일기울기)와 달리 **초단기-장기 2D 곡면 분해** | **91** (데이터 24 + 약세 19 + 해소 21 + 신규 14 + 효율 13) · **Tier 1** | `VIX9D`(2011~) 시작일 확인 필수(2008 부재 시 2011~2018 TRAIN, 2018·2022 포함) |
| `NEWI-24` | `c-신규` | **`US-CBOE-TECH-EM-IV-SPREAD` (나스닥·다우·신흥국 내재변동성 스프레드 로테이션):** `VXN/VIX`(기술주 스트레스), `VXEEM/VIX`(신흥국 스트레스), `VXD/VIX`(우량가치 스트레스)의 롤링 Z-score가 가장 낮은(내재공포 대비 안정) 자산군(`QQQ / DIA / EEM / SPY`)에 상시 100% 배분(전체 IV 급등 시 `IEF` 40% 혼합). | `external/equities/vix/cboe_index_history.parquet` (`VXN,VXD,VXEEM,VIX`), `us_design_etf.parquet` (`SPY,QQQ,DIA,EEM,IEF`) | 16 / 48 / 11m / **$0.29** | `N_I_new +16` | `NEWG-US-10`(원유/금/소형 `OVX/GVZ/RVX`)와 지수 완전 분리; `VXN/VXD/VXEEM` 레지스트리 0건 | **86** (데이터 24 + 약세 17 + 해소 18 + 신규 14 + 효율 13) · **Tier 1** | `VXEEM` 최초 유효일(2011년경, 확인 안 됨) Stage 0 QA 필수 |
| `NEWI-25` | `c-신규` | **`US-CBOE-DSPX-OPTSTRUCT` (내재분산 `DSPX` × 옵션구조 `CNDR/BFLY/VPD` 레짐 전환):** `CNDR/BFLY`(박스권/변동성 매도 우위 지수) 대 `SPY` 상대강도와 `DSPX` 수준으로 ① 횡보·고분산(`RSP/IWM` 100%), ② 추세·저분산(`SPY/QQQ` 100%), ③ 옵션매도 붕괴(`IEF/GLD` 100%) 3국면 상시 전환. | `external/equities/vix/cboe_index_history.parquet` (`DSPX,CNDR,BFLY,VPD`), `us_design_etf.parquet` + `RSP` | 16 / 48 / 11m / **$0.29** | `N_I_new +16` | `DSPX, CNDR, BFLY, VPD`는 레지스트리 264·F·G 전무(0건) | **79** (신규 15 + 해소 19 + 데이터 19 + 약세 14 + 효율 12) · **Tier 2** | `DSPX/CNDR/BFLY` 이력 시작일이 늦으면 TRAIN 표본 부족 위험(Stage 0 QA 선행) |
| `NEWI-26` | `c-신규` | **`US-COPPER-GOLD-CRACK-MACRO` (구리/금 선물 `HG=F/GC=F` × 에너지 `CL=F/HO=F/RB=F` 실물 3국면):** FRED 수정 리스크 없는 거래소 실시간 선물로 ① 성장(구리/금 상승 → `SPY/QQQ/XLI` 100%), ② 인플레(원유·크랙 상승+구리 약세 → `GLD/DBC/XLE/TIP` 100%), ③ 침체(둘 다 하락 → `TLT/IEF` 100%) 상시 전환. | `external/equities/us/yahoo_daily_futures.parquet` (`HG=F,GC=F,CL=F,HO=F,RB=F`, `t-1` 확정), `us_design_etf.parquet` + `DBC,XLI,XLE,TIP` | 16 / 48 / 12m / **$0.31** | `N_I_new +16` | `yahoo_daily_futures.parquet` 선물 비율 기반 실물 3국면은 레지스트리 264·F·G 0건 | **90** (T2해소 24 + 약세 20 + 신규 15 + 데이터 18 + 효율 13) · **Tier 1** | Yahoo 연속선물(`=F`) 롤오버 갭 오염 QA 필수(비율 변화 윈도어링/윈저라이징 적용) |
| `NEWI-27` | `c-신규` | **`US-DOW-SOX-BKX-LEAD` (실시간 산업 선행지수 4종 비율 — 운송/산업·반도체·은행·주택):** `^DJT/^DJI`, `^SOX/^GSPC`, `^BKX/^GSPC`, `^HGX/^GSPC` 4대 선행 비율의 중기(20~60일) 확산 점수(0~4점)로 경기 확장 시 `SPY/QQQ` 100%, 선행 붕괴(0~1점) 시 `XLP/XLU/IEF/GLD` 100% 상시 전환. | `external/equities/us/yahoo_daily_indices.parquet` (`^DJT,^DJI,^SOX,^BKX,^HGX,^GSPC`), `us_design_etf.parquet` + `XLP,XLU` | 16 / 48 / 11m / **$0.29** | `N_I_new +16` | 4대 산업 선행지수 복합 비율은 레지스트리·F·G 0건(`NEWG-US-06`은 SPDR 섹터 ETF) | **80** (약세 19 + 해소 19 + 데이터 18 + 신규 12 + 효율 12) · **Tier 2** | `NEWG-US-06`(민감/방어 섹터)과 사후 상관 ≥0.5 점검 필수, Yahoo `RIGHTS_HOLD` |
| `NEWI-28` | `c-신규` | **`US-TSY-DURATION-VELOCITY-SHOCK` (국채 금리 급등 속도 충격 회피 — 2022 동반 붕괴 직격):** 미 재무부 공식 곡선에서 2Y/10Y 금리의 20~60일 표준화 변화 속도(`Δy_t / σ_Δy`)가 양의 급등 임계 초과 시(금리 충격 국면) 장기채(`TLT`)와 고밸류 주식(`QQQ`)을 전면 회피하고 `SHY/GLD/DBC` 100% 대피, 정상 시 `SPY/TLT` 균형. | `external/equities/macro/treasury_par_yield_curve.parquet` (Public Domain, 1990~), `us_design_etf.parquet` + `SHY,DBC` | 16 / 48 / 11m / **$0.29** | `N_I_new +16` | `NEWG-US-01`(곡선 기울기·곡률 캐리)과 메커니즘(금리 변동 **속도 충격**) 완전 상이 | **92** (데이터 24 + 약세 20 + T2해소 22 + 신규 13 + 효율 13) · **Tier 1** | 2008 디플레(금리 급락) vs 2022 인플레(금리 급등) 비대칭 대응 확인 필수 |
| `NEWI-29` | `c-신규` | **`US-FACTOR-MOMENTUM-ETF` (학술적 팩터 모멘텀 + 지연 보정 French 48업종 분산):** ETF 복제 팩터(`IWM/SPY` 규모, `IWD/IWF` 가치, `SPLV/SPHB` 저변동, `RSP/SPY` 동일가중)의 1~12개월 팩터 모멘텀 상위 2팩터에 100% 상시 배분(별도로 `factors/french/`에 `+45일` PIT 지연 보정한 1998+ 장기 진단 병행). | `external/equities/us/yahoo_daily_us_etf.parquet` (`SPY,IWM,IWD,IWF,SPLV,SPHB,RSP`, XTREND33 외), `external/equities/factors/french/` (진단) | 16 / 48 / 12m / **$0.31** | `N_I_new +16` | 레지스트리·F·G에 팩터 모멘텀 0건(`NEWG-US-08`은 개별 스타일 ETF 수익률, 본 건은 팩터 스프레드 지속성) | **78** (신규 14 + 해소 18 + 약세 16 + 데이터 18 + 효율 12) · **Tier 2** | `SPLV/SPHB` 상장일(2011년) 제약 → 2003~2011은 `IWM/IWD/IWF/RSP` 4팩터로 코호트 고정 |
| `NEWI-30` | `c-신규` | **`US-CREDIT-INFLATION-BOND-LADDER` (채권·신용·물가 독립 사다리 — 주식 상관 < 0.5 겨냥):** `TIP/IEF`(시장 내재 인플레 기대 추세)와 `HYG/LQD`(신용 위험선호 추세) 2×2로 `TLT, IEF, LQD, HYG, TIP, SHY` 6개 채권 ETF 내부에서만 상시 100% 로테이션(주식 베타 0으로 독립 슬롯 겨냥). | `us_design_etf.parquet` (`TLT,IEF,LQD`) + `yahoo_daily_us_etf.parquet` (`HYG,TIP,SHY`, XTREND33 외) | 16 / 48 / 11m / **$0.29** | `N_I_new +16` | `NEWG-US-04`는 주식 `SPY/QQQ` 타이밍; **순수 채권·물가 사다리 독립 알파**는 0건 | **89** (독립상관<0.5 23 + 약세 19 + 데이터 20 + 신규 14 + 효율 13) · **Tier 1** | 채권군 자체 변동성 낮아 SPY 절대수익 비교 시 기준 해석(독립 채권 슬롯 vs SPY) 사전 고정 필수 |
| `NEWI-31` | `c-신규` | **`CR-EXCHANGE-NETFLOW-SQUEEZE` (CoinMetrics 거래소 순유출입 & 거래소 보유비중 스퀴즈):** `(FlowOutExUSD − FlowInExUSD) / CapMrktCurUSD` 7~30일 누적 순유출(공급 고갈) 상위 K 롱 / 순유입(매도 압력) 하위 K 숏 또는 2018+ 현물 롱온리 노출 조절(+1일 지연 기본, +2일 스트레스). | `external/crypto/misc/coinmetrics_community_*.csv` (15종 `FlowInExUSD,FlowOutExUSD,SplyExUSD`), `spot_klines_1m/` (2018+ 8종) / `um_klines_1m/` | 16 / 48 / 13m / **$0.34** | `N_I_new +16` | `NEWG-CR-07`(NVT/활성주소 가치평가)과 입력·메커니즘(거래소 재고 흐름) 완전 상이 | **87** (2018약세 19 + 신규 15 + 해소 21 + 데이터 19 + 효율 13) · **Tier 1** | 알트코인별 거래소 주소 태깅 결측률 사전 QA 필수(결측 시 `SIG_SKIP`, 보간 금지) |
| `NEWI-32` | `c-신규` | **`CR-MINER-HASH-MVRV-CYCLE` (BTC 해시레이트 항복회복 + MVRV + 수수료-발행 비율 장기 레짐):** `HashRate` 30d/60d 회복(채굴자 항복 종료), `CapMVRVCur` 과열 상한, `FeeTotNtv/IssTotNtv` 네트워크 수요 결합으로 2017~2026 BTC/ETH 현물 코어 노출을 저빈도(연 2~6회) 조절(+1일/+2일 지연). | `external/crypto/misc/coinmetrics_community_btc.csv` (`HashRate,CapMVRVCur,FeeTotNtv,IssTotNtv`), `spot_klines_1m/` (`BTCUSDT,ETHUSDT`, 2017-08~) | 12 / 36 / 12m / **$0.24** | `N_I_new +12` | 해시레이트·MVRV·수수료비율 레지스트리 264·F·G 전무(0건) | **88** (2018·2022 20 + 데이터 22 + 저회전 20 + 신규 14 + 효율 12) · **Tier 1** | 저빈도 구조상 완료 거래 수 < 60 위험 → 8종 현물 포트폴리오 확산으로 거래 수 확보 병행 |
| `NEWI-33` | `c-신규` | **`CR-USDC-USDT-FLOW-ROTATION` (기관 `USDC` 대 역외 `USDT` 스테이블코인 발행 비중 괴리):** `Δ(USDC / (USDT+USDC))` 상승(미국/기관 자금 유입) 시 BTC/ETH 대형 코어 집중, `USDT` 급증(역외 리테일 유입) 시 유동성 상위 알트 확장, 동시 순유출 시 방어(+1일/+2일 지연). | `external/crypto/misc/defillama_stablecoin_{usdc,usdt}_supply.json`, `spot_klines_1m/` (2018+ 8종) / `um_klines_1m/` | 16 / 48 / 12m / **$0.31** | `N_I_new +16` | `NEWG-CR-06`(총 스테이블 공급 + TVL)과 달리 **USDC vs USDT 내부 구성비** | **76** (신규 14 + 해소 18 + 데이터 17 + 약세 15 + 효율 12) · **Tier 2** | 2023-03 SVB 사태 당시 USDC 디페깅 단발 충격 편향 여부 민감도 확인 필수 |
| `NEWI-34` | `c-신규` | **`CR-FEAR-GREED-ASYM-SWING` (Alternative.me 공포탐욕 2018+ × 하방변동성 비대칭 스윙):** 공포 극단(`FNG <= 20~25`) 이후 `FNG` 5일 반등 + 하방 반분산 축소(항복 종료) 시 진입, 탐욕 극단(`FNG >= 75~80`) + 상방 과열 꺾임 시 방어(2018-02~ 현물 8종, +1일/+2일 지연). | `external/crypto/misc/fear_greed_alternative_me.json`, `spot_klines_1m/` (2018+ 8종) | 12 / 36 / 12m / **$0.24** | `N_I_new +12` | Alternative.me 공포탐욕 지수 사용 가족 레지스트리·F·G 0건 | **77** (2018·2022 19 + 데이터 19 + 해소 15 + 신규 12 + 효율 12) · **Tier 2** | 공포탐욕 지수 산출 공식의 외부 블랙박스성 및 2018-02 이전 부재(2018-02~2023-11 커버) |

---

### 2-4. 유형 (d): 실패 원인 자체를 겨냥한 구조 설계 10개 (`NEWI-35` ~ `NEWI-44`)

> **역설계(Failure-First) 원칙:** 과거 수익 아이디어를 쫓는 대신, Section 1 분류표의 5대 사망 원인(**T1 비용**, **T2 레짐/종목 집중**, **T3 표본/귀무**, **T4/T5 데이터·생존편향**)을 수학적 제약으로 제거한 구조부터 먼저 설계한다.

| ID | 유형 | 겨냥 실패원인 · 경제 가설 및 인과적 신호 정의 | 필요 데이터 (서버 경로, `trading_data/` 기준) | 설정 / 잡 / 분 / Spot($, +20%) | 분모 계상 | 중복 점검 (registry · F · G) | 우선순위 점수(근거) · 티어 | 핵심 위험 |
|---|---|---|---|---:|---|---|---:|---|
| `NEWI-35` | `d-실패대응` | **[T1 비용 직격] `ANTI-COST-HYSTERESIS-CORE-US` (초저회전 데드밴드 코어-위성):** 승인 11종 ETF 모멘텀·리스크패리티 목표비중에 **최소 괴리 문턱 `|w_t - w_{t-1}| >= δ` (`δ ∈ {5%, 10%, 15%}`) + 최소 보유 10~20일**을 강제해 연간 회전율 `< 150%` 및 비용 2배 수익 유지율 `>= 85%` 달성 겨냥. | `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` (승인 11종) | 12 / 36 / 11m / **$0.22** | `N_I_anti +12` | 데드밴드 회전율 상한 중심 코어-위성 설계 레지스트리·F·G 0건 | **89** (T1직격 25 + 데이터 24 + 약세 19 + 효율 13 + 신규 8) · **Tier 1** | 데드밴드가 너무 크면 2020-03 같은 급락장 전환 지연 위험 |
| `NEWI-36` | `d-실패대응` | **[T2 집중·2022 직격] `ANTI-CONC-ALLWEATHER-TREND-US` (4사분면 전천후 리스크패리티 + 버킷 캡):** 성장(`SPY/QQQ`) · 디플레(`TLT/IEF`) · 인플레(`GLD/DBC`) · 단기물가(`TIP/SHY`) 4버킷에 **단일 버킷 최대 비중 40~50% 캡 + 추세 틸트**를 강제해 단일 연도 수익 집중 `< 35%` 및 2008/2018/2022 동시 방어 겨냥. | `us_design_etf.parquet` + `yahoo_daily_us_etf.parquet` (`DBC,TIP,SHY`, XTREND33 외) | 12 / 36 / 11m / **$0.22** | `N_I_anti +12` | `NEWG-US-05`(상관 스위치)와 달리 **4사분면 상시 버킷 캡 + 리스크패리티 추세** | **90** (T2직격 25 + 약세 20 + 데이터 20 + 효율 13 + 신규 12) · **Tier 1** | 강세장(2013~2017)에서 SPY 단일 매수후보유 대비 절대수익 열위 위험 |
| `NEWI-37` | `d-실패대응` | **[T2 코인집중 직격] `ANTI-CONC-CR-BALANCED-TREND` (종목 캡 + 일별 군집 제한 + BTC 베타 중립 중기 추세):** `CR-BASIS`(상위3 제외 붕괴)·`COINA-131`(2023 87%) 해소 위해 종목당 최대 비중 `1/(2K)`, 동일일 신규 진입 최대 2종목, **롤링 BTC 베타 중립화(`β_BTC=0`)**를 내장한 일봉 돌파 추세 롱숏. | `external/crypto/binance/um_klines_1m/`, `um_fundingRate/` (30종, 1d 리샘플) | 16 / 48 / 15m / **$0.39** | `N_I_anti +16` | `#190 RB500-F1`(무캡·무중립)·`NEWG-CR-04`(OLS 잔차 모멘텀)과 구조적 제약 상이 | **78** (T2직격 23 + 효율 12 + 데이터 17 + 약세 14 + 신규 12) · **Tier 2** | 2018 부재(`TRAIN_ONLY_NOT_G`), 베타 헤지 리밸런싱 비용 점검 필수 |
| `NEWI-38` | `d-실패대응` | **[T1 코인고빈도 비용 직격] `ANTI-COST-CR-WEEKLY-2018` (3일봉/주봉 초저회전 장기 현물 추세·돌파):** 1m~4h 비용 잠식을 완전 탈피해 **3일봉·7일(주봉) 리샘플** + 2017~2026 현물 8종(`BTC..TRX`)에서만 저빈도 채널 돌파·변동성 스탑 추세 검증(2018·2022 약세장 완전 포함, 비용 2배 무감각). | `external/crypto/binance/spot_klines_1m/` (2018+ 8종), `scratchpad/strategy_bt/data_long/` | 12 / 36 / 12m / **$0.24** | `N_I_anti +12` | `NEWG-CR-11`(일봉 상관보정 연속배분)·레인 F(`donchian70` UM)와 달리 **3d/7d 주봉 현물 8종** | **87** (T1직격 23 + 2018·2022 20 + 데이터 21 + 효율 13 + 신규 10) · **Tier 1** | 주봉 전환 빈도가 낮아 8종 합산 완료 거래 >= 60건 달성 여부 사전 확인 필수 |
| `NEWI-39` | `d-실패대응` | **[과최적화·T1/T2 직격] `CROSS-MKT-UNIVERSAL-TSMOM` (시장별 튜닝 금지 · 3개 시장 동일 규칙 동시 검증):** 단 2파라미터(`L ∈ {20, 60, 120}일`, 목표변동성 `σ_tgt ∈ {10%, 15%, 20%}`) 변동성 정규화 추세(`sign(r_L)/RV_L`)를 **① 미국 ETF 11종, ② 글로벌 선물 34종, ③ 코인 2018+ 현물 8종**에 **단 1개 숫자도 바꾸지 않고** 동시 적용해 교차시장 일관성으로 판정. | `us_design_etf.parquet`, `yahoo_daily_futures.parquet` (34종), `spot_klines_1m/` (2018+ 8종) | 9 / 36 / 14m / **$0.27** | `N_I_anti +9` (3시장 공동 1규칙 = 최저 분모!) | 3개 독립 시장 무튜닝 동시 검증은 레지스트리 264·F·G 전무 | **93** (T1/T2/과최적화 직격 25 + 약세 20 + 신규 15 + 효율 15 + 데이터 18) · **Tier 1** | 시장별 거래일(252 vs 365)·선물 롤오버 갭 정규화 및 각 시장 개별 G + 통합 보고 필수 |
| `NEWI-40` | `d-실패대응` | **[과최적화·T3 직격] `CROSS-MKT-VOL-COMPRESS-BREAK` (다중 시장 변동성 수축→확장 비대칭 돌파):** `EXPLORE1000 E레인`(+21bp 독립 재확인)을 3개 시장(US ETF 11종 × 글로벌 선물 34종 × 코인 현물 8종) 일봉/3일봉에 동일 규칙(`RV_10/RV_60 < θ` 후 20일 채널 돌파, ATR 추적손절)으로 동시 검증해 표본·과최적화 동시 해결. | `us_design_etf.parquet`, `yahoo_daily_futures.parquet`, `spot_klines_1m/` (2018+ 8종) | 12 / 48 / 14m / **$0.37** | `N_I_anti +12` | `RB500-F3`(코인 단기)·`P8-A`(1m)의 비용 실패를 3시장 일봉·동일규칙으로 재설계 | **81** (해소 22 + 약세 19 + 신규 13 + 데이터 16 + 효율 11) · **Tier 2** | 3시장 간 변동성 분포 차이로 단일 `θ`가 한 시장에서 저표본 유발 가능 → 백분위 기반 `θ`로 정규화 |
| `NEWI-41` | `d-실패대응` | **[T5 코인 2018·생존편향 직격] `ANTI-SURV-KRAKEN-2017-COHORT` (Kraken 2013+ 풀 아카이브 PIT 근사 장기 검증):** 레인 H가 S3에 기적재한 `Kraken_OHLCVT_Full.zip`(9.55 GB)에서 **2017-12 기준 거래대금 상위 코호트**를 구축해 2018·2022 약세장 추세·변동성 타겟 검증(Binance 2020 한계 돌파). | `external/crypto/kraken/ohlcvt_full_2026-09-30/Kraken_OHLCVT_Full.zip` (레인 H S3 `raw/crypto/kraken/` 기적재) | 12 / 48 / 20m / **$1.11** (`r7i`) | `N_I_anti +12` | Kraken 풀 아카이브 기반 2017 코호트 검증은 레지스트리 264·F·G 전무 | **64** (T5직격 23 + 약세 18 + 신규 14 + 데이터 5 + 효율 4) · **Tier 3** | **ZIP 내부 상폐 페어 포함 여부·2017 거래량 완결성 `확인 안 됨`** → Stage 0 QA 통과 전까지 잡 0건(조건부 Tier 3) |
| `NEWI-42` | `d-실패대응` | **[T4/T5 권리·게이트 직격] `ANTI-SURV-CLEAN11-DUAL-ANCHOR` (최고 게이트 청정도 · 승인 11 ETF + Public Domain 국채 + CBOE 전용):** Yahoo `RIGHTS_HOLD`·생존편향을 피하기 위해 이미 승인·분리된 `us_design_etf.parquet` 11종 + 미 재무부 곡선 + CBOE 지수만 사용해 **추세 + 거시스트레스 듀얼 앵커 상시 100% 배분**. | `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet`, `macro/treasury_par_yield_curve.parquet`, `vix/cboe_index_history.parquet` | 12 / 36 / 10m / **$0.20** | `N_I_anti +12` | 추가 ETF 0종, 데이터 게이트 통과율 최우선 설계; G 24종 비중복 | **94** (데이터·권리 25 + 약세 20 + 해소 23 + 효율 14 + 신규 12) · **Tier 1** | 11종 소수 자산군이라 G 미사용 종목군 검증 시 별도 허용 코호트 사전 지정 필요 |
| `NEWI-43` | `d-실패대응` | **[T3/T4 순환이동 붕괴 직격] `ANTI-NULL-CONTINUOUS-TILT-US` (연속 가중 코어 틸트 `SPY 60% + α·Signal 40%`):** 이진 스위칭(`FOREIGNLEAD` 순환 115/1000 무효)을 폐기하고 매주 고정 요일에 `w_t ∈ [0.6, 1.0]` 연속 가중치로 `SPY ↔ QQQ/TLT/GLD`를 조정해 **순환이동 1,000/1,000(100% 유효)**과 비용·노출 동등성을 수학적으로 보장. | `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet`, `macro/treasury_par_yield_curve.parquet`, `vix/cboe_index_history.parquet` | 12 / 36 / 11m / **$0.22** | `N_I_anti +12` | 순환이동 100% 유효성 보장 연속 코어 틸트 구조는 레지스트리·F·G 0건 | **82** (T3/T4직격 23 + 데이터 23 + 약세 19 + 효율 10 + 신규 7) · **Tier 2** | 40% 위성 상한 때문에 초과수익 폭이 작아 PF·EV 문턱 달성력 확인 필요 |
| `NEWI-44` | `d-실패대응` | **[탐색 단기 분리] `EXPLORE-CEX-DEX-BVOL-MICRO` (Hyperliquid DEX vs Binance CEX 펀딩 괴리 + `opt_BVOLIndex` 1초 IV 점프):** 서버 기보유 단기 고해상도 데이터(2023-05/06~)를 G 트랙과 오염시키지 않고 분리 진단(**`EXPLORATORY_SHORT_WINDOW / TRAIN_ONLY_NOT_G`, G 제출 영구 금지**). | `external/crypto/misc/hyperliquid_funding_{BTC,ETH,SOL,BNB,DOGE,XRP}.json` (2023-05~), `external/crypto/binance/opt_BVOLIndex/` (2023-06~) | 8 / 24 / 15m / **$0.42** (`r7i`) | `N_I_exp +8` (전역 N 산입, G 불가) | Hyperliquid 펀딩·Binance `opt_BVOLIndex`는 레지스트리 264·F·G 전무(0건) | **45** (신규 15 + 데이터 10 + 해소 10 + 효율 6 + 약세 4) · **Tier 3** | 코인 TRAIN 컷오프(`2023-11-06`) 전 **5~6개월뿐** → G 판정 불가, 예산 최후순위 보류 |

---

## 3. 전체 합산 비용표, 우선순위 티어 및 `$70` 상한 통합 배분 ('추가분' 분리)

### 3-1. 레인 I 단독 추가분 비용표 (서울 `ap-northeast-2` Spot, 2026-12-05 계획 가정)

> **가격 가정 명시:** `c7i.8xlarge`(30 슬롯, `$0.68/hr`) · `r7i.4xlarge`(12 슬롯, `$0.58/hr`), 패킹 오버헤드 `1.20×`, Spot 중단 재실행+EBS 예비비 `+20%`. 실제 Spot 단가·가용량·크레딧 잔액은 실행 당일 콘솔 확인 전 **확인 안 됨**. S3 `raw/`(29.25 GiB)는 레인 H가 이미 적재 완료했으므로 레인 I는 추가 결과 저장·요청 증분(`$0.30`)만 계상한다.

| 구분 / 단계 | 계획 수 | 설정 수 | 총 잡 수 | 총 슬롯시간(h) | 인스턴스 구성 | 청구 인스턴스 시간(h) | 기본 Spot($) | +20% 재시도·EBS($) | 단계 하드캡($) |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| **Stage 0 · 레인 I 증분 ETL** | — | 0 | 14 | 3.1 | `c7i`(8) / `r7i`(6) | `0.04 + 0.20 = 0.24` | $0.15 | $0.17 | **$0.50** |
| **Tier 1 (점수 83~94, 핵심 20종)** | 20 | 293 | 888 | 177.3 | `c7i.8xlarge` | 7.09 | $4.82 | **$5.79** | **$8.00** |
| **Tier 2 (점수 72~82, 확장 18종)** | 18 | 276 | 840 | 181.0 | `c7i.8xlarge` | 7.24 | $4.92 | **$5.91** | **$8.00** |
| **Tier 3 (점수 45~68, 조건부 6종)** | 6 | 86 | 270 | 61.6 | `c7i`(198) / `r7i`(72) | `1.58 + 2.20 = 3.78` | $2.35 | **$2.82** | **$4.00** |
| **Stage 1B · 10k 고해상도 귀무 (`N +0`)** | (상위 ≤32셀) | 0 | 320 | 106.7 | `c7i.8xlarge` | 4.27 | $2.90 | **$3.48** | **$4.50** |
| **Stage 2 · 동결 1회 Validation** | (생존 ≤6가족) | 0 | 120 | 30.0 | `c7i.8xlarge` | 1.20 | $0.82 | **$0.98** | **$1.50** |
| **Stage 3 · F+G+I 통합 Z 합병 (`B=10k`)** | — | 0 | 30 | 9.0 | `r7i.4xlarge` | 0.90 | $0.52 | **$0.63** | **$1.00** |
| **레인 I 추가 S3 결과 저장·요청 증분** | — | — | — | — | S3 Standard (`apne2`) | — | — | **$0.30** | **$0.50** |
| **레인 I 추가분 합계 (44계획 전수)** | **44** | **655** | **2,482** | **568.6** | `c7i 21.43h + r7i 3.30h` | **24.73 inst-hr** | **$16.48** | **$20.08** | **$28.00** |
| **2.0× 최악 스트레스 (단가·시간 2배)** | 44 | 655 | 2,482 | 1,137.2 | 동일 | 49.46 inst-hr | $32.96 | **$39.86** | **$45.00** |

*유형별 요약: (a) 12계획/182설정/$3.74 · (b) 10계획/172설정/$3.66 · (c) 12계획/184설정/$3.47 · (d) 10계획/117설정/$3.64 (Stage 1A 합계 $14.52). 시장별 요약: US ETF 24계획/378설정/$7.07 · Crypto 17계획/244설정/$6.53 · Cross-Market 3계획/33설정/$0.91.*

### 3-2. 우선순위 티어 구성 (Tier 1 / 2 / 3)

- **Tier 1 — 즉시 착수 최우선 (20계획, 293설정, Stage 1A `$5.79`):**
  - 점수 90~94: `NEWI-42`(94, 승인11+공식곡선+CBOE), `NEWI-39`(93, 3시장 무튜닝 TSMOM), `NEWI-28`(92, 금리속도 충격), `NEWI-23`(91, CBOE `VIX9D/1Y` 2D곡면), `NEWI-26`(90, 구리/금·에너지), `NEWI-36`(90, 4사분면 전천후 캡)
  - 점수 83~89: `NEWI-30`(89, 채권사다리), `NEWI-35`(89, 초저회전 데드밴드), `NEWI-02`(88, RV×Fear&Greed 2018+), `NEWI-32`(88, 해시·MVRV 2018+), `NEWI-13`(87, US 3-신호 조합), `NEWI-31`(87, 거래소 순유출), `NEWI-38`(87, 주봉 현물 2018+), `NEWI-01`(86, 스마트−리테일 L/S+군집차단), `NEWI-18`(86, 코인 2018+ 3축 조합), `NEWI-24`(86, `VXN/VXEEM` IV스프레드), `NEWI-07`(85, 글로벌 주간확산), `NEWI-04`(84, 모멘텀×저하방베타+버퍼), `NEWI-08`(84, `DSPX`+SPY코어), `NEWI-15`(83, US 4-팩터 틸트)
- **Tier 2 — 1차 결과 확인 후 확장 (18계획, 276설정, Stage 1A `$5.91`):**
  - `NEWI-43`(82), `NEWI-21`(81), `NEWI-40`(81), `NEWI-14`(80), `NEWI-27`(80), `NEWI-16`(79), `NEWI-25`(79), `NEWI-09`(78), `NEWI-29`(78), `NEWI-37`(78), `NEWI-03`(77), `NEWI-34`(77), `NEWI-19`(76), `NEWI-33`(76), `NEWI-12`(75), `NEWI-20`(75), `NEWI-06`(74), `NEWI-05`(72)
- **Tier 3 — 조건부·진단·보류 (6계획, 86설정, Stage 1A `$2.82`):**
  - `NEWI-17`(68, 5-신호 BIBD 조합 — Tier 1 통과 시만), `NEWI-22`(66, 결합 연산자 비교), `NEWI-41`(64, Kraken 2017+ — Stage 0 ZIP QA 통과 시만), `NEWI-11`(58, `L01/L08` 조정치 격자), `NEWI-10`(54, `VOLREG-R1` 조정치 격자 `TRAIN_ONLY_NOT_G`), `NEWI-44`(45, Hyperliquid/`opt_BVOLIndex` 5~6개월 단기 탐색, G 불가)

### 3-3. 레인 F + 레인 G + 레인 I 통합 `$70.00` 컴퓨트 상한 배분표 (중복 계상 0)

> **중복 제거 원칙:** S3 `raw/` 1개월 저장(`$0.74`)·PUT/HEAD(`$0.46`)·스모크(`$0.20`) 등 공통 인프라 `$2.00`은 **단 1회만 계상**하고, 레인 G 기본표(`$26.95`)에서 공통 S3 `$1.50`을 뺀 **순수 컴퓨트 `$25.45`**를 사용한다. 레인 F(`$65.25` 단독 상한)는 `c7i.4xlarge` 보수 가정치이므로, `c7i.8xlarge` 공유 패킹 및 핵심 조합 우선 집행 시의 2가지 조정안을 제시한다.

| 통합 시나리오 | 공통 인프라 (S3·스모크 1회) | 레인 F 몫 (기존 4+1) | 레인 G 몫 (신규 24종 컴퓨트) | **레인 I 추가분 (겹침 0)** | **총 합계 (상한 `$70`)** | `$70` 대비 여유 (`$90` 대비) |
|---|---:|---:|---:|---:|---:|---:|
| **안 A · F+G+I 전수 균형 집행 (권장)** | `$2.00` | `$20.00` (단독+EW/InvVol, `c7i.8xl` 패킹) | `$25.45` (24종 전수) | **`$19.78` (44종 전수: T1+T2+T3+10k귀무+Z)** | **`$67.23`** | **`$2.77` (`$22.77`)** |
| **안 B · F 보수 배정 + I Tier 1 우선** | `$2.00` | `$30.00` (F 우선권 보존) | `$25.45` (24종 전수) | **`$9.16` (I Tier 1 20종 `$5.79` + ETL `$0.17` + 축소 10k/Val/Z `$3.20`)** | **`$66.61`** | **`$3.39` (`$23.39`)** |
| **안 C · 2.0× 최악 단가 방어 (순차 컷오프)** | `$2.00` | `$18.00` (F 핵심) | `$25.45` (G Tier 1 16종 2× 가정) | **`$18.32` (I Tier 1 20종 2× 최악 스트레스 포함)** | **`$63.77`** | **`$6.23` (`$26.23`)** |

---

## 4. 다중검정 보정, 분모 계상 및 3단계 시간 분할

### 4-1. 누적 분모 `N_total` 증가 영향과 유형별 산입 규칙

```text
N_total = N_hist + N_F + N_G + (N_I_var + N_I_tune + N_I_combo + N_I_new + N_I_anti + N_I_exp)
```

| 단계적 확장 시나리오 | 레인 I 추가 설정 | 누적 `N_total` (잠정 `N_hist=6,248`, `F≤114`, `G=536` 기준) | 기준 대비 증가율 | 엄격 Bonferroni (`0.05/N`) | 단측 임계 `z` |
|---|---:|---:|---:|---:|---:|
| 기존 + F + G 기본 | +0 | `6,898` | 기준(0%) | `7.25e-6` | `4.336` |
| **+ 레인 I Tier 1 (20계획)** | **+293** | **`7,191`** | **+4.2%** | **`6.95e-6`** | **`4.345`** (`+0.009σ`) |
| **+ 레인 I Tier 1+2 (38계획)** | **+569** | **`7,467`** | **+8.2%** | **`6.70e-6`** | **`4.353`** (`+0.017σ`) |
| **+ 레인 I 전수 (44계획, T3 포함)** | **+655** | **`7,553`** (확장 포함 최대 `7,793`) | **+9.5%** | **`6.62e-6`** (`6.42e-6`) | **`4.356`** (`+0.020σ`) |

- **핵심 통계 해석:** 44개 계획 655설정을 모두 추가해도 `N_total` 증가율은 `+9.5%`, 정규 임계치 상승은 **`+0.020σ`**에 불과해 검정력 손실이 극히 작다. 대신 모든 계획을 12~18설정(최대 30설정)으로 캡핑해 분모 폭발을 원천 차단했다.
- **유형별 분모 계상 규칙 (누락·이중가산 방지):**
  1. `a-조정치격자`(`NEWI-10, 11`): `N_I_tune`에 **100% 산입**하되 부모 가족과 동일 상관 군집(`|ρ|>=0.5`)으로 1건 제한(독립 증거 슬롯 추가 금지).
  2. `b-조합`(`NEWI-13~22`): 실제 고정·평가되는 부분집합×가중×순서 셀만 `N_I_combo`에 `+1`. 사전 SHA-256 샘플링에서 제외된 순열이나 단계 중단으로 미실행된 순열은 `0`.
  3. 실패·중단·`X5 RUN_INVALID`·철회된 고정 설정은 전부 `N_total`에 유지하고 전역 Holm에서 `p = 1.0` 부여.
  4. `jobs.jsonl`에서 동일 `param_slice`의 `base_stress` 잡 1개만 `denominator_contribution = len(config_ids)`를 갖고, 나머지 귀무 배치(`B01..Bk`), 10k 증폭, 재시도, 검증, 홀드아웃 잡은 **`denominator_contribution = 0`**으로 고정.

### 4-2. F + G + I 통합 4중 다중검정 보정 (`Stage 3 · item Z`)

1. **White's Reality Check (RC) & Hansen's SPA:** 레인 F·G·I 전체 완료 설정(및 복원 가능한 과거 수익률 열)을 시장군별 공통 거래일 `M × T` 비용·펀딩 후 벤치마크(BTC/SPY) 초과수익 행렬로 합병한다. Politis–Romano Stationary Bootstrap(`B = 10,000`회, 기대 블록 길이 `L = 20`일 및 민감도 `L ∈ {10, 40}` 병기)을 **모든 열에 동시 적용**해 상관 구조를 보존한 채 `max_k T_k` 분포를 산출한다. 코인·미국·선물 패널 간에는 2차 **Holm 보정**을 추가하고, 시뮬레이션 p값 `(초과+1)/(B+1)`의 **95% 상측 신뢰한계**가 문턱 이하일 때만 통과 인정.
2. **Deflated Sharpe Ratio (DSR ≥ 0.95):** 비용 후 샤프 비율을 왜도(`γ_3`), 첨도(`γ_4`), 자기상관 보정 유효 표본(`T_eff`), 그리고 **원시 누적 `N_total`** 기준 기대 최대 샤프(`E[max SR]`)로 보정해 **`DSR >= 0.95`**를 승격 필수 조건으로 둔다. 고유값 기반 유효 시험 수 `N_eff_corr`는 진단 병기만 허용(문턱 완화 금지).
3. **Holm-Bonferroni + G 엄격 Bonferroni (`0.05 / N_total`):** 전 `N_total`개에 대해 Holm step-down과 엄격 Bonferroni(`<= 6.62e-6`)를 모두 요구한다. 1,000회 순환이동은 해상도(`0.001`)가 부족하므로 Stage 1B에서 상위 `<= 32` 생존 셀에 10,000회 이상 귀무 증폭(분모 +0) 및 사전 검증된 꼬리 추정/100만 회 부트스트랩 해상도를 확보하지 못하면 **`미확정`(승격 차단)**으로 판정한다.
4. **상관 군집 1건 제한:** 생존 후보 간 일별 수익률 상관이 `|ρ| >= 0.50`이면 동일 베팅으로 묶어 대표 1건만 인정.

### 4-3. 3단계 시간 분할 및 봉인 홀드아웃 경계

| 단계 | 코인 구간 (UTC 마감) | 미국 ETF / 선물 구간 (XNYS) | 허용 작업 및 엄격 금지 |
|---|---|---|---|
| **1단계 · TRAIN** | `시작 ~ 2023-11-06T16:00:00Z` | `시작 ~ 2018-10-26` | 격자 실행, 내부 3-fold Purged WF, 이웃 70% 평탄도, S1(비용2×)/S2(1봉지연)/상위3제외, 귀무(200/1k → 10k). 시장군별 최대 3개 독립 후보(`|ρ|<0.5`) 동결(`FROZEN_I_*.md`). |
| **2단계 · 검증 (1회)** | `2023-11-07 ~ 2026-05-31` | `2018-10-27 ~ 2026-05-31` | 동결본에 **단 1회** 실행. 탈락 후 재튜닝·재선정 영구 금지. 미국은 2022 약세장 상대성과 + 미사용 코호트 검증, 이어 Stage 3 통합 RC/SPA/DSR/Holm 실행. |
| **3단계 · 최종 홀드아웃 (봉인)** | **`2026-06-01 ~ 2026-11-19`** | **`2026-06-01 ~ 2026-11-19`** | 별도 S3 접두사·IAM 거부 정책으로 물리 격리. Stage 1+2+통합 Z+`codex3` 독립 재현+사용자 명시 승인 모두 통과 시에만 최종 1회 개봉. 생존 0건 시 개봉 0회. |

---

## 5. `jobs_I_RESULT_DRIVEN_20261205.sample.jsonl` 명세 및 Go/No-Go 게이트

동봉 샘플 파일: [`jobs_I_RESULT_DRIVEN_20261205.sample.jsonl`](jobs_I_RESULT_DRIVEN_20261205.sample.jsonl) (**20줄**: Stage 0 증분 ETL 2줄 + 유형 (a) 변형 2줄·조정치격자 1줄 + 유형 (b) 조합 EW/InvVol/순열 4줄 + 유형 (c) 신규 US/Crypto 4줄 + 유형 (d) 실패대응·다중시장·탐색단기 4줄 + Stage 1B 10k 귀무 1줄 + Stage 2 Validation 1줄 + Stage 3 F+G+I 통합 Z 1줄).

- **안전잠금 계약:** 전 줄에 `"draft": true`, `"grid_sha256": "PENDING_PREREG_FREEZE"`, `"holdout_forbidden": true`를 강제한다. 디스패처는 미확정 해시·`draft=true`를 무조건 거부(fail-closed)하며, S3 조건부 PUT(`If-None-Match: *`) 선점과 완료 메타 `results/I-20261205/<job_id>/meta.json` 멱등 스킵을 따른다. 서버 로컬 캐시는 `trading_data/cache/aws_sprint/i/`에 격리한다(기존 레인 E `runner.py`와의 배치 호환성은 **확인 안 됨**).

### 실행 전 필수 Go / No-Go 체크리스트

1. **[사용자 확인]** AWS Billing 콘솔 크레딧 잔액·만료일(12-04 이후 유효성) 확인 및 Budgets 알림(`$20/$40/$65`) 설정.
2. **[총괄 확정]** F+G+I 통합 예산 배분안(§3-3 안 A/B/C) 선택 및 `N_hist` 역사 중복 대사 확정.
3. **[데이터·권리 게이트]** ① 2026-06-01 홀드아웃 물리 분리 검증, ② Yahoo 243종 중 승인 11종 외 ETF의 `RIGHTS_HOLD` 방침 확정(미해제 시 `NEWI-42/35/09/12/23/24/28/39` 등 승인 11종 기반 계획만 우선 실행), ③ CBOE `DSPX/VIX9D/VXEEM/CNDR` 시작일 QA, `Fear&Greed`·`CoinMetrics` 지연 경계 QA, `Kraken_OHLCVT_Full.zip` 2017 코호트 QA(미통과 시 `NEWI-41` 잡 0건).
4. **[사전등록·코드검토]** 각 가족별 `PREREG_NEWI_*.md` 고정 → 독립 사전검토 → 경로 가드(`research_paths`)·인과성(prefix invariance) 합성 테스트 → 독립 코드검토 → 로컬 1-샤드 실측($0)으로 비용표 재산정.
5. **[하나라도 미충족 시]** AWS 리소스 생성·디스패치 **0건 유지(No-Go)**.
