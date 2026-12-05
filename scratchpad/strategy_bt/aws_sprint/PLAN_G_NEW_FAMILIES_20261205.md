# 레인 G · 대규모 AWS 연구 계획 2: 새 전략 가족 24종 설계 · 2026-12-05

> **지위와 실행 경계 (사실 확인):** 이 문서는 **계획 초안**이다. 이번 레인의 백테스트·AWS API 호출·S3 업로드·홀드아웃(`>= 2026-06-01`) 개봉·신규 분모 산입은 모두 **0건(비용 $0, 분모 +0)**이다. 기존 계획의 크레딧 약 $90과 만료 추정일(2026-12-04)은 2026-12-05 현재 실계정에서 확인되지 않았으며, 서울 Spot 요율·가용량도 실행 당일 `aws ec2 describe-spot-price-history`와 AWS Billing 콘솔 확인이 선행돼야 한다. 본 계획은 G 통과를 주장하지 않으며, 사전등록 → 독립 사전검토 → 고정 → 합성 테스트 → 독립 코드검토 통과 전에는 어떤 잡도 실행하지 않는다.

---

## 0. 레인 경계와 중복 차단 선언

### 0-1. 레인 E·F·H와의 역할 분리 (비중복 보증)
- **레인 E([PLAN_AWS_SPRINT_20261205.md](PLAN_AWS_SPRINT_20261205.md)) / 레인 H:** AWS 0단계 인프라, IAM 초안, 비용 가드, 멀티파트 업로더 및 `29.45 GiB` 서버 적재 목록.
- **레인 F([PLAN_F_COMBO_SENSITIVITY_20261205.md](PLAN_F_COMBO_SENSITIVITY_20261205.md)):** 기존 `VALIDATION_REQUIRED`·업그레이드 후보 4+1종(`77 dual_thrust_longshort`, `76 donchian70_hysteresis`, `79 momentum-rotation-live-audit-correction`, `80 regime-overlay-design-c`, 조건부 `260 OB-R49`)의 단독 민감도(3×3)와 동일비중·역변동성·순서 의존 **포트폴리오 조합**.
- **레인 G(본 문서):** 레인 F가 다루는 기존 후보·아카이브(`strategy_archive/` S1 일괄 백테스트 포함)·보류/업그레이드 대기열(`COINA-131`, `CR-SPOTFLOW-XS-V2`, `OB-R49`, `US-XTREND-V5`, `VOLREG-R1`)을 **전부 제외**하고, 레지스트리 264건([INDEX.md](../../../docs/research/INDEX.md), [REPORT_C](../../strategy_bt/orderblock_loop/REPORT_C_REGISTRY_BACKFILL_20261204.md))에 없는 **완전 신규 전략 가족 24종(코인 12종 + 미국 ETF 12종)**만 설계한다.

### 0-2. 절대 제외 목록 (과거 실패·규칙·병목 반영)
1. **기각(REJECT) 재탕 금지:** 코인 오더블록·SMC(`OB-R2~R44`, `P6~P9`), 캔들/단순 지표 패턴(`P5~P9`, `round4~11`), 단순 단일거래소 펀딩 극단 역배팅(`COINA-D1`, `OB-R13`, #81, #104~105), 4h 현물−선물 로그 베이시스 역배팅(`CR-BASIS-XS-V1` #106), 단순 횡단면 단기반전·모멘텀·저변동(`COINB-C1~C3`, `RB500-COIN F1~F9`, #78), 미국 현금대기 1/9 슬롯(`US-PAIRMR-V3` #253, `US-ONID-V3` #252, `US-VOLSTATE-V1` #254, `EM10` #221, `ETF-REGIME-HEDGE-V1` #222, `US-FOREIGNLEAD-V1` #111).
2. **펀딩비 차익거래(Cash-and-Carry) 영구 제외:** `AGENTS.md §2.11` 및 `OPERATING_MANUAL.md §3.12`에 따라 펀딩비 수취 차익 전략은 후보에서 전면 배제한다. 본 계획의 캐리 가족은 **국채 수익률곡선 롤다운, CBOE 지수 기간구조·옵션 프리미엄, 글로벌 FX 캐리, 교차거래소(Deribit−Binance) 방향성 괴리**로 구성한다.
3. **한국 ETF 전면 제외:** `KR-ETF-CLOSURE`(#241) 및 사용자 K7 대기 상태에 따라 한국 트랙은 잡 0건.
4. **미국 개별주 생존자 패널 제외:** D10(PIT·상폐 포함 데이터 구매) 미해결에 따라 개별주(`yahoo_daily_us_stocks.parquet`) 기반 가족은 잡 0건. 미국 트랙은 **ETF·공식 국채 곡선·CBOE 일별 지수·FX**만 사용한다.
5. **차단된 거시·달력 입력 제외:** `REPORT_A_DATA_GATES_20261205.md`(#257~259)에서 차단된 XNYS 사후 임시휴장 달력(`US-CAL`), 주별 최초 공개시각 미확인 `CFTC COT`, 16:15 ET 정산 충돌 `CBOE VX 선물`, ALFRED 빈티지 미확인 FRED 수정 계열(`BAA10Y`, `CPI`, `UNRATE`, `NFCI`)은 일절 쓰지 않는다.
6. **`US-XTREND-V5` 미사용 보존 33종 보호:** `PREREG_US_XASSET_TREND_V5_MERGED_DRAFT_20261202.md` §2-2가 보존 대상으로 지정한 33개 ETF(`BKF, BND, DBA, DBB, DBE, DBO, DXJ, EMB, FXA, FXB, FXC, FXE, FXF, FXY, GDX, GSG, ITB, KBE, MUB, SHV, UDN, UNG, VB, VBK, VBR, VEA, VGK, VIG, VTV, VUG, VWO, XOP, XRT`)는 **단 1종도 본 계획의 TRAIN 설계군에 포함하지 않는다.**
7. **미국 ETF 상시 투자(Always-Invested) 설계 원칙:** `US-VOLSTATE-V1`(평균 노출 42%, 순환이동 귀무 실패, SPY 대비 큰 열위)의 교훈(2026-12-02 총괄 기록)을 반영해, 미국 ETF 신규 가족 12종은 모두 **평균 총노출 85~100%의 상시 투자(위험자산↔방어·실물자산 전환 또는 주식 코어 틸트)** 구조로 설계한다.

---

## 1. 서버 보유 데이터 계약 (신규 구매·유료 수집 $0)

모든 입력은 `/home/noroot/CODE/Coin_Trade/trading_data/`에 **이미 존재하는 파일**만 사용한다(레인 E 실측 후보 총 `29.45 GiB`, 19,016파일). 실행 전 레인 H의 매니페스트·체크섬·경계 검증을 통과한 파일만 S3 `raw/`로 적재하며, **2026-06-01 이후 봉이 섞인 원본 파일은 서버에서 사전 분리(TRAIN / Validation / Sealed Holdout 별도 객체·IAM 권한 분리)한 뒤 업로드**한다.

| 데이터 그룹 | 서버 경로 (`trading_data/` 기준) | 검증된 규모·커버리지 | 레인 G 사용 가족 | 필수 사전 데이터 게이트·한계 (정직 명시) |
|---|---|---|---|---|
| Binance UM 1m OHLCV | `external/crypto/binance/um_klines_1m/` | 35종, 2020-01~2026-11 (`99.4M`행, `4.33 GB`) | `CR-01~10, CR-12` | **2018 UM 결측** + 현재 상장 35종 생존편향 → **`TRAIN_ONLY_NOT_G`** 꼬리표 필수. ENA/POL/TON은 2024 상장으로 TRAIN 0행(공통 30종 기준). |
| Binance Spot 1m OHLCV | `external/crypto/binance/spot_klines_1m/` | 33종, 2017-08~2026-11 (`105.8M`행, `4.53 GB`). **2018 이전 8종**: BTC·ETH·BNB·LTC·ADA·XRP·ETC·TRX | `CR-03, CR-06, CR-07, CR-11` | `2017-12`/`2018-02` 7개 파일 비정각 ms(`open_time%60000!=0`, `REPORT_B` 확인) → 4h/1d 집계 전 분 경계 정규화 정책 사전고정 필수. 2025년 마이크로초 전환 정규화 필수. |
| Binance UM 펀딩·마크·프리미엄 | `um_fundingRate/`, `um_markPriceKlines_1m/`, `um_premiumIndexKlines_1m/` | 35종, 2020-01~2026-10/11 (`7.06 GB`) | `CR-01~10, CR-12` | 펀딩은 `adverse_only`·`signed_strict`·`price_only` 3종 동시 보고. 정산 주기 전환(8h↔4h) 이벤트 처리 필수. |
| Binance UM 5m 메트릭 | `external/crypto/binance/um_metrics/` | 35종, BTC 2020-09~ / 다수 2021-12~ (`16.5M`행, `0.81 GB`) | `CR-05` | OI(`sum_open_interest_value`)만 사용(`L/S ratio` 미사용으로 `COINA-131`과 완전 분리). `OI <= 0` 결측 처리, 중복 타임스탬프 마지막 행 고정. |
| Binance UM 호가 깊이 | `external/crypto/binance/um_bookDepth/` | BTC·ETH 2종, **2023-01~2026-11** (`83.3M`행, `1.03 GB`) | `CR-12` | 코인 TRAIN 컷오프(`2023-11-06`) 이전 구간이 약 **10개월**뿐 → `EXPLORATORY_SHORT_WINDOW / TRAIN_ONLY_NOT_G`로 한정, G 승격 불가. |
| Deribit DVOL·펀딩 | `external/crypto/misc/deribit_dvol_{BTC,ETH}_1h.json`, `deribit_funding_{BTC,ETH}-PERPETUAL.json` | DVOL 2021-03~, 펀딩 2019~ (`25 MB`) | `CR-01, CR-02` | DVOL은 2018 부재(`2022` 포함). 1h/8h UTC 마감 정합 및 결측 구간 `SIG_SKIP`(보간 금지) QA 필수. |
| DefiLlama 유동성·TVL | `external/crypto/misc/defillama_stablecoin_{total,usdt,usdc}_supply.json`, `defillama_total_tvl.json` | 일별 (`2.3 MB`) | `CR-06` | 일별 스냅샷 공개 시점 불확실성 방어를 위해 기본 **+1일 지연 적용(+2일 지연 스트레스 동시 검증)** 및 최초 날짜·결측 사전 QA 필수. |
| CoinMetrics 온체인 | `external/crypto/misc/coinmetrics_community_*.csv` | 15종(BTC·ETH·LTC·BCH·DOGE·ADA·XRP·SOL·BNB·TRX·LINK·DOT·AVAX·ATOM·ETC, `14 MB`) | `CR-07` | CC BY-NC 4.0 비상업 개인 연구 허용. UTC 일마감 확정 후 **+1일 익일 시가 체결(+2일 지연 스트레스)** 및 종목별 지표 결측률 사전 QA 필수. |
| 미국 ETF 일봉 (승인+확장) | `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` (11종) + `external/equities/us/yahoo_daily_us_etf.parquet` (243종) | 승인 11종(`SPY,QQQ,DIA,IWM,MDY,EFA,EEM,TLT,IEF,LQD,GLD`) + 기사용 섹터/채권/스타일/국가 ETF | `US-01~12` | **`EQUITY_SOURCES.md` Yahoo 이용권 보류(`RIGHTS_HOLD`)**: 승인 11종 외 ETF는 별도 TRAIN 분리·OHLC/분할/배당 QA를 거쳐야 하며, Yahoo 이용권 확인 전까지 `TRAIN_ONLY_NOT_G / RIGHTS_HOLD` 표기 유지. XTREND 33종 절대 제외. |
| 미 재무부 파수익률 곡선 | `external/equities/macro/treasury_par_yield_curve.parquet` | 14개 만기(1m~30y), 1990-01-02~2026-11-19 (`9,228`행, Public Domain) | `US-01` | 미 재무부 공식 일별 공표(15:30 ET 기준) — FRED 스크래핑·ALFRED 수정 문제 없음. 만기별 결측(예: `1_mo`, `2_mo` 후발)은 `3_mo`/`2_yr`/`5_yr`/`10_yr`/`30_yr` 핵심 만기만 사용. |
| CBOE 일별 현물 지수 | `external/equities/vix/cboe_index_history.parquet` | 21개 지수(`VIX,VIX3M,VIX6M,VVIX,SKEW,COR1M,COR3M,GVZ,OVX,RVX,BXM,PUT` 등, 1990~2026) | `US-02, US-03, US-10, US-12` | VX 선물(16:15 ET, #259 차단) 미사용. 각 지수의 공식 16:00 ET 산출 시각 및 최초 유효일(`VIX6M` 2008-01, `COR3M` 2006-01, `OVX/GVZ` 2009-09) 사전 QA 게이트 필수. |
| Yahoo FX · 글로벌 지수 | `external/equities/us/yahoo_daily_fx.parquet` (32종), `yahoo_daily_indices.parquet` (50종) | 1996~2026 (`14 MB`) | `US-09` | FX 일봉 종가 시각(NY 17:00 vs NYSE 16:00) 경계 충돌 방어를 위해 **FX 신호는 기본 `t-1` 확정값(1영업일 보수 지연)**으로 적용. |

> **참고:** 5 GB 초과 단일 파일(`Kraken_OHLCVT_Full.zip`)과 15일치 틱(`trading_data/tick/parquet/`, 2026-10-28~11-11 — **봉인 홀드아웃 구간에 속함!**)은 본 계획의 Stage 0~2에서 **일절 사용하지 않는다.** (특히 `tick/parquet`는 날짜 자체가 `2026-10~11`로 봉인 홀드아웃 구간이므로 TRAIN/검증 입력에서 전면 차단한다.)

---

## 2. 신규 전략 가족 24종 설계 명세 및 중복 점검표

- **구성:** 코인 12종(`NEWG-CR-01`~`12`, 총 **262설정**) + 미국 ETF 12종(`NEWG-US-01`~`12`, 총 **274설정**) = **24개 독립 메커니즘 가족, 기본 총 536설정**.
- **메커니즘 분포:** 레짐 5종 · 변동성 구조 4종 · 모멘텀/잔차추세 4종 · 평균회귀/분산 3종 · 캐리/커브/프리미엄 5종(펀딩 차익 0건) · 수급/포지셔닝/유동성 3종.
- **공통 체결·비용 규약:** 모든 신호는 봉 `t` 종가까지 확정된 정보만 인과적으로 계산하며 체결은 **`t+1` 시가(next-bar-open)**. 비용은 **차감식**(`gross - entry - exit`): 코인 편도 `6bp`(왕복 `12bp`) + 펀딩(`adverse_only` 주판정, `signed_strict`/`price_only` 병기), 미국 ETF 왕복 `20bp`.
- **공통 격자 설계 원칙:** 모든 가족은 2D/3D 내부점(interior)이 존재하는 **12~24설정**으로 제한하여 분모 폭발을 막으면서도 이웃 70% 평탄도 검정이 구조적으로 가능하게 한다.

### 2-1. 코인 트랙 신규 가족 12종 (`NEWG-CR-01` ~ `NEWG-CR-12`)

| ID | 가족명 | 메커니즘 | 핵심 경제 가설 (인과적 신호 정의) | 필요 데이터 (서버 보유) | 기본 설정 / 잡 수(S1A) | 중복 점검 결과 (`INDEX.md` 264건 · 레인 F 대조) |
|---|---|---|---:|---|---:|---|
| `NEWG-CR-01` | `CR-DVOL-VRP-REGIME` | 변동성(VRP) | Deribit 1h 옵션 내재변동성(`DVOL`) − 후행 실현변동성(`RV_w`)의 분산 프리미엄(`VRP`)이 극단 음수(실현 > 내재, 공포 백워데이션)로 꺾일 때 리스크 축소/현금, 안정 양수 시 BTC/ETH 보유. | `misc/deribit_dvol_{BTC,ETH}_1h.json`, `um_klines_1m`, `um_fundingRate` (2021-03~) | 16설정 / 48잡 | **신규(0건).** `INDEX.md`에 Deribit DVOL 사용 가족 없음. `COINB-C7`(#168)은 가격 기반 `RV_fast/RV_slow` 단순 변동성 확장으로 옵션 IV 미사용. |
| `NEWG-CR-02` | `CR-XVENUE-FUND-SPREAD` | 캐리(교차거래소 괴리) | 기관·옵션 헤지 중심 Deribit 펀딩비와 리테일 중심 Binance UM 펀딩비의 스프레드(`F_bin - F_der`, Z-score)가 극단 이탈 시, 리테일 과잉 레버리지의 방향성 되돌림 매매(**펀딩 차익 아님**, `price_only` 손익 분리 검증). | `misc/deribit_funding_{BTC,ETH}-PERPETUAL.json`, `um_fundingRate`, `um_klines_1m` (2020-01~) | 18설정 / 54잡 | **신규(0건).** #67(펀딩차익), #81, #104~105, #127(`OB-R13`), #155(`COINA-D1`)은 전부 **단일 거래소(Binance)** 수준. 교차거래소 펀딩 괴리는 미탐색. |
| `NEWG-CR-03` | `CR-PERPSPOT-VOLSHARE` | 수급(선·현물 비중) | 30개 코인 횡단면에서 `log(um_quote_vol / spot_quote_vol)`의 롤링 변화율이 급등(선물 투기 과열)한 하위 K 숏, 현물 거래대금 비중이 증가(현물 실수요 유입)한 상위 K 롱(달러중립 4h/1d). | `spot_klines_1m` + `um_klines_1m` + `um_fundingRate` (30종, 2020-01~) | 24설정 / 96잡 | **신규(0건).** #106(`CR-BASIS`, `REJECT`)은 가격 베이시스, #107/#264(`CR-SPOTFLOW`, 레인 B/F)는 테이커 매수−매도 방향 불균형. 본 가족은 **총거래대금 현물/선물 비중**만 사용. |
| `NEWG-CR-04` | `CR-RESID-MOM-XS` | 모멘텀(잔차) | 30개 알트코인의 롤링 OLS(`r_i = α + β_BTC r_BTC + β_ETH r_ETH + ε_i`)로 시장 베타를 직교화한 **표준화 잔차 모멘텀(`Σ ε / σ_ε`)** 상위 K 롱 / 하위 K 숏. 고베타 오염 제거로 2022 동반 붕괴 방지. | `um_klines_1m`, `um_fundingRate` (30종, 4h/1d 리샘플, 2020-01~) | 24설정 / 96잡 | **신규(0건).** #78(`alpha.md`), #163(`COINB-C2`), #193(`RB500-F4`), 레인 F #79(`momentum-rotation`)는 원시 수익률 또는 단순 BTC 비율. **2팩터 OLS 잔차 모멘텀**은 0건. |
| `NEWG-CR-05` | `CR-OI-TURNOVER-CROWD` | 수급(포지셔닝 혼잡) | `Crowding_i = sum_open_interest_value / rolling_quote_vol`(포지션 청산 소요 회전일수 프록시)이 횡단면 상위(과밀·취약)이면서 가격 추세가 꺾인 종목 숏, 저과밀·고회전 종목 롱. | `um_metrics` (OI열만), `um_klines_1m`, `um_fundingRate` (30종, 2021-12~) | 24설정 / 72잡 | **신규(0건).** #157(`COINA-D3`, 단순 OI 증감 z), #160(`COINA-D6`, OI 급락), #156(`COINA-D2`, L/S 비율 — 레인 F 영역)과 입력·경제 메커니즘 완전 분리(`L/S` 미사용). |
| `NEWG-CR-06` | `CR-STABLECOIN-LIQ-REGIME` | 레짐(온체인 유동성) | 온체인 스테이블코인 총발행량(USDT+USDC) 모멘텀과 DeFi TVL 대비 스테이블코인 비중(대기 매수력)으로 유동성 확장/수축 국면을 판별해 BTC/ETH/주요 현물 코어 노출을 조절(+1일 지연 기본). | `misc/defillama_stablecoin_*.json`, `misc/defillama_total_tvl.json`, `spot_klines_1m` (2018 포함 8종) + `um_klines_1m` | 24설정 / 72잡 | **신규(0건).** `INDEX.md`에 DefiLlama 스테이블코인 공급·TVL 기반 전략 없음. |
| `NEWG-CR-07` | `CR-ONCHAIN-VALUATION-XS` | 평균회귀(온체인 가치) | CoinMetrics 15종 코인의 네트워크 활성도(활성주소·온체인 전송가치·수수료) 대비 시가총액 비율(NVT/활동대비 상대가치) 롤링 Z-score 횡단면 상위 K 롱 / 하위 K 숏(+1일 지연 기본). | `misc/coinmetrics_community_*.csv` (15종), `spot_klines_1m`, `um_klines_1m`, `um_fundingRate` | 24설정 / 72잡 | **신규(0건).** `INDEX.md`에 CoinMetrics 온체인 지표 사용 가족 없음. |
| `NEWG-CR-08` | `CR-BETA-DISPERSION-MR` | 평균회귀(분산·상관) | 30개 코인 횡단면 평균 상관계수(`ρ̄_t`)와 수익률 분산(`CS_Disp_t`)이 동시 급등하는 체계적 패닉 공조 국면에서만, 베타 조정 잔차 낙폭 상위 종목을 달러중립 회귀 매매(평시 대기). | `um_klines_1m`, `um_fundingRate` (30종, 4h 리샘플, 2020-01~) | 24설정 / 96잡 | **신규(0건).** #162(`COINB-C1`, 무조건 단기 반전 `REJECT`), #165(`COINB-C4`, BTC-ETH 고정 페어)와 달리 **상관·분산 레짐 조건부 + 베타 조정 잔차** 구조. |
| `NEWG-CR-09` | `CR-INTRADAY-SKEW-VOLOFVOL` | 변동성(고빈도 왜도) | 1분봉에서 직접 산출한 일/주간 **실현 왜도(Realized Skewness)**와 **상하방 반분산 비율(`RS+/RS-`) 및 점프 변동성 비중(BPV)**으로 복권형 급등(고왜도) 종목 숏 / 안정 저왜도 종목 롱. | `um_klines_1m` (30종 1분봉 직접 집계), `um_fundingRate` (2020-01~) | 24설정 / 96잡 | **신규(0건).** 주식 #44(`Gen12` `BLOCKED`)·#46(`Round4` 일봉 63일 저왜도 `REJECT`)은 주식 일봉. **코인 1분봉 고빈도 실현 왜도·반분산·점프 분해**는 0건. |
| `NEWG-CR-10` | `CR-PREMIUM-TERM-SLOPE` | 캐리(프리미엄 기울기) | `um_premiumIndexKlines_1m`에서 계산한 단기(4h/8h) 평균 프리미엄 − 중기(7d/14d) 평균 프리미엄(**기간구조 기울기·가속도**) 횡단면 순위 기반 중기 추세·캐리 결합(과열 상위 꼬리 캡 적용). | `um_premiumIndexKlines_1m`, `um_klines_1m`, `um_fundingRate` (30종, 2020-01~) | 24설정 / 72잡 | **신규(0건).** #106(`CR-BASIS`, 가격 베이시스 수준 역배팅)·#158(`COINA-D4`, 단일창 수준 z)과 달리 **프리미엄 기간구조 기울기 가속**. 단 #106과 사후 상관 진단 필수 보고. |
| `NEWG-CR-11` | `CR-SPOT-2018-VOLTARGET-MOM` | 모멘텀(2018 장기 현물) | 2018 약세장이 포함된 Binance 현물 pre-2019 8종(`BTC,ETH,BNB,LTC,ADA,XRP,ETC,TRX`)에 다중기간(10/30/90d) 신호 합의 + **상관 보정 역변동성 타겟팅(상한 1.0x 롱온리)**으로 2018·2022 두 하락장 정면 검증. | `spot_klines_1m` (pre-2019 8종, 2017-08/2018-06~2023-11 TRAIN) | 24설정 / 72잡 | **신규(0건).** 레인 F #76(`donchian70`, 2020+ UM) 및 #191(`RB500-F2`, 2020+ 고정비중)과 달리 **2018 포함 현물 8종 상관보정 다중기간 변동성 타겟 연속배분**. |
| `NEWG-CR-12` | `CR-MICRO-BOOK-ILLIQ-REGIME` | 유동성(호가 탄성) | `um_bookDepth`의 근거리 대 원거리 호가 기울기(`±1% depth / ±5% depth`)와 잔량 비대칭 지속성으로 유동성 진공(돌파 가속) vs 두꺼운 호가벽(반전) 레짐을 비-오더블록 규칙으로 진단(**탐색 전용**). | `um_bookDepth/{BTC,ETH}USDT`, `um_klines_1m`, `um_fundingRate` (**2023-01~**) | 12설정 / 24잡 | **신규(0건).** #234/#260(`OB-R49`, 레인 F 조건부)은 오더블록 재방문 호가 재충전. 본 가족은 **OB·BOS 완전 배제, ±1%/±5% 기울기 비율**. 단 10개월 단기 표본이라 탐색 한정. |

### 2-2. 미국 ETF 상시투자형 신규 가족 12종 (`NEWG-US-01` ~ `NEWG-US-12`)

> **공통 보증:** ① XTREND V5 보존 33종 미사용, ② 평균 총노출 85~100%(상시 투자), ③ 2008·2018·2022 약세장 SPY 대비 상대성과 보고(TRAIN ≤ 2018-10-26, Validation 2018-10-27~2026-05-31), ④ FRED 수정 계열·COT·VX 선물·XNYS 사후달력 미사용.

| ID | 가족명 | 메커니즘 | 핵심 경제 가설 (인과적 신호 정의, 상시 100% 배분) | 필요 데이터 (서버 보유) | 기본 설정 / 잡 수(S1A) | 중복 점검 결과 (`INDEX.md` 264건 · 레인 F 대조) |
|---|---|---|---:|---|---:|---|
| `NEWG-US-01` | `US-TSY-CURVE-CARRY-ROT` | 캐리(국채 커브) | 미 재무부 공식 파수익률 곡선의 기울기(`10Y-2Y`, `10Y-3M`), 버터플라이 곡률(`2×5Y-2Y-10Y`), 2Y 모멘텀으로 경기·유동성 국면을 나눠 `SPY/QQQ`(주식) · `TLT/IEF`(롤다운 캐리) · `SHY/GLD`(단기/인플레 방어)에 상시 100% 배분. | `macro/treasury_par_yield_curve.parquet`, `us_design_etf` + `SHY` (2002~) | 24설정 / 72잡 | **신규(0건).** #178(`RB1000-US-L01`, `REJECT`)은 섹터 모멘텀 + FRED `T10Y2Y>0` 이진 현금 게이트. **공식 14만기 곡선 곡률·기울기 상시 100% 캐리 로테이션**은 0건. |
| `NEWG-US-02` | `US-VIX-TERM-RATIO-CARRY` | 변동성(기간구조 캐리) | VX 선물(16:15 ET 충돌, #259 차단) 대신 CBOE 현물 지수 비율(`VIX/VIX3M`, `VIX/VIX6M`, 16:00 ET 기준 사전 QA 조건)로 분산 콘탱고 캐리 시 `SPY/QQQ` 100%, 백워데이션 역전 시 `IEF/TLT/GLD` 100% 상시 전환. | `vix/cboe_index_history.parquet` (`VIX,VIX3M,VIX6M`), `us_design_etf` (2008~) | 24설정 / 72잡 | **신규(0건).** #135/#259는 VX 선물 계약, #222/#183은 VIX 절대수준→현금, #237(`VOLREG-R1`)은 `VIX-RV20`. **CBOE 지수 기간구조 비율 + 상시 채권/금 전환**은 0건. |
| `NEWG-US-03` | `US-IMPLIED-CORR-DISPERSION` | 레짐(내재상관·왜도) | CBOE S&P500 내재상관계수(`COR1M`, `COR3M`)와 꼬리위험(`SKEW`, `VVIX`) 롤링 Z-score 급등(체계적 상관 붕괴 경보) 시 `QQQ/IWM` 비중을 `IEF/TLT/GLD`로 연속 재배분, 정상화 시 주식 100% 복귀. | `vix/cboe_index_history.parquet` (`COR1M,COR3M,SKEW,VVIX`), `us_design_etf` (2006~) | 24설정 / 72잡 | **신규(0건).** `INDEX.md`에 `COR1M`, `COR3M`, `SKEW`, `VVIX` 사용 가족 0건. |
| `NEWG-US-04` | `US-CREDIT-EQUITY-RATIO-SWITCH` | 레짐(가격 신용비율) | ALFRED 빈티지 불가로 폐기된 FRED `BAA10Y`(#251)를 대체해, 실시간 종가 비율 `LQD/IEF`(2002~) 및 `HYG/IEF`(2007~)의 추세·변동성 조정 점수로 신용 안정 시 `SPY/QQQ` 100%, 신용 스트레스 시 `IEF/TLT/GLD` 100% 상시 전환. | `us_design_etf` (`SPY,QQQ,LQD,IEF,TLT,GLD`) + `HYG` (2002/2007~) | 24설정 / 72잡 | **신규(0건).** #251(`US-CREDIT-V3`, `BLOCKED`)은 FRED `BAA10Y`. 가격 기반 `LQD/IEF`는 12-02 메모에만 존재하고 사전등록·실행·레지스트리 0건(레인 F 범위 외). |
| `NEWG-US-05` | `US-STOCK-BOND-CORR-PARITY` | 레짐(주식·채권 상관) | 롤링 63/126일 `Corr(SPY, TLT)`가 음수(전통 디플레 헤지 유효)일 때는 주식+국채(`SPY/QQQ` + `TLT/IEF`) 역변동성 패리티, 양수(인플레 동반 하락) 전환 시 채권 헤지를 `GLD/DBC/TIP/UUP` 실물·물가 헤지로 교체하는 상시 100% 배분. | `us_design_etf` + `TIP, DBC, UUP, SHY` (`yahoo_daily_us_etf`, 전부 XTREND 33종 외, 2007~) | 24설정 / 72잡 | **신규(0건).** `INDEX.md`에 **주식−채권 동적 상관 부호 기반 방어자산 교체(국채↔금/원자재/TIPS/달러)** 가족 0건. |
| `NEWG-US-06` | `US-SECT-BREADTH-DEFENSIVE-ROT` | 레짐(경기민감·방어) | 경기민감 섹터 바스켓(`XLY,XLI,XLK,XLF`) 대 방어 섹터 바스켓(`XLP,XLU,XLV`) 상대비율의 모멘텀과 확장 폭으로 경기 확장 시 `QQQ/IWM/민감 상위` 100%, 수축 시 `XLP/XLU/XLV + IEF/GLD` 방어 코어 100% 상시 전환. | `yahoo_daily_us_etf` (`SPY,QQQ,IWM,XLY,XLI,XLK,XLF,XLP,XLU,XLV,IEF,GLD`, 1999~) | 24설정 / 72잡 | **신규(0건).** #40(전월 최하위3 역전), #41(현금 회피 폭 필터), #178/`L01`(현금 게이트), #185/`L08`(섹터/SPY MA), #221(`EM10`)과 메커니즘(민감/방어 복합비율 상시 코어전환) 상이. |
| `NEWG-US-07` | `US-XASSET-VOL-MANAGED-TREND` | 모멘텀(연속 역분산) | Moreira–Muir(2017) 분산 타이밍을 승인 9종 멀티에셋에 적용: `w_i ∝ (1 / RV_i^2) × TrendScore_i`, **총합 100% 정규화(현금 대기 0%)**. 변동성 급등 자산의 비중이 현금으로 사라지지 않고 저변동·상승 자산으로 즉시 재배분. | `us_design_etf.parquet` (승인 9종 그대로, 추가 분리 불필요, 2004~) | 24설정 / 72잡 | **신규(0건).** #254(`US-VOLSTATE-V1`, `REJECT`)는 1/9 이진 현금 ON/OFF(노출 42%), #48~49는 주식 단일 mom126 현금 스케일링. 단 #254와 사후 상관 진단 필수. |
| `NEWG-US-08` | `US-SIZE-STYLE-ROTATION` | 모멘텀(스타일 팩터) | 미국 주식 내부 100% 상시 투자: 대형성장(`QQQ,IWF`) · 대형가치(`IWD,DIA`) · 동일가중(`RSP`) · 중소형(`MDY,IWM`) 간 위험조정 모멘텀(`r_L / RV_L`) 상위 K 스타일 ETF로 월간/격주 회전(주식 베타 상시 ~1.0 유지). | `yahoo_daily_us_etf` (`SPY,QQQ,DIA,IWM,MDY,RSP,IWD,IWF,IVE,IVW`, 2003~) | 24설정 / 72잡 | **신규(0건).** `INDEX.md`에 미국 **스타일·시총·동일가중 ETF 내부 100% 상시 로테이션** 가족 0건(개별주 생존편향 팩터 #38/#47/#180과 별개). |
| `NEWG-US-09` | `US-GLOBAL-FX-CARRY-EQUITY` | 캐리(글로벌 FX 결합) | 중기(1~6개월) 리스크온 환율 캐리 프록시(`AUDJPY=X`, `USDJPY=X`, `EURUSD=X`, `DX-Y.NYB`, `t-1` 확정 지연 적용)와 주요국 ETF(`SPY,EFA,EEM,EWJ,EWG,EWU,EWC,EWA`)의 달러·현지통화 강세 결합 점수로 상위 국가 + `IEF` 상시 배분. | `yahoo_daily_us_etf` (9종, XTREND 33종 외), `yahoo_daily_fx.parquet`, `yahoo_daily_indices.parquet` (2003~) | 24설정 / 72잡 | **신규(0건).** #111(`US-FOREIGNLEAD-V1`, `REJECT`)은 1일 해외 시차 SPY 타이밍, #231(`EQ-ETF-CXREV`)은 단기 반전. **중기 FX 캐리×국가 ETF 로테이션**은 0건. |
| `NEWG-US-10` | `US-CROSS-VOL-RATIO-ALLOC` | 변동성(교차자산 IV) | CBOE 원유 IV(`OVX`)·금 IV(`GVZ`)·소형주 IV(`RVX`) 대 `VIX` 비율(`OVX/VIX`, `GVZ/VIX`, `RVX/VIX`)로 "인플레/원자재 충격 vs 금융/주식 충격"을 분리해 `SPY/QQQ` · `TLT/IEF` · `GLD/DBC/XLE` 간 상시 100% 배분. | `vix/cboe_index_history.parquet` (`VIX,RVX,OVX,GVZ`), `us_design_etf` + `DBC, XLE` (2009-09~) | 18설정 / 54잡 | **신규(0건).** `INDEX.md`에 `OVX`, `GVZ`, `RVX` 교차자산 내재변동성 비율 사용 가족 0건. (한계: 2009-09 시작이라 2008 부재, 2018·2022 포함). |
| `NEWG-US-11` | `US-SECTOR-RESID-MR-ROT` | 평균회귀(섹터 잔차) | 9개 SPDR 섹터(`XLB..XLY`)의 SPY 대비 롤링 60일 베타를 제거한 단기(3~10일) 잔차 과매도 상위 2~3섹터로 **SPY 50% 코어 + 잔차 반전 섹터 50%(또는 100% 섹터 틸트)** 상시 배분(장기 200일 붕괴 섹터 제외). | `yahoo_daily_us_etf` (`SPY,XLB,XLE,XLF,XLI,XLK,XLP,XLU,XLV,XLY`, 1998-12~) | 24설정 / 72잡 | **신규(0건).** #253(`US-PAIRMR-V3`, 3쌍 고정 페어 현금대기 `REJECT`), #40(전월 원시 최하위3 역전 `REJECT`)과 달리 **주간 베타 직교화 잔차 + 상시 100% 주식 코어 틸트**. |
| `NEWG-US-12` | `US-BXM-PUT-VRP-TILT` | 캐리(옵션 프리미엄) | CBOE BuyWrite(`BXM`)·PutWrite(`PUT`) 지수 대 `SPY` 상대강도 모멘텀과 `VIX` 방향 2×2 레짐으로 ① 추세 강세(`QQQ/SPY`), ② 분산 캐리 안정(`SPY/XLP/LQD`), ③ 꼬리 위험(`IEF/TLT/GLD`) 간 상시 100% 배분. | `vix/cboe_index_history.parquet` (`BXM,PUT,VIX`), `us_design_etf` + `XLP` (2002-03~) | 16설정 / 48잡 | **신규(0건).** `INDEX.md`에 CBOE `BXM`·`PUT` 지수 상대강도 사용 가족 0건. |

---

## 3. 다중검정 보정, 3단계 시간 분할, 분모 산입 규약

### 3-1. 분모 폭발 방지 설계 (왜 536설정인가?)
전략·파라미터 조합을 수만 개로 늘리면 Bonferroni·DSR·Reality Check의 통계적 검정력이 무너진다. 레인 G는 **탐색 설정 수를 24가족 × 12~24설정 = 536설정으로 엄격히 제한**하고(격자 확장 상한 `<= 120` 포함 최대 `656설정`), AWS Spot의 병렬 컴퓨팅 자원은 **분모를 키우지 않는 통계 해상도와 체결 현실성 검증**에 집중 투입한다:
- **Stage 1A (기본 536설정):** 전 설정에 대해 기본 + 스트레스(S1 비용 2배, S2 1봉 지연, S3 진입·청산 지연, 상위 3종목 제외, 3-fold Purged Walk-Forward) + **무작위 진입 200회 + 순환이동 1,000회** 실행.
- **Stage 1B (고해상도 귀무 증폭, `N_total` 증가 = 0):** 과거 `VOLREG-R1` 기록(`STATUS.md` 49행)에서 확인된 "1,000회 순환이동의 최소 가능 p값(`0.000999`)이 Bonferroni 문턱(`~8e-6`)보다 너무 거칠다"는 한계를 해소하기 위해, Stage 1A 스크린 통과 상위 `<= 48`개 설정에 **순환이동 10,000회 + 무작위 진입 2,000회**(및 1분봉 슬리피지 현실화)를 추가 실행한다. 새 전략 설정을 추가하지 않으므로 **분모 증가 0**.

### 3-2. 전역 분모 산입 공식 (누락·이중가산 금지)
```text
N_total = N_hist + N_F + N_G_pre + N_G_widen
```
- `N_hist`: 역사적 누적 분모(2026-12-05 기준 잠정 `6,248`, `codex3` 역사 중복 대사 확정값으로 대체).
- `N_F`: 레인 F에서 실제 고정·공개한 설정·조합·순서 시도 수(예: 최대 `114`, 미실행·반려 포함 규약 준수).
- `N_G_pre`: 레인 G에서 사전등록을 **고정하는 즉시** 산입하는 기본 설정 수(전 24가족 실행 시 **`536`**, 중단·실패·`X5 RUN_INVALID`·철회 모두 포함).
- `N_G_widen`: 내부 고원 확인용 격자 확장을 별도 사전등록할 경우 추가 산입(상한 **`<= 120`**).
- **예시 수치:** `N_hist(6,248) + N_F(<=114) + N_G_pre(536) + N_G_widen(<=120) = 최대 7,018` → 기존 잠정 분모 대비 증가율 **+12.3% 이내**, Bonferroni 문턱 `0.05 / 7,018 = 7.12e-6` (`z ≈ 4.34`, 기존 `4.31`과 사실상 동등).
- **잡 단위 중복 방지:** `jobs.jsonl`에서 같은 `param_slice`를 여러 귀무 시드 배치(`null_batch 0..k`)로 쪼갤 때 **`base_stress` 잡 1개만 `denominator_contribution = len(config_ids)`를 갖고, 나머지 귀무 배치·재시도·검증·홀드아웃 잡은 `denominator_contribution = 0`**으로 기록한다. 따라서 `sum(denominator_contribution) == N_G_pre`가 기계적으로 검증된다.

### 3-3. 전체 풀 통계 보정 (Stage 3 · `item Z`, 레인 F + 레인 G 통합)
개별 가족의 단순 p값 통과는 인정하지 않는다. 레인 F와 레인 G의 모든 완료 설정(및 복원 가능한 과거 일별 수익률 열)을 하나의 `M × T` 일별 초과수익(벤치마크 BTC/SPY 차감, 비용·펀딩 반영) 행렬로 통합해 **4중 전역 보정**을 적용한다:
1. **White's Reality Check (RC) & Hansen's SPA:** 공통 거래일 축에서 Politis–Romano Stationary Bootstrap(**`B = 10,000`회**, 기대 블록 길이 `L = 20` 거래일 및 민감도 `L ∈ {10, 40}` 병기; 코인은 `L = 20`일/120개 4h봉)을 모든 전략 열에 **동시 적용**해 상관 구조를 보존한 채 `max_k T_k` 귀무분포를 계산한다. 시장 달력이 다른 코인·미국 패널은 각각 최대 통계량을 구한 뒤 패널 간 **Holm 2차 보정**을 추가한다. 시뮬레이션 p값은 `(초과 + 1) / (B + 1)`과 **95% Wilson/Clopper-Pearson 상측 신뢰한계**를 함께 보고하며, 상측 한계가 문턱을 넘으면 통과로 인정하지 않는다.
2. **Deflated Sharpe Ratio (DSR, Bailey & López de Prado 2014):** 비정규성(왜도 `γ_3`, 첨도 `γ_4`), 자기상관 보정 유효 표본 `T_eff`, 그리고 **원시 누적 `N_total`** 기준 기대 최대 샤프(`E[max SR]`)로 보정한 **`DSR >= 0.95`**를 필수 요건으로 둔다. 상관 행렬 고유값 기반 유효 독립 시험 수 `N_eff_corr`는 진단용으로만 병기하며, `N_eff_corr`로 승격 문턱을 낮추지 않는다.
3. **Holm-Bonferroni + G 엄격 Bonferroni:** 전역 `N_total`개(미평가·복원불가·실패 설정은 `p = 1.0` 부여)에 대한 **Holm step-down**과 기존 G 기준 **`p <= 0.05 / N_total`**을 모두 충족해야 한다.
4. **상관 군집(Cluster) 1건 집계:** 시장군 내 생존 후보 간 일별 수익률 상관이 `|ρ| >= 0.50`이면 같은 베팅으로 묶어 대표 1건만 인정한다.

### 3-4. 3단계 시간순 분할 구조 (TRAIN – 검증 – 봉인 홀드아웃 1회)

| 단계 | 코인 구간 (봉 마감 UTC) | 미국 ETF 구간 (XNYS 거래일) | 열람·실행 권한 및 규칙 |
|---|---|---|---|
| **1단계 · TRAIN (탐색·선별)** | `시작 ~ 2023-11-06T16:00:00Z` | `시작 ~ 2018-10-26` | 격자 실행(536설정), 내부 3-fold Purged WF CV, 이웃 70% 평탄도, S1/S2/S3·상위3 제외, 200/1,000 → 상위 48개 10,000회 귀무. **시장군별 최대 3개 독립 가족(`|ρ|<0.5`)만 파라미터·코드·데이터 SHA-256 동결(`FROZEN_G_*.md`)**. |
| **2단계 · 검증 (Validation, 1회)** | `2023-11-07 ~ 2026-05-31` (~2.56년) | `2018-10-27 ~ 2026-05-31` (~7.6년, 2018Q4·2020·2022 포함) | **동결 후보에만 딱 1회 실행.** 탈락 후 재튜닝·대체·재순위 선정 영구 금지. 미국은 미사용 ETF 검증 코호트(XTREND 33종 제외 별도 목록)와 2022 약세장 SPY 상대성과를 함께 검증. 통과 후보에 대해 Stage 3 전역 RC/SPA/DSR/Holm 실행. |
| **3단계 · 최종 홀드아웃 (봉인, 1회)** | **`2026-06-01 ~ 2026-11-19`** (~5.6개월) | **`2026-06-01 ~ 2026-11-19`** (~5.6개월) | **별도 S3 접두사(`raw_sealed_holdout/`) + 별도 IAM 정책으로 물리 격리.** Stage 1 + Stage 2 + 전역 RC/SPA/DSR/Holm + 독립 재현(`codex3`) + **사용자 명시 승인**을 모두 통과한 동결 후보에만 **최종 1회** 개봉. 생존자 0건이면 개봉 0회. (5.6개월은 단기 확인 창이므로 통과해도 실거래 전 포워드 가상매매 필수.) |

---

## 4. AWS 컴퓨트 비용 추정 (상한 $70 이하, 여유 >= $20)

### 4-1. 서울 리전(`ap-northeast-2`) 인스턴스 및 스팟 가격 가정
> **주의:** 아래 Spot 단가는 2026-12-05 계획용 **보수적 상한 가정치**이며, 실제 집행 직전 `aws ec2 describe-spot-price-history`와 AWS Billing 크레딧 잔액·만료일 확인 후 재산정한다. NAT Gateway, ELB, RDS, Elastic IP, 공인 IPv4, 온디맨드 전환은 사용하지 않는다.
- **CPU 주력 워커 `c7i.8xlarge`** (32 vCPU / 64 GiB RAM, 활성 워커 슬롯 **30개**, 60 GiB `gp3` EBS `DeleteOnTermination=true`): 보수적 Spot 가정 **`$0.68 / 인스턴스·시간`** (서울 온디맨드 ~$1.60/hr 대비 ~58% 할인 가정).
- **메모리 집중 워커 `r7i.4xlarge`** (16 vCPU / 128 GiB RAM, 활성 워커 슬롯 **12개**, 80 GiB `gp3` EBS `DeleteOnTermination=true`): 1분봉 대용량 집계(`ETL`, `CR-09`, `CR-12`) 및 `B=10,000` 전역 부트스트랩 행렬(`Stage 3 Z`) 전용. 보수적 Spot 가정 **`$0.58 / 인스턴스·시간`**.
- **패킹·I/O 오버헤드:** 슬롯 시간 합계에 **1.20배**(인스턴스 부팅·S3 다운로드·꼬리 잡 유휴 반영)를 곱해 청구 인스턴스 시간을 산출하고, 별도로 **Spot 인터럽트·재실행 예비비 20%**를 추가한다.
- **S3·EBS 부대비:** 동일 리전(`ap-northeast-2`) EC2↔S3 전송비는 `$0`. S3 Standard 저장(29.45 GiB × 1개월 ≈ `$0.74`) + PUT/HEAD/GET 요청(`~$0.46`) + 결과 회수(`<1 GiB ≈ $0.10`) + 스모크(`~$0.20`) = **`$1.50`**, EBS `gp3` (`$0.0912/GiB·월`) = **`$0.25`**.

### 4-2. 단계별 잡 수 · 시간 · 비용 추정표 (레인 G 단독 기준)

| 단계 | 내용 | 대상 설정 수 | 총 잡 수 | 잡당 슬롯시간(분) | 총 슬롯시간(h) | 인스턴스 종류 | 청구 인스턴스 시간(h) | 기본 Spot 추정($) | 20% 재시도+EBS 포함($) | 단계 하드캡($) |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| **Stage 0 · ETL** | 1m→4h/1d·고빈도왜도·OI·호가·US QA 피처 생성 | 0 | 27 | 6~28분 | 8.2 | `r7i.4xl`(16) / `c7i.8xl`(11) | `r7i 0.64` / `c7i 0.07` | $0.42 | $0.51 | **$2.00** |
| **Stage 1A · 코인 12종** | `NEWG-CR-01~12` TRAIN 격자+스트레스+1,200귀무 | 262 | 870 | 12~22분 | 239.2 | `c7i.8xl`(750) / `r7i.4xl`(120) | `c7i 8.18` / `r7i 3.48` | $7.58 | $9.18 | **$12.00** |
| **Stage 1A · 미국 12종** | `NEWG-US-01~12` TRAIN 격자+스트레스+1,200귀무 | 274 | 822 | 11~15분 | 173.5 | `c7i.8xlarge` | `c7i 6.94` | $4.72 | $5.72 | **$8.00** |
| **Stage 1B · 10k 귀무** | 상위 `<=48` 통과 셀 10,000순환+2,000무작위 (`N +0`) | 0 | 480 | 20분 | 160.0 | `c7i.8xlarge` | `c7i 6.40` | $4.35 | $5.27 | **$8.00** |
| **Stage 2 · 확장·검증** | 생존 `<=6`가족 고원확장(`<=120`설정) + Validation 1회 | `<=120` | 432 | 15~16분 | 114.0 | `c7i.8xlarge` | `c7i 4.56` | $3.10 | $3.75 | **$6.00** |
| **Stage 3 · 전역 Z·홀드아웃** | 통합 RC/SPA(`B=10,000`)·DSR·Holm + 최종 홀드아웃 1회 | 0 | 52 | 10~20분 | 15.3 | `r7i.4xl`(40) / `c7i.8xl`(12) | `r7i 1.33` / `c7i 0.08` | $0.83 | $1.01 | **$3.00** |
| **인프라 공통 (S3·스모크)** | S3 1개월 저장 + PUT/HEAD/GET + 결과 회수 + 스모크 | — | — | — | — | S3 Standard (`apne2`) | — | — | $1.50 | **$3.00** |
| **레인 G 합계 (기본)** | **24 신규 가족 전주기** | **536 (+<=120)** | **2,683** | **평균 15.9분** | **710.3** | **`c7i 26.23h` + `r7i 5.46h`** | **31.69 inst-hr** | **$21.00** | **$26.95** | **$42.00** |
| **2.0× 최악 스트레스** | 실행시간 2배 또는 Spot 단가 2배 동시 악화 시 | 536 (+<=120) | 2,683 | — | 1,420.6 | 동일 | 63.38 inst-hr | $42.00 | **$52.40** | **$65.00** |

### 4-3. $90 크레딧 기준 여유 예산 및 레인 F와의 공유 상한 조율
- **단독 실행 시 ($70 컴퓨트 상한 / $20 여유 준수):** 레인 G 기본 추정은 **`$26.95`**, 2배 최악 스트레스에서도 **`$52.40`**으로 **$70 상한 대비 최소 `$17.60 ~ $43.05`**, $90 전체 크레딧 대비 **`$37.60 ~ $63.05`의 여유**가 남는다.
- **레인 F + 레인 G 동시/순차 실행 시 공유 예산 조율안 (총괄 확정 필요):**
  - 레인 F 단독 계산비 상한(`$65.25`)과 레인 G 하드캡(`$42.00`)을 단순 합산하면 `$107.25`로 `$70`을 초과한다.
  - 따라서 실제 집행 전 **공유 예산 $70 상한(여유 $20 고정)**을 지키기 위해 총괄이 아래 2안 중 하나를 선택한다:
    1. **안 1 (균형 병행, 권장):** **레인 F `$35` 캡** (단독 4종 + 동일비중·역변동성 조합 우선, 순서 순열은 동일비중 통과 시만) + **레인 G `$33` 캡** (24가족 전수 기본 `$26.95` + `$6` 여유) + **공통 S3/EBS `$2`** = **합계 `$70.00` (여유 `$20.00`)**.
    2. **안 2 (2단계 순차 컷오프):** Stage 0 로컬 1-샤드 실측($0) 후, 1차로 레인 G **우선순위 상위 16가족(Tier 1, 추정 `$19`)** + 레인 F 핵심 조합(추정 `$30`)을 먼저 돌려 총 `$49`로 마친 뒤, 잔여 `$21` 한도 안에서 나머지 8가족(Tier 2)과 고해상도 10k 귀무·순서 탐색을 연다.
- **비용 회로차단기 (Hard Stop):** ① 실행 전 로컬 1-샤드 벤치마크($0)로 실제 `초/잡`을 계측해 비용표 재산정, ② AWS Budgets 알림 `$20 / $40 / $65`(사용자 이메일 등록), ③ 모든 EC2에 `project=sprint`, `lane=g` 태그 및 `shutdown -P +180` 자체 종료 가드, ④ 런처가 `누적 실비 + 실행중 최대 예약액 > 단계 캡`이면 즉시 신규 디스패치 거부, ⑤ 스프린트 종료 직후 `teardown.py` + `audit.py`로 인스턴스·Spot 요청·EBS 볼륨·스냅샷·EIP·NAT 0건 확인 후 S3 버킷 정리.

---

## 5. `jobs.jsonl` 멱등 실행 계약 및 샘플 명세

동봉 샘플 파일: [`jobs_G_NEW_FAMILIES_20261205.sample.jsonl`](jobs_G_NEW_FAMILIES_20261205.sample.jsonl) (30줄: Stage 0 ETL 2줄 + Stage 1A 신규 24가족 각 1줄 + Stage 1B 10k귀무 1줄 + Stage 2 검증 1줄 + Stage 3 전역 Z/홀드아웃 2줄).

### 5-1. 필수 필드 및 멱등·분산 잠금 계약
- **드래프트 안전잠금:** 모든 초안 줄에 `"draft": true`와 `"grid_sha256": "PENDING_PREREG_FREEZE"`를 둔다. 디스패처는 `draft == true`이거나 해시·매니페스트가 미확정인 줄을 **무조건 거부(fail-closed)**한다.
- **필수 핵심 5열 + 계약 필드:**
  1. `job_id`: `sprint_id`, `stage`, `strategy_id`, `shard_id`, `slice_id`, `null_batch`, `prereg_sha256`, `code_sha256`, `data_manifest_sha256`의 정규 직렬화로 고정되는 유일 키.
  2. `strategy_id`: `NEWG-CR-01`..`NEWG-US-12` (또는 `ETL-*`, `Z-POOLED-*`).
  3. `symbol_shard`: `{"universe_id": "...", "shard_id": "...", "symbols": [...]}`. ETL·단일자산 가족은 종목 샤드별 분할, 횡단면·상시포트폴리오 가족은 전체 바스켓 코호트를 명시하고 파라미터 슬라이스×귀무 시드 배치로 분할한다.
  4. `param_slice`: `{"slice_id": "P01", "config_ids": [...], "grid_sha256": "...", "params": [...]}`.
  5. `seed`: `job_id`에서 결정론적으로 파생된 고정 정수(재시도·Spot 중단 복구 시 비트 단위로 동일한 무작위/순환이동 귀무 시퀀스 보장).
  6. `data_contract`: `cutoff_mode`(`TRAIN_ONLY` / `VALIDATION_1TOUCH` / `HOLD_SEALED_1TOUCH`), `max_bar_close_utc`, `holdout_forbidden`, `inputs`(S3 `raw/` 또는 `features/` 경로). 러너는 로드 직후 모든 행의 봉 마감 시각 `<= max_bar_close_utc`를 `assert`하며 위반 시 즉시 중단한다.
  7. `denominator_contribution`: 해당 잡이 전역 분모 `N_total`에 더하는 설정 수(`base_stress` 잡만 양수, 귀무 배치·검증·홀드아웃·ETL 잡은 `0`).
- **멱등성 및 Spot 중단 복구:**
  - 출력 완료 레코드 키: `idempotency_key = results/<sprint_id>/<job_id>/meta.json`. 워커는 시작 전 `HeadObject`로 완료 레코드가 존재하고 `status == "COMPLETED"` 및 `rows_sha256`가 일치하면 **즉시 스킵(재실행 0)**.
  - 작업 선점: S3 조건부 PUT(`If-None-Match: *`)으로 `claims/<sprint_id>/<job_id>.json`(워커 ID, 세대 번호 `lease_gen`, 만료 TTL `max_seconds + 300s`)을 원자적으로 획득한다. Spot 중단으로 TTL이 만료된 경우에만 새 세대 번호로 재선점하며, 구 세대 워커의 뒤늦은 결과 게시는 조건부 쓰기에서 거부한다.
  - 로컬 저장 경계: 서버 측 캐시·임시·로그·병합 결과는 정규 데이터 루트 아래 `trading_data/cache/aws_sprint/g/`로 고정한다(레인 F의 `f/`와 격리). 기존 레인 E 스모크 러너(`runner.py`)의 배치 러너 확장은 미구현·미확인 상태다.

---

## 6. 실행 전 필수 체크리스트 (Go / No-Go 게이트)

1. **[사용자 확인]** AWS Billing 콘솔에서 크레딧 잔액·만료일(12-04 추정 이후 유효성)·적용 서비스 확인 및 Budgets 알림 이메일 등록.
2. **[총괄 확정]** 레인 F와의 공유 예산 배분안(§4-3 안 1 vs 안 2) 및 `N_hist` 역사 중복 대사 확정.
3. **[데이터 게이트]** ① 2026-06-01 봉인 홀드아웃 물리 분리(별도 S3 접두사·IAM 거부 정책) 검증, ② Yahoo 이용권 보류(`RIGHTS_HOLD`) 처리 방침 확인, ③ CBOE 일별 지수 16:00 ET 종가 정합성·DefiLlama/CoinMetrics 일별 커버리지·2017-12/2018-02 현물 7파일 경계 QA 통과.
4. **[사전등록·검토]** 각 가족별 `PREREG_NEWG_*.md` 고정 + 독립 사전검토 통과 + 경로 가드(`research_paths`)·인과성(prefix invariance) 합성 테스트 통과 + 독립 코드검토 통과 + 로컬 1-샤드 실측($0)으로 비용표 재검증.
5. **[하나라도 미충족 시]** AWS 리소스 생성·디스패치 **0건 유지(No-Go)**.
