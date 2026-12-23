# V46 사전등록: CR2 basis·premium 팩터 PIT 검증 (TRAIN 전용)

- 날짜: 2026-12-24. 상태 목표: `TRAIN_ONLY_NOT_G`. 레지스트리 쓰기 없음. F9·스코어러 변경 없음. 커밋 없음.
- 대상: 레지스트리 id 321 (CR2) 의 잔여 팩터 2개, `basis` 와 `premium`. V33 은 funding·drawdown, V41 은 13개 팩터 52셀을 실행했다. `oi_change` 는 이 문서 범위 밖이다.
- 금지: 2023-11-06 이후 데이터·행·월 파일을 요청, 열거, 출력, 로드하지 않는다. 패널 최대 날짜와 입력 최대 날짜를 assert 한다.

## 1. 디스크 점검 결과
- `binance/um_premiumIndexKlines_1m` (1분 데이터) 는 일부 심볼의 2023-05 이후 파일만 있어 2020-01 ~ 2023-10 기간을 덮지 못한다. 따라서 1d 월별 파일을 새로 받는다.
- 현물 일봉: `binance_spot_1d_all` (MANIFEST 462 심볼) 와 `binance_spot_1d_all_ext` 를 합쳐 쓴다. 같은 심볼·월이 두 곳에 있으면 `binance_spot_1d_all` 을 우선한다. 시작 날짜 기준 UTC 00:00 일봉이며 2023-11-05 이후 행은 버린다.
- 패널 237개 심볼 중 17개 (1000BTTCUSDT, 1000FLOKIUSDT, 1000LUNCUSDT, 1000PEPEUSDT, 1000SHIBUSDT, 1000XECUSDT, BIGTIMEUSDT, BLUEBIRDUSDT, BLURUSDT, BSVUSDT, DODOXUSDT, DOTECOUSDT, FOOTBALLUSDT, LUNA2USDT, MEMEUSDT, ORBSUSDT, TOKENUSDT) 는 현물 일봉 MANIFEST 에 없다 (ext 에서도 확인 후 없으면). 이 심볼의 basis 는 NaN 이며 채우지 않는다.

## 2. 다운로드 계획
- URL: `https://data.binance.vision/data/futures/um/monthly/premiumIndexKlines/<SYM>/1d/<SYM>-1d-<YYYY-MM>.zip`, 월은 2020-01 ~ 2023-10 (46개월). 패널 237개 심볼 (v25 `panel.pkl` 의 `C` 열). 2023-11 이후 월은 요청하지 않는다.
- 체크섬: 각 zip 의 `.CHECKSUM` 을 받아 SHA-256 을 대조한다. 불일치는 `CHECKSUM_FAIL` 로 기록하고 사용하지 않는다.
- 저장: `trading_data/external/crypto/binance_um_premium_1d_v46/zip/<SYM>/`, 매니페스트 `MANIFEST.csv` (key, status, http, bytes, sha256, checksum_ok, url), 로그 `download.log`.
- 예의: User-Agent `research-dataset-fetch/1.0`. 요청 간격 0.2초, 단일 스레드, 재시도는 5xx·네트워크 오류에만 최대 3회 백오프. 404 는 `NOT_FOUND` 로 기록하고 계속한다. **403 또는 429 가 나오면 즉시 중단**하고 중단 사실을 보고한다.
- 재시작: 매니페스트에 `OK` 또는 `NOT_FOUND` 로 기록된 키는 다시 받지 않는다.
- 한계: 2023-11-01 ~ 2023-11-05 의 프리미엄 일봉은 데이터가 없다 (해당 월 파일 금지). 따라서 `premium` 과 `basis` 의 신호는 이 5일 동안 NaN 이며, 채우지 않는다.

## 3. 팩터 정의 (CR2 불변)
- `basis` = `-(UM 종가 / 현물 종가 - 1).rolling(7).median()`
- `premium` = `-(프리미엄 지수 1d 종가).rolling(7).median()`
- 두 팩터 모두 `CR2_factors.residual` 로 (vol 21일, liquidity 21일 중앙값) 에 대해 잔차화하고, `CR2_factors.portfolio` 로 롱·중립 포트폴리오를 만든다. rolling 은 pandas 기본 `min_periods` (= 창 길이) 를 쓴다. 가용 마스크는 V41 과 같다.
- 사용 함수: `CR2_factors.residual`, `CR2_factors.portfolio`, `V33_funding2d.simulate`, `stats`, `btc_hold`, `pit_members`, `load`, 상수 (`START`, `H1`, `H2`, `SCEN`).

## 4. 유니버스, 기간, 체결, 비용, 벤치마크 (V41 과 동일)
- PIT 유니버스: 신호일마다 최근 30일 거래대금 중앙값 상위 45개, BTCUSDT 제외, 비암호 제외 규칙 `ROT_orderlevel.why_excluded`. 상폐 코인은 상장 기간 포함.
- 신호 시작 2020-03-01, 체결일 2023-11-05 이하만 사용. H1 = 2020-03-01 ~ 2021-12-31, H2 = 2022-01-01 ~ 2023-11-05.
- 체결: 신호 t 종가 기준, t+1 시가 체결 (1d). 한 날 늦은 체결은 t+2 시가 (2d).
- 비용: 편도 6bp (기본) 와 12bp, 펀딩 항상 포함 (V33 회계, 결측 펀딩은 0).
- 시나리오 4개: (6bp, 1d) 기본, (12bp, 1d), (6bp, 2d), (12bp, 2d) 스트레스.
- 벤치마크: neutral 은 현금 0%, long 은 BTCUSDT 보유 (전체·H1·H2, 같은 체결 지연과 비용을 반영).

## 5. 셀과 Bonferroni 분모
- 셀: 2 팩터 x {2d, 7d} x {long, neutral} = **8 셀**.
- 분모: V41 의 52 셀 + 본 실행 8 셀 = **60**. 셀별 기준 p < 0.05 / 60 = **0.000833** (기본 시나리오 일간 수익 평균 > 0 단측, 정규 근사).

## 6. 판정 규칙 (V41 과 동일, 사전 고정)
- SCREEN: 4개 시나리오 모두에서 H1 과 H2 의 누적 순수익 > 0.
- PASS: SCREEN 이고, 기본 (6bp, 1d) 에서 전체 누적 > 벤치마크 전체, H1·H2 각각 누적 > 같은 반분 벤치마크, 그리고 스트레스 (12bp, 2d) 에서 전체 샤프 > 0.
- BONF: 위 Bonferroni 기준 충족.
- 어떤 셀도 `G` 가 아니다. 레지스트리와 F9 는 건드리지 않는다.

## 7. 무look-ahead (절단) 검사
- 절단 시점 TR = 2022-06-30. 전체 입력과 TR 까지 자른 입력 (UM 패널, 현물 일봉, 프리미엄 일봉) 으로 PIT 멤버, 가용 마스크, 베타, 두 팩터의 잔차 점수, 롱·중립 가중치를 각각 계산한다.
- TR 이전 모든 행이 두 계산에서 정확히 같아야 PASS (NaN 위치 포함).

## 8. 산출물
- 다운로더: `scratchpad/strategy_bt/harness/V46_download_premium.py`
- 러너: `scratchpad/strategy_bt/harness/V46_basis.py`
- 결과 JSON: `trading_data/cache/v46_train/results.json`
- 보고: `docs/research/V46_RESULT.md`
