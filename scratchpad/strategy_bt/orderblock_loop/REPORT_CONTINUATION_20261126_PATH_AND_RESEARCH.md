# 2026-11-26 재개 기록 — 데이터 경로와 후보 연구

## 공식 데이터 경로 후속 — 2026-11-26

- **한국:** 금융위 공지(2026-11-25)는 주식시세·KRX 상장종목정보 등 10개 API의 공공누리 유형을 2026-12-17부터 제4유형에서 제1유형으로 바꾼다고 한다. 아직 시행 전이다. 적용 후에도 KRX 원천권리/제3자 제공 제한, API 키 필요, PIT·상폐 종결대가·과거 전체 커버리지 미입증은 남으므로 현재 한국 후보 0/2 및 데이터 게이트 판정은 그대로다. 시행일 뒤 약관과 데이터 범위를 다시 검토할 구체적 무상 경로가 생겼다.
- **미국:** FINRA OTC Daily List는 2014-11-17 이후 OTC 상장·삭제·파산·분배 등 사건을 제공할 수 있고 API별 Equity 약관은 비상업 개인 내부 사용·파생 및 보존 제한 없음이라고 정한다. 그러나 API credential이 필요하고, 이 데이터는 OTC 이벤트일 뿐 NMS 전체 일봉 가격·종결 회수값을 채우지 않는다. 기존 Yahoo 가격 파일의 권리 및 delisted PIT 완전성이 해결되지 않아 미국 후보 0/2다.
- **코인 오더블록:** Binance USDⓈ-M은 2018년 전에 거래소 선물로 존재하지 않아 2018 구간을 복원할 수 없다. Kraken 고정유니버스 자료는 2018년 7/35, 2022년 23/35이며, Binance 현물에서 두 연도 모두 월별 객체가 있는 자산은 4개뿐이고 2018 데이터엔 긴 공통 gap과 비정상 시간경계가 있다. Gate 현물은 백테스트 목적의 공식 역사자료 안내가 있지만 30자산 동일 코호트·PIT/상폐 처리·지역별 약관이 미해결이고, 사전등록 대체 pair HEAD는 DNS 실패로 객체 존재를 판정하지 못했다. 이에 따라 다른 시장 계약유형으로 결과를 옮기지 않으며, 코인 후보는 0/2다. 세부 근거는 `REPORT_BINANCE_SPOT_2018_2022_LOCAL_QA_20261126.md`, `REPORT_KRAKEN_OHLCVT_USE_AND_COHORT_GATE_20261126.md`, `REPORT_GATEIO_SPOT_2018_BACKTEST_SOURCE_LEAD_20261126.md`에 있다.
- 이 두 단서는 기존 경로 보고서에 공식 문서 출처와 함께 추가했다. 키 발급·계정 생성·외부 문의·API 호출·다운로드는 없었다. 저장소 밖 경로를 사용하지 않았다.
- 저장소 내부 KIS 캐시를 파일명으로 재열거한 결과 92 KR + 92 US CSV 외 별도 계약·동의 파일이 없었다. 가격행은 읽지 않았다. 동일 확인에서 `TRAIN_TRIALS.csv` 메타데이터는 75,914,449 bytes / 12:18:51 KST, `lsof`에 열린 descriptor 없음이었으나 `pgrep` 프로세스 목록을 OS sandbox가 거부했다. 이 자료로 ledger row count나 R40 중복 부재를 확정하지 않았고, R40 실행도 시작하지 않았다. 상세는 R40 정적 게이트 보고서와 주식 재고/권리 보고서에 반영했다.

## 2026-11-26 추가 확인 — KIS 개인 연구 문언

한국투자증권 공식 고객 약관 원문 제5조 제3항은 시세정보를 고객이 직접 개발한 프로그램 등 개인 업무에 한해 이용하고 제3자에게 제공하지 말도록 규정한다. 이는 비공개 로컬 개인 연구가 허용될 가능성을 높이지만, 장기 보관·과거자료 재사용·반복 백테스트에 대한 명시적 저장권 조항으로 확인되지는 않았다. 기존 `kis-cache`는 경로·파일 메타데이터만으로 원천, 취득 당시 약관, 승인, PIT 및 상폐 커버리지가 검증되지 않았다. 그러므로 아직 전략 입력에 사용하지 않으며, 파일 행 열람 전 출처·승인 증거와 보유 범위를 메타데이터 및 로컬 기록으로 대사하는 것이 다음 단계다. 신규 키 신청이나 API 호출은 하지 않았다. 세부 인용과 게이트 판정은 `REPORT_KR_EQUITY_OFFICIAL_PIT_TERMINAL_ROUTE_20261126.md`를 참조한다.

## 결론

데이터 경로 안전장치를 적용·검증했다. 이번 확인에서 신규 백테스트나 장부 기록은 하지 않았다. 현재 증거상 승인 가능한 전략은 코인 오더블록 0/2, 국장 0/2, 미장 0/2다. 전략 성과를 만들기 전에 해결해야 할 데이터·권리 게이트가 남아 있다.

## 경로 강제 및 검증

- 연구 저장소 작업 위치는 `/Users/user/CODE/Coin_Trade/`, 데이터 루트는 `/Users/user/CODE/Coin_Trade/trading_data/`로 고정했다. 이번 작업에서 폐기 데이터 디렉터리에는 접속·조회·복사·쓰기하지 않았다.
- `CODEX.md`, `CLAUDE.md`, `AGENTS.md`, `docs/STORAGE_RULES.md`에 데이터 저장 경계를 고정했다. Git 추적 경로 밖의 무시 파일까지 `rg --hidden --no-ignore`로 확인해 downloader `trading_data/external/crypto/scripts/dl.py`, downloader `trading_data/external/crypto/scripts/misc.py`, 연구 실행 스크립트 `trading_data/cache/orderblock/runs/chain10.sh`의 폐기 경로 사용을 찾아 수정했다. 두 Python 스크립트는 canonical `TRADING_DATA_DIR`가 아니면 데이터 작업 전에 종료하며, `chain10.sh`도 실행 전에 canonical root를 검사한다. 이 세 스크립트는 이번에 실행하지 않았다.
- 경로 기본값을 고친 추적 Python 파일 29개와 무시된 Python 파일 2개, 총 31개를 메모리 내 `ast.parse`로 구문 확인했다(31/31). `chain10.sh`에는 `bash -n`을 적용해 통과했다. `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 지정한 상태에서 `trading_data/` 아래의 숨김·무시 파일까지 포함해 실행 코드 경로 검색을 다시 했고, 폐기 경로 참조는 0건이다.
- 운영 문서 `data_sources/kr_pit/README.md`, `research_dashboard/README.md`, `scratchpad/strategy_bt/orderblock_loop/LOOP.md`, `data_sources/DISCLOSURE_PLAN.md`, 데이터 카탈로그 2개, `data_tick/load.py`의 현재 경로 안내를 canonical 루트로 수정했다.
- 유니버스 CSV의 데이터 행 경로를 수정했다: US 487행, KR 558행, R2 1,045행. 각 파일에서 모든 데이터 행이 canonical 루트를 사용하고 폐기 경로 문자는 0개임을 확인했다. 원래 CRLF 형식은 각 파일의 줄 수와 CRLF 수가 일치해 보존했다. CRLF 인식 설정을 적용한 `git diff --check`를 통과했다.
- 활성 데이터 분할 manifest 19개도 폐기 경로 prefix를 canonical 경로로 바꿨다. 변경 후 활성 `trading_data/cache/orderblock/*.json` 20개를 다시 파싱했고, 경로가 포함된 10,595개 필드 모두 canonical 파일로 해석되며 대상 누락은 0개였다. 활성 manifest에서 구 경로 참조는 0개다. `_moved_from_CODE_20261124/`의 역사 보존용 manifest 사본은 변경하지 않았다. 실행 코드는 활성 canonical manifest 경로를 지정하며 `_moved_from_CODE_20261124/`를 읽는 코드 참조는 찾지 못했다.
- 전체 텍스트 검색에는 금지 경로를 설명하는 정책 문서, 이전 실행 로그·체크섬 및 이동 전 스냅샷의 역사적 경로 문자열이 남아 있다. 이 문자열은 활성 실행 기본값이나 활성 분할 manifest가 아니다. 해당 보존자료는 원본성을 위해 수정하지 않았다. 실제 폐기 디렉터리의 존재 여부·내용은 조회하지 않았다.
- 공용 `TRAIN_TRIALS.csv`는 내용과 행을 읽거나 수정하지 않았다. 파일 메타데이터는 75,858,540 bytes, 2026-11-25 23:11 KST로 확인했다. read-only `lsof` 조회에서 해당 파일을 연 프로세스 항목은 나오지 않았고, 별도 `ps` 검색에서도 `chain10.sh`, `search_crypto`, `search_kr`, `search_us`, `misc.py` 일치 프로세스가 없었다. 이는 해당 시점에 확인한 프로세스/파일 핸들 범위의 증거이며, 모든 프로세스의 부재를 보증하지 않는다. 장부 내용 열람·추가 및 백테스트는 하지 않았다.
- 저장공간은 `/` 기준 58GiB 여유로 관측했다. 이 확인은 현재 리소스 상태만 뜻하며 무거운 실행 승인을 대신하지 않는다.
- 경로 점검 중 내가 실수로 `/tmp/codex-report-check.out`을 생성했다. 사용자 규칙 위반으로 판단해 내가 만든 파일만 즉시 삭제했고, 부재를 확인했다. 이 임시 파일은 폐기 경로에 생성된 것이 아니며 현재 남아 있지 않다. 이후 검증에서는 저장소 밖 임시 파일을 만들지 않는다.

## 시장별 전략 상태 — 기존 TRAIN 기록과 이번 확인 구분

### 코인 오더블록

- 기존 TRAIN 보고서에서 R14 기준은 M2 60.89%, 순 EV −20.88bp, PF 0.826이다. 같은 R14 첫 재방문 체결 엔진을 변형한 R21–R38을 별도 독립 전략으로 세지 않는다.
- R21 사전 BOS 외부 유동성 sweep은 196건, M2 63.27%, EV +50.55bp, PF 1.548, Sharpe 0.875였다. 이 값은 기존 보고서의 TRAIN 관측치다. 200건 선별 표본 기준과 80% M2를 모두 못 넘었으며, 최종 OOS/G 통과가 아니다.
- R23은 R21 거래 귀속 진단으로 롱·숏 및 2020–2023의 그룹 EV가 양수였다고 기록하지만, 그룹 표본이 작고 사후 진단이며 새 전략이 아니다. R24 구조 목표 변경과 R33 지연 sweep도 기존 TRAIN 보고서상 각 선별선을 통과하지 못했다.
- R38은 사전등록 자체가 R14/R37 결과를 본 뒤의 적응형 탐색이라고 명시한다. 앞선 감사 기록은 1h 적격 파일 17/35, 4h 7/35, 공통 30심볼 미달을 보고했다. 이번 경로 수정으로 source hash도 바뀌었으므로 기존 R38 해시·계획 분모를 새로 대사하지 않은 채 실행하지 않는다.
- 독립 조사자가 제안한 `zone 폭 / BOS 시점 4h ATR ≤ 0.35` 필터는 아이디어 수준이다. 이 숫자의 근거와 비용 후 기대수익 개선 가능성을 기존 기록만으로 입증하지 못해 이번에 사전등록·실행하지 않았다. 임계값을 결과에 맞춰 조정하지 않는다.
- Binance Vision의 현재 공식 약관은 개인·비상업·비생산 역사 백테스트를 허용한다고 표시한다. 단, 현재 보유 파일의 취득 시점·원천별 이용권 증거는 별도 문제다. USDⓈ-M은 2018년 자료가 없고, 2018·2022 코호트 및 PIT·상폐 범위가 해결되지 않아 기존 G 전체를 통과했다고 주장할 수 없다.
- 워뇨띠 공개 BitMEX 자료는 이미 canonical 데이터 경로에 있다. 기존 파일 목록에 실행 CSV 4개·wallet CSV·90일 서한과 체크섬이 확인되어 있고, 이전 시험은 1,444,583 execution rows를 사용했다고 기록한다. 이 자료는 공개된 개인 계정 export이지 독립 인증된 투자원장이 아니며, 공개 게시자는 분석·프로그램 제작은 허용하되 2차 제작물·거래봇 유료 판매를 금지했다고 보도됐다.
- 워뇨띠 체결흐름 V1은 이미 사전등록·실행됐다. 2021-03-14~2021-12-31 시험 654건에서 방향 적중 50.76% (Wilson 95% 46.94–54.58%), 비용·펀딩 후 EV −9.20bp, PF 0.787, 1배 복리 −47.46%, 종료시점 MDD 50.46%로 탈락했다. 2배 비용에서 EV −21.20bp, PF 0.579였다. 결과는 공개 계정의 시간별 체결 방향이 다음 시간의 Binance BTCUSDT 움직임을 예측하지 못했다는 증거이며, 워뇨띠의 판단 규칙이나 거래 능력 전체를 반증하지 않는다.
- 공개 BitMEX XBTUSD 1시간봉 기반 포지션 개시 시험은 별도 사전등록만 있고 실행 산출물은 없다. canonical 경로의 시장봉 메타데이터는 주간 JSON 66개이며, 기존 소스 감사는 마지막 주가 2019-06-03이고 2019-06-10·2021-12-27 요청이 404였다고 기록한다. 따라서 2018–2021 전체 XBTUSD 가격경로·펀딩을 요구하는 사전등록을 현재 파일로 실행하면 안 된다.
- 데이터 갭을 메울 잠재 경로로 BitMEX 일별 공개 `trade` 아카이브가 외부 저장소 문서에 언급돼 있다. BitMEX 공개 웹 주소는 현재 서비스 종료 페이지로 리다이렉트된다. 특정 S3 객체를 읽기 전용으로 확인하려 했지만 웹 도구는 바이너리 객체를 열지 못했고, 로컬 `curl -I`는 DNS 해석 실패로 응답을 받지 못했다. 이는 객체가 없다는 증거가 아니다. 전체 일별 객체 범위·크기·연속성·보유 약관·계정 체결과의 일치율은 아직 확인 안 됨이다. 별도 사전등록·coverage 진단 없이 다운로드하거나 성과시험에 사용하지 않는다. 기존 Binance 교차거래소 V1을 반복하지 않는다.

### 국장

- 최신 기록상 승인 후보 0/2다. KIS 자료는 원천권리, 오프라인 역사 백테스트·장기 보존 범위, 조정 기준, PIT, 상폐 최종가치 게이트가 확인되지 않았다. `069500` 자료를 `278530` 사전등록 입력으로 대체하지 않는다.
- 병렬 검토자는 이번 실행 환경에서 Coin_Trade 파일을 읽지 못했다고 보고했다. 그러므로 그 사람의 국장 데이터 결론은 현재 로컬 파일을 직접 대조한 사실이 아니라 이전 보고 요약이다.
- 이번에 원시 주식 가격·장부·사후 cutoff 자료를 열지 않았다. 국장 백테스트 실행 0회다.

### 미장

- 최신 기록상 승인 후보 0/2다. Yahoo 공식 도움말은 역사 가격 CSV 오프라인 다운로드에 Finance Gold가 필요하다고 설명하지만, 현재 보유 패널의 정확한 취득권·자동 수집 허가·재사용 범위를 이 확인만으로 정할 수 없다. Yahoo 자료를 적격 실험 입력으로 취급하지 않는다.
- Nasdaq 공개 역사 가격 페이지 또는 ETF 발행사 페이지는 PIT 유니버스·상폐/최종가치·완전한 조정가격·연구 이용권을 단독으로 증명하지 않는다. CRSP/Sharadar는 공개 문서상 검토할 수 있는 유료 후보지만 구매·계정·문의는 하지 않았다.
- 병렬 검토자는 로컬 파일을 직접 열지 못했다. 이번에 미장 원시 가격·장부·사후 cutoff 자료를 열지 않았고 실행 0회다.

## 이번에 하지 않은 작업

- 새 실험은 시작하지 않았다. `lsof`에서 writer 핸들은 관찰되지 않았지만, 이번 목표에서 먼저 처리할 데이터 권리·시장 coverage 게이트가 열리지 않았고 기존 코드 hash도 바뀌었으므로 기존 등록 실험을 재개하지 않았다.
- OOS/TEST, 2026-06-01 이후 시장 자료, 원시 가격행·틱 데이터는 열지 않았다. 다운로드·계정 생성·유료 조회·주문·배포도 없었다.
- 이번 회차에는 워뇨띠 원시 체결 CSV나 가격 행을 다시 열지 않았다. 워뇨띠의 시험수치는 기존 사전등록 결과보고서 및 canonical 결과 요약에서 확인한 과거 실행 결과다. 새 워뇨띠 백테스트는 0회다.
- 경로 기본값 변경은 해당 코드의 hash를 바꾼다. 이전 prereg/hash에 등록된 시도를 현재 소스로 재개하지 않는다. 신규 실험은 별도 prereg·고정 hash·시도 분모와 데이터 권리/컷오프 게이트가 모두 통과된 뒤 진행한다.
- 기존 Git 미커밋 변경은 여러 건이 있으며 모두 사용자 소유로 취급한다. 이번 단계에서 commit/push 하지 않았다.

## 재개 순서

1. 프로세스 권한이 허용된 read-only 경로로 `TRAIN_TRIALS.csv` writer가 없는지 확인한다. 확인 전 장부를 읽거나 실행하지 않는다.
2. 국장·미장 데이터에 대해 현재 적용되는 개인 오프라인 백테스트 이용권, 취득 provenance, PIT·상폐/기업행위 필드가 함께 증명되는 공식 경로를 먼저 확보한다. 허용된 공개 샘플·가격 정보만 조사하며 구매·계정·계약은 하지 않는다.
3. 코인은 R21의 양의 EV가 고정 미사용 구간에서도 재현 가능한지와 데이터 cohort 적격성을 먼저 분석한다. 기존 R21/R23 결과를 다시 돌리지 않고, 분석으로 도출된 신규 메커니즘만 별도 사전등록한다.
4. 사전등록→합성/미래정보 테스트→독립 레드팀→writer/hash/cutoff/fingerprint 게이트→TRAIN 실행→원인 분석 순으로 진행한다. G 기준은 결과에 맞춰 낮추지 않는다.

## 공식 자료

- Binance Vision Dataset Terms (2026-08-26 개정): https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md
- Yahoo Finance 역사자료 다운로드 도움말: https://help.yahoo.com/kb/account/account-security-sln2311.html
- KIS Developers 공식 약관 검색 경로에서 확인한 문서는 `제휴 이용기관_사용자` 약관이다. 개인 고객의 오프라인 역사자료 보존·재사용을 직접 확정하는 약관으로 취급하지 않았다.

## 2026-11-26 후속: 데이터 경계 및 재집계 분기

- 사용자 지시를 반영해 저장 경계를 `AGENTS.md`, `CLAUDE.md`, `CODEX.md`, `docs/STORAGE_RULES.md`에서 대조했다. 모든 데이터·캐시·로그·임시자료 위치는 `/Users/user/CODE/Coin_Trade/trading_data/`로 고정되어 있고, 모든 실행에 같은 값을 `TRADING_DATA_DIR`로 지정한다. 폐기된 `/Users/user/CODE/trading_data/`는 존재 확인을 포함해 접근 금지로 적혀 있다. 이번 후속 확인에서도 폐기 경로를 조회하지 않았다. `git check-ignore`는 저장소 내부 `trading_data/`가 `/trading_data/` 규칙으로 Git 제외됨을 확인했다.
- 바이낸스 Spot 2018 개별 체결 48개 월 ZIP을 공식 체크섬으로 재검증한 별도 탐색 실행 `20261126-exact-dedup-v1`에서 ETHUSDT 2018-05의 사전 고정된 exact duplicate 49,000행만 제거했다. UTC 분봉 4개 파일의 독립 readback 형식 검사는 통과했지만 기존 Kline 재대사는 BTC/ETH/BNB/LTC 네 종목 모두 필드 불일치로 실패했다. 따라서 새 파일은 탐색 파생자료이며 G 승인이나 전략 백테스트 입력이 아니다. 네 심볼에 한정되고 2018·2022 공통 CRYPTO_35 범위는 4/35에 그쳐 고정 30자산·PIT 요구도 미충족이다. 상세 수치·SHA는 `REPORT_BINANCE_SPOT_2018_2022_LOCAL_QA_20261126.md` 및 `PREREG_SPOT_TRADE_2018_EXACT_DEDUP_BRANCH.md`에 기록했다.
- 탐색 재집계 코드 구문 검사와 해당 단위시험 6/6은 통과했다. `git diff --check`와 갱신 문서 공백/마지막 개행 검사는 통과했다. 해당 통과는 데이터 G나 전략 수익을 검증하지 않는다.
- 국장·미장 로컬 파일 인벤토리는 보유와 설명만 확인했고, 원시 가격 행을 읽지 않았다. Yahoo/Naver 자동 수집·보관권, 고정 PIT 유니버스, 상폐 최종 회수 또는 기업행위 완전성이 증명되지 않아 각각 0/2 후보와 0회 성과 실행 상태를 유지한다. 무료 경로를 더 찾더라도 공개 접근만으로 복제·보관 권리를 추정하지 않는다.
- 독립 감사 하위작업에서 넓은 텍스트 검색이 공유 `TRAIN_TRIALS.csv` 일부 일치 내용을 출력한 사고가 보고됐다. 즉시 검색을 멈췄고 파일은 수정하지 않았다는 보고를 받았다. 이 스레드의 본 에이전트는 공유 장부의 행 내용을 열거나 쓰지 않았다. 향후 검색은 해당 장부를 명시적으로 제외하고, 승인된 metadata-only 확인 외에는 열지 않는다.

### 추가 진행 기록 — 주식 권리와 Binance 주문장 메타데이터 (2026-11-26)

- KRX 홈페이지의 현재 약관은 2026-08-29 시행본이다. 무단 자동수집·복제·배포 및 사전 허락 없는 복사·전송을 금지하며, 별도 마켓데이터 상품 이용에는 별도 약관을 요구한다. Koscom 정책의 개인가입자 자기자산 투자 조항만으로 해당 상폐 시세 화면 데이터의 로컬 장기 보관·가공 권리가 자동 성립한다고 해석하지 않았다. 상세 근거와 게이트는 `REPORT_EQUITY_DATA_RIGHTS_GATE_20261126.md`에 기록했다.
- Binance Vision 공식 약관 v1.0(2026-08-26)은 개인 비생산 역사 백테스트를 비상업 허용 범위로 명시한다. 기존 로컬 `um_bookDepth`는 BTCUSDT·ETHUSDT 2심볼, 월 파일 각 47개(2023-01~2026-11 표기)다. 봉인 cutoff 전 월 파일은 심볼당 41개(2023-01~2026-05)지만 이번에는 파일 메타데이터만 확인했다. 공식 저장소 설명상 이는 mid 기준 퍼센트 대역별 집계 심도/명목가치로, 전체 L2 호가 업데이트가 아니다. 원본 hash·schema·행 연속성·cutoff-safe 내용 검사는 사전등록 및 실행 슬롯 확인 뒤에만 가능하다. 상세는 `REPORT_BINANCE_BOOKDEPTH_LOCAL_METADATA_GATE_20261126.md`에 기록했다.
- Gate 대체 pair archive HEAD는 144건 배치 전체에서 DNS 오류였고, 이번 재확인한 단일 TRX 월 객체도 같은 이름해석 오류였다. 이는 404나 객체 부재가 아니다. archive URL은 고정하고 네트워크 해소 전 성과시험·데이터 대체를 하지 않는다.
- 주식 전략, 주문장 품질 검증, 새 trial 실행, 장부 접근은 하지 않았다. 시장별 G 후보 수는 계속 코인 0/2, KR 0/2, US 0/2다.

### 추가 진행 기록 — R40 실행 게이트와 공식 데이터 경로 재확인 (2026-11-26)

- 고정 R40 사전등록의 실행 직전 조건에는 공유 장부 4,216행 대사, writer 부재, cutoff·hash·30심볼·40GiB 디스크 및 독립 검증이 포함된다. 이번에는 행 내용에 접근하지 않고 파일 metadata만 조회했다: 75,904,618 bytes, 수정시각 2026-11-26 11:12:44 KST. 대상 파일에 대한 `lsof` 출력은 없었고 canonical `.heavy.lock`은 없었다. 이 사실은 전체 시도 행 수 4,216이나 process 전체 부재를 증명하지 않는다. 프로세스 목록 조회는 `sysmon service not found`로 실패했다. 따라서 R40은 실행하지 않았고 장부에 쓰지 않았다.
- KRX Open API 약관은 2025-12-26 시행본으로, 비상업 이용을 허용하지만 API 인증키 신청·발급이 필요하고 1년 만료 및 계약 종료 뒤 제공정보 이용 금지를 둔다. KRX 데이터 수신 안내는 개인투자자의 단순 참고를 넘는 시세 이용에 별도 계약이 필요하다고 말한다. 현 지시의 무키·무계약 경계를 넘지 않고 경로를 닫았다. 세부 권리 분석은 `REPORT_EQUITY_DATA_RIGHTS_GATE_20261126.md` 참조.
- 미국 주식은 SEC EDGAR가 무인증 제출/XBRL 정보를 제공할 뿐 OHLCV/상폐 대가를 제공하지 않고, Alpha Vantage 무료 전체 일봉은 API 키·유료 tier가 필요하며, SimFin free는 가입과 5년 chart history에 제한된다. CRSP·NYSE TAQ는 유료다. 상세한 1차 출처와 미충족 조건은 `REPORT_US_PIT_FREE_DATA_ROUTE_AUDIT_20261126.md`에 반영돼 있다. 해당 근거는 미국 G 후보를 열지 못하며 현재 0/2를 유지한다.

### Binance Futures 2018 구간: 상품 출시일로 확인된 구조적 불가

Binance 공식 공지는 Binance Futures 정식 개시를 `2019-09-13 04:00 UTC`로 명시한다. 따라서 현재 Binance USDⓈ-M 상품을 대상으로 하는 오더블록 전략에는 2018년 같은 상품의 실제 체결·호가·funding 시계열이 존재할 수 없다. 공식 Binance Vision 저장소가 Spot과 USD-M Futures 자료를 별도 유형으로 구분하고 futures kline이 `/fapi/v1/klines` 원천이라고 설명하는 점도 Spot을 USD-M Futures 원본으로 취급할 수 없음을 확인시킨다. [Binance Futures 출시 공지](https://www.binance.com/en/support/announcement/detail/360033314152), [Binance 공식 공개자료 명세](https://github.com/binance/binance-public-data#readme).

공식 Binance Vision 약관은 순수 개인·비생산 목적의 역사적 알고리즘 백테스트를 허용하고 자료 접근을 무료라고 적는다. 동시에 정확성·완전성을 보증하지 않는다. 따라서 Binance 자료의 재사용권 문제와 2018 USD-M 데이터 부재는 별개다. [Vision Dataset Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md).

이번 실행 환경에서 같은 공식 S3 객체 목록을 shell Python으로 직접 조회하려 했으나 DNS 해석 오류로 실패했고, 로컬 파일이나 외부 경로는 만들지 않았다. 기존 공식 S3 목록 대사 결과는 Spot 기준 CRYPTO_35 중 2018·2022 전월 공통 4/35다. 다음 탐색은 2018년에 실제 거래됐고 개인 역사 백테스트 이용권과 2022년 동일 코호트 자료를 제공하는 **다른 현물/파생 venue** 후보를 공식 문서·공개 메타데이터로 좁히는 것이다. 그 자료가 없으면 Binance USD-M을 2018에 소급 적용하지 않고 G를 닫아 둔다.

### 대체 venue 공개 lead: Bybit

Bybit의 공식 안내는 공개 과거 CSV에 K-line·체결·funding·orderbook 자료가 있으며 전략 backtest에 쓸 수 있다고 설명한다. 공식 `public.bybit.com` 인덱스의 `/trading/BTCUSD/` 파일 목록은 2019-10-01부터 시작하고, `/trading/BTCUSDT/`는 2020-03-25부터 시작한다. 공개 인덱스에서 확인한 이 두 계약 경로로는 2018 검증을 채울 수 없다. Bybit API의 과거 Kline 문서는 조회 파라미터와 페이지당 상한만 설명하고, 계약별 전체 보유 시작일이나 2018 자료 보존을 보증하지 않는다. [Bybit 과거 공개 시장자료 안내](https://www.bybit.com/en/learn/bybit-guide/how-to-create-a-bybit-api-key), [공식 BTCUSD 파일 목록](https://public.bybit.com/trading/BTCUSD/), [공식 BTCUSDT 파일 목록](https://public.bybit.com/trading/BTCUSDT/), [Bybit Kline API 문서](https://bybit-exchange.github.io/docs/v5/market/kline).

이번 확인은 웹에서 공식 디렉터리 이름만 열어 본 메타데이터 검토다. 압축 가격 파일은 받지 않았고, 계정·API 키·API 호출도 하지 않았다. Bybit 안내의 backtest 가능 문구는 개별 파일의 장기 로컬 보관·파생물 이용 권리를 모두 확정하지 않으므로, 약관 조항 및 2018·2022 동일 종목군/완전성을 더 확인하기 전까지 이 경로는 `lead` 상태다.

### 대체 venue 공개 lead: Deribit

Deribit의 기관용 설정 안내는 거래소 출시 시점인 2016년부터의 과거 거래·상품 정보를 전용 history API로 제공한다고 설명한다. Deribit의 현행 거래소 가입 약관은 market/derived data를 개인용으로 제한하고 비개인 이용에는 사전 서면 승인을 요구한다. Deribit은 2018-08-14에 자체 perpetual 상품을 베타로 출시했다. 따라서 공개된 개인 연구 경로가 될 가능성은 있으나, 이 자료만으로 2018년 고정 30자산의 동시 거래·가격·funding 커버리지는 증명되지 않는다. 2018 출시 공지는 단수의 Perpetual 제품을 설명하며 Bitcoin을 예로 든다. 30개 코호트가 확인되지 않은 상태에서 이를 G 적격으로 세지 않는다. [Deribit 과거 데이터 API 안내](https://static.deribit.com/files/DeribitInstitutionalSetupGuide.pdf), [현행 Deribit market data 개인 이용 조항](https://support.deribit.com/hc/en-us/articles/25944532191645-Deribit-Exchange-Membership-Terms-Deribit-FZE), [Deribit Perpetual 출시 공지](https://insights.deribit.com/exchange-updates/introducing-the-deribit-perpetual/).

이번 확인은 공식 문서만 검토했다. history API 호출, 계정 생성 및 데이터 파일 다운로드를 하지 않았다. 다음 단계에서 이 경로를 계속 볼 경우 2018·2022의 동일한 고정 심볼군, 종목별 funding/체결 연속성, 저장·가공 권한을 먼저 확인한다.

### 다음 진행 체크포인트

1. 2018/2022 고정 30자산과 OHLCV/펀딩 권리를 함께 입증하는 무상 공식 자료가 발견되기 전에는 R12 및 새 전략 백테스트를 시작하지 않는다. Binance USD-M은 2019년 출시이며, 확인한 Bybit public trade archive도 BTCUSD는 2019-10, BTCUSDT는 2020-03에서 시작한다. Deribit의 개인 연구 이용 가능성은 문서상 lead지만 30자산 동시 커버리지 미입증이다. 대체 venue가 같은 G를 충족하는지 조사한다. 4개 Spot 재집계 결과를 선물·PIT 코호트 대신 쓰지 않는다.
2. 이미 보유한 KR/US 자료에서 계약·허가 증거가 실제로 발견되는지 문서·메타데이터만 더 확인한다. 증거가 없으면 보고서에 미확인으로 남긴다.
3. 신규 데이터·전략 실행 전에는 사전등록, 데이터 cutoff·fingerprint, writer 부재, 독립 재구현 및 비용·지연·귀무 비교를 다시 확인한다. 모든 후보 수는 현재 코인 0/2, KR 0/2, US 0/2로 유지한다.

### 추가 진행 기록 — 공식 데이터 경로 재평가 (2026-11-26)

- `AGENTS.md`, `CLAUDE.md`, `CODEX.md`, `docs/STORAGE_RULES.md`의 저장 경계와 실행 전 확인 규칙을 다시 대조했다. 폐기 데이터 경로를 읽거나 존재 확인하지 않았다.
- [Kraken 후속 보고서](REPORT_KRAKEN_OHLCVT_USE_AND_COHORT_GATE_20261126.md)에 Bitfinex와 OKX의 공식 문서 결과를 기록했다. Bitfinex는 공개 역사 candle API 문서가 있지만 API 약관 본문을 추출하지 못해 이용권을 확인하지 못했다. OKX 다운로드 보관소 캔들은 2023-07 이후, funding은 2022-03 이후, 체결자료는 2021-09 이후라 기존 2018/2022 코호트를 대신할 수 없다. OKX API 약관은 개인·비상업 내부 market-data 이용을 허용하는 문구가 있으나, 자산별 최초일·PIT·연속성은 문서만으로 확인되지 않는다.
- 외부 API 호출 제한을 유지했다. API 호출·계정·키 생성·데이터 다운로드·백테스트·공유 장부 열람 및 쓰기는 하지 않았다.
- 검증 결과: 저장 규칙 문서의 `git diff --check` 통과, 갱신한 Kraken 및 continuation 보고서의 줄 끝 공백 0건. 전략 후보는 코인 0/2, KR 0/2, US 0/2다.
- 다음 단계는 공식 자료에서 다른 거래소의 2018/2022 동일 상품 코호트와 데이터 사용권을 문서 근거로 확인하고, 그와 병행해 이미 보유한 KR/US 데이터의 권리·PIT 증거를 확인하는 것이다. 문서만으로 판단할 수 없는 API 범위는 호출 없이 미확인으로 남기며 기준을 낮추지 않는다.

### 추가 진행 기록 — 기존 주식 파일 manifest 대사 (2026-11-26)

- 저장소 내부 equities 폴더의 파일명과 `trading_data/external/equities/MANIFEST.csv`에서 KR·US 관련 네 행의 메타데이터만 확인했다. parquet 가격 행은 읽지 않았다. 폴더 안에는 가격·상장목록 파일만 있었고, 파일명 기준 라이선스·계약·허가 문서는 없었다. 이는 해당 폴더 범위에서만 확인한 결과다.
- manifest는 Yahoo 미국 일봉을 1962-01-02~2026-11-19, 한국 현재·상폐 일봉을 각각 2007-06-05~2026-11-20 및 1996-01-30~2026-11-19로 기재한다. 전체 파일의 기록 종료일이 데이터 봉인 기준 2026-06-01 뒤다. 앞으로 승인된 입력으로 검토할 때도 데이터 로더가 파일 전체를 먼저 읽지 않고 2026-06-01 이전만 선택하도록 별도 검증해야 한다.
- 구체 수치·해시·범위·권리 한계는 [주식 로컬 인벤토리 보고서](REPORT_EQUITY_LOCAL_INVENTORY_LICENSE_GATE_20261126.md)에 기록했다. 가격 무결성을 위한 parquet 재해시, 데이터 적법성 판정, 백테스트는 하지 않았다. 후보는 여전히 코인 0/2, KR 0/2, US 0/2다.
- Gate의 공식 archive 발표가 퀀트 백테스트 목적의 역사 데이터 제공을 명시하고 2018-01 `ADA_BTC` spot 체결 URL을 예로 든 사실을 확인했다. 이를 Gate 현물 별도 경로 lead로 [Gate Spot 보고서](REPORT_GATEIO_SPOT_2018_BACKTEST_SOURCE_LEAD_20261126.md)에 기록했다. 실제 파일 목록·동일 30자산 2018/2022·PIT·로컬 보관 권리는 미검증 상태라 API/HTTP 요청, 다운로드, 테스트는 하지 않았고 데이터 게이트는 닫혀 있다.
- 이후 Gate 공식 archive의 ADA_BTC 4h 2018/2022 24개 월 객체를 사전등록 후 HEAD 확인해 24/24 HTTP 200을 받았다. 별도 사전등록에서 36개 압축 파일(24 candle+12 trade; 합계 1,668,678 bytes)을 canonical `trading_data/external/crypto/gate/spot_ada_btc_4h_2018_2022_qa/`에 저장하고 SHA-256/source manifest와 QA JSON을 기록했다. 2022는 2,190/2,190 4h 슬롯, 2018은 2,114/2,190이며 76 결손 슬롯 모두 공식 체결 archive에서 해당 구간 체결 0건이었다. ADA_BTC 1개 pair QA만 통과했으며 30개 PIT 코호트/G는 미통과이고 전략 성과시험은 없다.

### 추가 진행 기록 — 공공데이터포털 주식시세 API 검토 (2026-11-26)

- 공식 금융위원회_주식시세정보 카탈로그에서 일별 갱신 주식 시세 API와 OHLCV 필드를 확인했다. 이용허락은 공공누리 제4유형(출처표시·상업적 이용금지·변경금지)이며 제3자 무단 제공·재배포를 금지한다고 적혀 있다.
- 카탈로그 설명만으로 상폐 후 정산가격, 상장폐지 종목 전체의 과거 가격, PIT 전체 유니버스 완전성 및 백테스트용 파생자료 생성권은 확인되지 않았다. API 호출·키 신청을 하지 않았다. 근거와 경계는 [주식 데이터 권리 보고서](REPORT_EQUITY_DATA_RIGHTS_GATE_20261126.md)에 기록했다.
- 후보 수는 코인 0/2, KR 0/2, US 0/2로 유지한다. 접근 가능한 시세가 일부 있다는 사실은 G 통과 증거가 아니다.
- 실행 경로 정책은 `AGENTS.md`, `CODEX.md`, `CLAUDE.md`, `docs/STORAGE_RULES.md`에서 확인했다. 저장소 코드·설정 검사에서 폐기 데이터 루트 참조 0건, 해당 문서·보고서의 `git diff --check` 오류 0건이었다. 폐기 경로를 조회하지 않았다.
- 다음 작업은 Gate Spot에 대해 결과 무관한 기준일 유니버스 및 해당 자산의 상장/상폐·2022 생존·거래종료 처리를 정의할 수 있는 공식 PIT 근거를 찾는 것이다. 확인 전 30자산 cohort를 임의 선택하거나 추가 매수·백테스트하지 않는다.
- CMC의 2018-01-01 화면 순서 첫 30자산과 사전 고정된 Gate spot pair crosswalk에 대해 2018/2022 모든 월 객체 720개를 HTTP HEAD로 대사했다. 2018은 19/30 pair만 12개월 모두 존재, 2022는 23/30이었다. matrix·집계는 canonical 데이터 폴더의 `CMC201801_TOP30_MONTH_MATRIX.csv` 및 `CMC201801_TOP30_MATRIX_SUMMARY.json`에 저장했고, pair crosswalk 기준 30자산 G 증거는 실패로 판정했다. 다만 404에는 매핑 오류 가능성이 있어 Gate 공식 symbol/listing history를 가격성과와 독립적으로 확인한 뒤에만 새 crosswalk을 사전등록한다. 이 후보는 Gate Spot report에 기록했다.

### 추가 진행 기록 — KR 약관과 US 공식 대체경로 재대사 (2026-11-26)

- KRX 홈페이지 2026-08-29 시행 약관을 다시 대조했다. 제10조 제2항은 자동화 수단에 의한 무단 수집·복제·배포를 금지하고, 제12조 제2항은 거래소의 사전 허락 없는 정보 복사·복제·배포·전송을 금지한다. 익명 화면 열람이나 다운로드 UI는 개인 로컬 백테스트의 복사·가공 권한을 자동 부여하지 않는다. 기존 KRX 권리 보고서에 해당 문구가 반영돼 있으며 KRX 화면 수집·다운로드는 하지 않았다.
- 미국 SEC의 공식 Exchange Delistings 안내는 2006-04-24 이후 Form 25-NSE를 통한 거래소 상폐 신고를 찾는 경로를 제공한다. 이는 이벤트 공지이며 가격·상폐 뒤 최종 회수액을 제공하지 않는다.
- CRSP10 공식 안내서는 현·비활성 증권의 10년 월간 가격, 이름 이력, 분배 및 상폐 정보를 설명하지만, 전략 입력으로 필요한 일별 OHLCV가 아니고 CRSP 구독 제품이다. NYSE Daily TAQ는 1993년 이후 CTA/UTP 종목 거래·호가 이력을 제공하나 구매 경로이며 종결 대가까지 보장하지 않는다.
- US 공식 대체 경로 상세는 [미국 PIT 무료 경로 감사](REPORT_US_PIT_FREE_DATA_ROUTE_AUDIT_20261126.md)에 기록했다. 고정 게이트와 무료·무계정 요구를 충족하는 후보는 확인되지 않아 US 0/2다. 시장 전체 상태는 코인 0/2, KR 0/2, US 0/2이며 전략 성과시험은 실행하지 않았다.
- 다음 실질 단계는 세 시장 각각에서 기존 보유 데이터의 명시적 이용권 증거가 있는지 안전한 메타데이터로 확인하고, 있다면 봉인 cutoff·PIT·무결성 게이트를 통과하는 입력만 별도 사전등록에 연결하는 것이다. 권리가 없거나 완전성 미입증이면 사용자 승인 없는 구매·신청·문의·우회 없이 후보를 승인하지 않는다.
- KIS는 조건부 KR 경로로 확인했다. 공식 기간별 시세 endpoint는 OHLCV와 날짜 범위 조회를 제공하지만 호출당 최대 100건이고 계좌 신청·App Key·App Secret이 필요하다. 상폐 커버리지·PIT 완전성·로컬 보관/가공 권리는 미확인이다. 기존 승인 문서가 확인되지 않는 한 키 신청이나 호출을 하지 않는다. 근거는 [KR 공식 경로 보고서](REPORT_KR_EQUITY_OFFICIAL_PIT_TERMINAL_ROUTE_20261126.md)와 [권리 게이트 보고서](REPORT_EQUITY_DATA_RIGHTS_GATE_20261126.md)에 있다.
- Gate의 최신 공개 자료를 교차 확인한 결과, Historical Quotation은 퀀트 백테스트 목적을 명시하지만 일반 User Agreement와 EU User Agreement의 IP/파생 이용 문구 및 지역별 서비스 제한을 대조해야 한다. 일반 약관은 South Korea를 서비스 제한 지역에 열거하고, EU 약관은 수정·파생 이용을 허용하지 않는다고 적는다. 어느 약관이 이 사용자와 공개 아카이브에 적용되는지는 확인하지 못했다. Gate는 데이터 경로 lead로만 두고 추가 수집·전략 입력 확장은 권리 적용 범위가 확인될 때까지 멈춘다. 근거: [Gate Spot 보고서](REPORT_GATEIO_SPOT_2018_BACKTEST_SOURCE_LEAD_20261126.md).

### 추가 진행 기록 — 모든 에이전트 실행 주체의 저장 경계 강화 (2026-11-26)

- 사용자가 연구·데이터 생성 위치를 Coin_Trade 저장소 내부로 한정하고 이를 Codex·Claude 및 다른 실행 주체 지침에 고정하라고 지시했다. `AGENTS.md`, `CODEX.md`, `CLAUDE.md`, `docs/STORAGE_RULES.md`에 위임·병렬 에이전트, 셸/Python/노트북, 브라우저 다운로드, 라이브러리 캐시·임시파일도 같은 저장 경계를 적용하고 저장소 밖 기본 경로를 보장하는 도구는 실행 중단하도록 명시했다.
- 네 지침 파일에 대한 `git diff --check` 통과. `rg` 확인에서 주체별 적용 및 외부 경로 fail-closed 문구를 네 파일 모두에서 확인했다. 폐기 데이터 경로는 조회하지 않았다.
- 공유 `TRAIN_TRIALS.csv`는 행을 읽지 않았다. 메타데이터는 75,914,449 bytes, 수정 시각 2026-11-26 12:18:51 KST로 관찰됐다. `lsof`는 열린 파일 descriptor를 출력하지 않았지만, 프로세스 목록 접근은 이 환경에서 허용되지 않았으므로 writer 부재를 확정하지 않는다. 장부 행 수·중복·R40 상태는 이 확인으로 판정하지 않는다.
- 이번 단계에서 데이터·장부·전략 코드는 실행하거나 수정하지 않았다. 후보는 코인 0/2, KR 0/2, US 0/2다. 다음 단계는 저장 경계 안에서 공식 데이터 경로 및 권리·고정 코호트 증거를 더 확인하고, 조건을 충족한 입력이 생길 때만 별도 사전등록과 writer 부재 검증을 거쳐 진행한다.

### 추가 진행 기록 — 데이터 경로 규칙 재강화 및 후보 원천 추가 감사 (2026-11-26)

- 사용자는 모든 연구 코드·데이터·캐시·임시파일을 Coin_Trade 저장소 내부에만 생성하고 이 규칙을 Codex·Claude·에이전트 지침에 고정하라고 다시 명시했다. `AGENTS.md`, `CODEX.md`, `CLAUDE.md`, `docs/STORAGE_RULES.md`에 위반 주체 조사는 허용된 저장소 내부 기록만 사용하고, 기록이 없으면 식별 불가로 보고하며, 폐기 경로를 확인하지 않는다는 규칙을 추가했다. 저장소 전체 검색에서 `TRAIN_TRIALS.csv` 행이 노출되지 않도록 검색 범위를 제한하는 규칙도 추가했다.
- 위 네 지침 파일의 `git diff --check`는 통과했다. 폐기 경로는 조회하지 않았다. 외부 경로에 실제 파일이 존재하는지 또는 누가 만들었는지는 이 규칙상 조사하지 않았고, 저장소 내부의 확정된 작성자 기록도 현재 확인하지 않았다.
- 독립 원천 검토에서 Kraken 공식 OHLCVT 아카이브는 pair별 최초 거래부터 CSV와 체크섬을 제공하지만 거래가 없던 구간의 캔들은 포함하지 않는다고 확인했다. 기존 proxy 감사는 2018 7/35, 2022 23/35 pair만 보였고, 고정 CMC 30 종목 완전성 및 bulk 보관·연구 권리는 미입증이다. KuCoin 공식 캔들 API는 호출당 최대 1,500개와 불완전 자료 가능성을 안내하지만 PIT 상장목록/전체 archive를 제공한다고 확인되지 않았고, 이용약관은 서면허가 없는 체계적 수집·데이터베이스 구축을 제한한다. [Kraken 아카이브 설명](https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-volume-trades-data), [KuCoin 캔들 API](https://www.kucoin.com/docs-new/rest/spot-trading/market-data/get-klines), [KuCoin 이용약관](https://www.kucoin.com/legal/terms-of-use)
- US 공개 S&P 500 PIT 후보 저장소는 무상으로 보이는 일별 구성종목·가격을 주장하지만, S&P 500 한정이고 README가 Yahoo/Tiingo/WIKI/CRSP/archive 혼합 출처를 적는다. 저장소 LICENSE 및 원자료 재사용 권리를 증명하지 못했으므로 입력으로 승인하지 않는다. MarketParquet은 전체 active/delisted 범위가 유료 플랜/계정에 묶여 있고 무료 범위는 최근 1년에 한정되어 현 무상·무계정 요건을 충족하지 않는다. [공개 저장소](https://github.com/Johnbrick123/sp500-data), [MarketParquet 요금 안내](https://marketparquet.com/pricing)
- 새 원천 검토로 연구 데이터 파일을 내려받거나 API를 호출하지 않았다. 가격 행·장부 행·2026-06-01 이후 가격을 열지 않았고, 새 백테스트·테스트·사전등록·장부 기록도 실행하지 않았다. 후보 수는 코인 0/2, KR 0/2, US 0/2이며 세 시장의 G 기준을 통과한 전략은 아직 없다.
- 추가 공식 venue 검토에서 Bybit는 2018-12-01에 플랫폼을 시작해 전체 2018년 봉 자료를 제공할 수 없고, 공식 공개 CSV 페이지는 심볼별 시작일·고정 30자산 coverage를 공개 텍스트에서 확인할 수 없었다. OKX는 개인의 전략 개발을 포함한 사적 이용권을 명시하지만 OHLC 다운로드 범위가 2023-07부터여서 2018/2022 고정 검증기간에 맞지 않는다. 자세한 공식 근거 및 잔여 게이트는 [Bybit·OKX 과거자료 범위 보고서](REPORT_CRYPTO_BYBIT_OKX_HISTORY_SCOPE_20261126.md)에 기록했다.
- **미국 공개 자료 추가 대조:** SEC Form 25·FINRA/Nasdaq Daily List는 이벤트·종목 이력 보조자료이지 전체 OHLCV+상폐 회수 패널이 아니다. CRSP는 넓은 active/delisted 범위지만 유료 구독이고 일부 delisting return 결측이 문서화돼 있다. Kenneth French Data Library는 종목별 OHLCV가 아닌 포트폴리오 집계 수익이다. 공개 Zenodo 자료는 CC BY 4.0이지만 지정 S&P 20종목+VIX 범위로 PIT/상폐 요건이 부족하다. 미국 대체 후보는 여전히 0/2이며, 세부 1차 링크는 [미국 PIT 자료원 감사](REPORT_US_PIT_FREE_DATA_ROUTE_AUDIT_20261126.md)에 이어 기록한다.
- **Crypto 자료원 추가 대조:** Bitget 공식 Download Center는 자료 대부분이 2018-01-01부터라고 표시하지만 고정 30 spot market의 정확한 커버리지·상폐 보존·2022 동일 cohort는 공개되지 않았다. Bitget 약관에는 사적/내부 사용 license와 함께 자료 복제·저장 제한, 자동 수집 제한, 약관에 따른 지식재산권의 자동 양도 조항이 있어 data-center 다운로드와 개인 전략 산출물에 적용되는 범위가 해소되지 않았다. USDT-M futures는 2019년에 출시돼 2018 전기간을 충족하지 못한다. Bitfinex의 public candles/`FIRST_TRADE` 문서도 과거 delisted universe 및 보관권 증거를 제공하지 않는다. 근거와 차단조건은 [Bitget·Bitfinex 공식 게이트](REPORT_CRYPTO_BITGET_BITFINEX_PUBLIC_GATE_20261126.md)에 기록했다. 계정 생성·API 호출·다운로드는 하지 않았다.
- **Crypto venue 대조 2차:** Deribit은 2016년 이후 historical trades/instrument info와 personal-use market-data terms가 문서화돼 있어 가장 가까운 합법 공개 경로지만, 2018년 perpetual 출시는 BTC로 시작하고 현행 약관은 자동/체계적 데이터 수집을 별도 제한한다. HTX perpetual은 2020년에 시작했고, Bitstamp perpetual은 2026년이라 2018/2022 파생 cohort 대체물이 아니다. 상세 날짜·API 범위·권리 위험은 [HTX·Deribit·Bitstamp 게이트](REPORT_CRYPTO_HTX_DERIBIT_BITSTAMP_GATE_20261126.md)에 기록했다. 30자산 고정 cohort와 실행 상품을 소급 변경하지 않는다.
- **KR 자료원 추가 대조:** 금융위 주식발행정보는 KSD 기반 상장/상폐·발행 이벤트 보조자료일 뿐 OHLCV나 상폐 종결가를 제공하지 않는다. 금융위 주식시세정보와 KRX상장종목정보의 포털 이용유형은 2026-12-17에 제4유형에서 제1유형으로 변경 예정이지만, 현재 설명상 KRX 원천 권리 및 무단 제3자 제공/재배포 제한과 상충 여부가 남는다. 그 변경은 과거 상폐 시계열·장기 보관·별도 KRX 계약까지 풀어준다고 입증되지 않았다. [한국 공식 경로/권리 게이트](REPORT_EQUITY_DATA_RIGHTS_GATE_20261126.md)에 다음 확인시점을 기록한다.

### 다음 실행 순서와 중지 조건

1. **Crypto:** 계속해서 공식 exchange archive 중 공개 문서만으로 2018/2022 고정 코호트·delisted retention·개인 보관권이 입증되는 경로를 찾는다. Bitget은 공개 UI의 file dates, 가격/login 조건, delisted pair 보유 범위가 해결되기 전까지 DATA_BLOCKED다. 이용약관의 User-created IP assignment 불확실성도 해결되지 않았다. 2018부터 존재하지 않은 거래소 파생상품으로 원 코호트를 소급 대체하지 않는다.
2. **KR:** 2026-12-17 이후 금융위 두 API의 업데이트된 라이선스·메타데이터·원천 KRX 안내를 다시 공식 자료로 비교한다. Type 1이 적용돼도 전체 historical delisted OHLCV, 상폐 최종 대가, PIT membership, 대량 로컬 보관권이 입증되지 않으면 입력은 DATA_BLOCKED로 둔다.
3. **US:** 이미 검토한 무료 SEC/FINRA/Nasdaq/French/Zenodo 경로는 가격·PIT·상폐 대가가 각각 분리되거나 범위가 좁다. 새로 발견되는 경로도 원자료 권리, symbol reuse, as-of membership, terminal proceeds, 2018/2022·cutoff coverage를 모두 동시에 입증하기 전에는 입력으로 승격하지 않는다.
4. **전략 실험:** 어떠한 시장이든 데이터 적격성·고정 cohort·cutoff-safe 완전성, 사전등록 해시, 공유 ledger 분모/중복 및 writer 부재를 확인한 뒤에만 기존 R40 또는 새 preregistered hypothesis를 평가한다. 통계·데이터 gate 미충족 상태에서 backtest나 파라미터 최적화를 실행해 G 후보로 세지 않는다.

현재 최종 G 후보 수는 Crypto 0/2, KR 0/2, US 0/2다. 위 순서는 목표를 줄이는 기준이 아니라 다음 실질 증거를 여는 우선순위이며, 중간 결과로 성공 선언하지 않는다.

### 추가 진행 기록 — Gate 공식 pair identity 교차대사 착수 (2026-11-26)

- 기존 30자산 고정 membership과 이미 수행된 BTC-quote 720-object 결과는 보존했다. 새 외부 검증 전 `PREREG_GATE_OFFICIAL_PAIR_IDENTITY_AUDIT_20261126.md`를 추가해 가격·수익·archive 객체를 보지 않는 공식 공지 기반 pair-name 대사만 등록했다.
- 공식 Gate 공지 검색에서 2017-10 BTC/ETH/LTC/BCC/ZEC/DASH/QTUM 및 ETC의 USDT 시장, 2018-02 XLM_USDT/BTC/ETH 개장, 2018-04 XVG·NANO 각각 USDT/BTC pair 증거를 확인했다. BCC는 CMC의 BitConnect와 Gate 공지의 BCC 사이 자산 동일성이 확인되지 않아 모호로 남겼다. Gate API 문서의 현재 spot pair 목록에 sell_start/buy_start timestamp 필드가 있는 것도 확인했지만 endpoint는 호출하지 않았다.
- 상세와 한계는 [Gate 공식 pair 감사](REPORT_GATE_OFFICIAL_PAIR_IDENTITY_AUDIT_20261126.md)에 기록했다. 기존 crosswalk을 고치거나 새 pair HEAD, 다운로드, 장부·가격행 열람은 하지 않았다. 전수 30자산 대사는 아직 진행 중이며 결과는 Gate 30자산/2018·2022 동일 cohort G를 입증하지 않는다. 후보 수는 코인 0/2, KR 0/2, US 0/2다.
- 추가 Gate 공식 2017-12-27 공지에서 Gate의 당시 `BCC` 표기가 Bitcoin Cash(BCH)를 가리킨다는 근거를 확인했다. 기존 CMC 30위 BitConnect와 다른 자산이므로 BTC-pair matrix의 `BCC_BTC`는 코인 단위 증거로 무효다. 원래 30자산 집합은 그대로 유지하며 Bitcoin Cash를 대체 편입하지 않는다. 2017-12 BTS 공지와 2017-10 USDT pair 공지도 대체 quote 존재 가능성을 보였지만, 새 pair coverage 재조회는 아직 하지 않았다. 상세는 Gate pair 감사 보고서에 기록했다.
- 공식 공지 추가 대사 결과, 현재 확인된 30개 중 9개는 2018-01-01 이전 Gate spot pair 공지 근거, 6개는 이후 pair 근거, 1개는 BCC identity 불일치, 14개는 이번 검색 범위에서 미확인이다. 이는 미확인 pair의 부재 증명이 아니다. Gate 공식 crosswalk은 아직 완성되지 않았고 기존 BTC-only 720 HEAD 결과를 asset coverage 증거로 사용할 수 없다. 상세 자산별 표 및 공식 링크는 Gate pair 감사 보고서에 추가했다. Gate search snippets의 일부 무관한 현재 가격 숫자는 사용하지 않았다.
- 후속 공식 공지에서 XEM/USDT·XEM/ETH(2020–21), ICX_USDT·ICX_ETH(2021), BTG_USDT spot(2025 상폐 공지) pair 증거를 추가했다. 앞의 상태 분포는 9 pre-snapshot, 9 post-snapshot, 1 identity conflict(BCC/BitConnect), 1 pair-direction unverified(USDT), 10 unverified로 갱신한다.
- 별도 제품 적합성도 확인했다. Gate 2018-12 perpetual FAQ는 EOS_BTC perpetual을 당시 미개설로 표시하고, Gate XMR/XLM perpetual listing은 2019-01-17이다. spot pair와 archive로는 funding을 갖는 perpetual 결과를 대신할 수 없다. 기존 30 고정 코호트의 funding·동일기간 G 데이터는 계속 미입증이다. 이번 확인으로 새 spot/perp 자료 다운로드, API 호출, 가격행·장부 열람은 하지 않았다.
- 동일 보정을 Gate의 원 source-lead 보고서에도 기록했다. 원래 720 HEAD 통계는 고정 URL 문자열 수치로 유지하면서 `BCC_BTC`의 CMC BitConnect 자산 오매핑과 `USDT_BTC` 방향 미입증을 분리했다. 이전 19/30·23/30은 자산 coverage 증거가 아니며, 그 보고서에도 Gate spot과 perpetual/funding의 제품 차이를 명시했다.

### 추가 진행 기록 — 공식 perpetual venue 2018 범위 스크리닝 (2026-11-26)

- BitMEX 공식 자료는 XBTUSD의 2016년 출시, ETHUSD의 2018-08-03 출시를 확인한다. OKX는 BTC perpetual을 2018-12에 출시하고 ETH를 같은 달 말 추가했으며, 현재 공식 역사자료 내려받기 페이지의 funding 범위는 2022-03부터다. Bybit는 2018-03에 플랫폼을 출시하고 2021-07에 spot 거래를 시작했다고 자사 milestone에 기록한다. 각 자료의 직접 링크와 불확실성은 [공식 perpetual venue 스크리닝](REPORT_OFFICIAL_PERP_VENUE_2018_COVERAGE_SCREEN_20261126.md)에 남겼다.
- 이 자료원들에서 요구한 2018 전체연도, 고정 30자산 계약 코호트, 2022 동일 코호트의 연속 가격·funding archive와 개인 연구 보관권을 확인하지 못했다. 미확인은 부재 증명이 아니다. 시장·상품을 바꾸는 소급 대체도 하지 않았다.
- 후보는 여전히 코인 오더블록 0/2, KR 0/2, US 0/2다. 새 API 호출, 키·계정 발급, 가격 데이터 다운로드·행 읽기, 장부 기록, 백테스트는 하지 않았다. 다음은 이미 있는 주식 파일의 cutoff 이전 데이터 권리·PIT 근거 검토와 다음 공식 파생 자료원 후보의 범위 확인이다.

### 추가 현재상태 대조 — R40·주식 자료 권리·Binance Spot (2026-11-26)

- 선행 메모 일부에는 R40 미실행으로 기록돼 있으나, 현재 체크아웃의 `REPORT_R40_OB_SHALLOW_FIRST_RETEST.md`, `STATUS.md`, `ERRATA.md`에는 R40 단일 TRAIN 실행 완료 및 장부 사후 대사가 기록돼 있다. 그 보고서 수치: 얕은 첫 재방문 4,247건, M2 58.7238%, 순 EV −22.7497bp, PF 0.8280; R14 기준선은 M2 60.8876%, EV −20.8822bp, PF 0.8256. 고정 TRAIN 선별선을 통과하지 못해 반려됐고 matched subset 진단이라 독립·실행가능 전략이 아니다. 이번에는 공유 ledger 행에 접근하지 않았으므로 이 수치와 행 대사는 기존 R40 보고서 기록으로 인용한다. 선행 “R40 미실행” 문장은 해당 기록시점 상태로만 보존한다.
- 한국 현지 KIS 자료 관련 내부 artifact는 `docs/research/kis_openapi_personal_cache_rights_20261124.md`, `data_sources/EQUITY_SOURCES.md`, `REPORT_KR_KIS_PIT_ROUTE_20261124.md`로 한정돼 있다. 별도 계정 승인·동의·보존권 문서는 확인되지 않았다는 후속 감사가 제출됐다. 내부 아카이브 이름만 보면 CSV 총 184개(KR 92, US 92)이며 README·manifest·license·consent 이름 항목은 없었다. KIS 권리 게이트는 열리지 않는다. 가격행·비밀값·API 호출은 이번 후속 감사에서 읽지 않았다.
- 미국 Yahoo 파일 10,885,803행의 footer 스키마는 확인됐으나 11 row group 모두 2026-06-01 cutoff 이전으로만 한정되지 않아 footer만으로 cutoff 직전 종점을 증명할 수 없다. 실제 가격행은 읽지 않았고 로컬 권한증거도 확인되지 않았다. FINRA 로컬 파일은 공매도 거래량이고, S&P membership 자료는 2019-01-11에 끝나며 커뮤니티 출처/권리 미확인이다. 해당 감사는 Yahoo 파일을 승인된 실험 입력으로 처리하지 않는다.
- Binance Spot은 무상·개인 비생산 과거 백테스트 사용을 명시한 공식 조건과 월별 archive를 갖춘 별도 연구 경로다. Binance Spot CMC 2018 상위 30자산 matrix는 아직 실행된 바 없다. 현물과 무기한을 혼합하지 않도록 [Binance Spot 1h object matrix 사전등록](PREREG_BINANCE_SPOT_CMC201801_TOP30_1H_OBJECT_MATRIX_20261126.md)을 새로 고정했다. 고정 자산·alias 규칙, 2018·2022 각 12개월, quote/identity 충돌, missing 분모를 데이터 응답 보기 전에 명시했다. 본문/가격/체크섬 다운로드 없이 공식 index 이름만 확인하는 다음 단계가 남아 있다.

### Binance 공식 Spot key 패턴 보정 — 2026-11-26

- Binance 공식 README로 월별 kline 이름을 재확인했다: `{SYMBOL}-{INTERVAL}-{YYYY}-{MM}.zip`, sidecar는 `.CHECKSUM`이다. 앞선 probe에서 사용한 다른 filename은 잘못된 형식이므로 해당 probe를 객체 부재 증거로 쓰지 않는다. 사전등록 보충 v1.1에 규칙을 고정했다.
- 올바른 BTCUSDT 2018-01 prefix의 official index URL을 열려 했지만 web 도구에서 URL 접근 불가가 반환됐다. ZIP이나 checksum 본문은 요청하지 않았다. 기존 local DNS 오류도 이름해석 실패라서 객체상태를 알려주지 않는다. 정확한 주소 형식은 바로잡았지만 HTTP 상태코드·Content-Length·30자산 key 목록은 여전히 `unverified`다. 세부 기록은 [Binance index probe 보정 보고서](REPORT_BINANCE_SPOT_INDEX_PROBE_CORRECTION_20261126.md)에 있다.
- 이는 실제 데이터 취득이 진행됐다는 뜻이 아니다. 익명 HEAD를 실행할 수 있는 허용된 환경이 확보되면, 고정 목록의 코드·길이 메타데이터만 검사한다. 지금은 객체를 missing으로 표기하거나 matrix 합격으로 세지 않는다.

### 고정 Binance Spot 30자산 matrix HEAD 결과 — 2026-11-26

- 익명 HEAD 환경을 확보해 사전등록한 정확한 월간 key pattern으로 29개 technical pair의 2018·2022 1h ZIP과 checksum을 조사했다. 요청 1,392건 모두 완료: 200 860건, 404 532건, timeout/기타 0건. 응답 body는 읽거나 저장하지 않았다.
- 2018년 12/12는 BTC, ETH, LTC, NEO 4개뿐이며, 2022년 12/12는 24 pair다. 두 해 모두 완전한 것은 4/30 fixed cohort뿐이다. BCC identity는 미해결, USDT self-pair는 없으므로 이 둘도 원 denominator의 실패로 둔다.
- 이 결과는 Binance Spot 월 archive 접근이 실제로 가능함을 입증하지만, 엄격한 30자산 coverage gate는 실패했다. 4개로 universe를 줄이거나 USDⓈ-M 결과에 합치지 않는다. 상세 월 범위는 [고정 Binance Spot 1h HEAD matrix 보고서](REPORT_BINANCE_SPOT_CMC201801_TOP30_1H_HEAD_MATRIX_20261126.md)에 기록했다.
- 다음에는 고정 30/30 조건을 만족할 가능성이 있는 별도 공식 거래소·perpetual archive를 조사한다. 파일 다운로드, 가격행, 실험 장부 접근, backtest는 이번에 하지 않았다.

### 미국 무상 PIT·상폐 데이터 경로 재탐색 — 2026-11-26

- 신규 제공처 HistoricalData.net은 2003-10 이후 일봉, 14,026 active 및 15,507 delisted 증권, 상폐 종목 마지막 거래일까지의 OHLCV를 주장하며 daily archive 가격은 USD 190 일회성이다. 현재 라이선스는 구매한 단일 사용자에게 로컬 저장·개인 연구·백테스트를 명시적으로 허용하지만, 이 경로는 무상 조건을 충족하지 않고 데이터 본문도 받지 않았다. [미국 PIT 경로 감사](REPORT_US_PIT_FREE_DATA_ROUTE_AUDIT_20261126.md)에 가격·라이선스·잔여 PIT/상폐 회수 한계를 기록했다.
- OHLC.io 무료 플랜은 6개 고정 심볼의 최근 5년 일봉이며 키가 필요하다. 2018 전체 약세장 및 2022 동일 코호트/상폐 전체를 제공하지 않으므로 후보 입력으로 올리지 않았다.
- 구매·키·계정·문의는 하지 않았다. 미장 0/2 상태를 유지한다. KRX·KIS 원천은 기존 보고서의 라이선스/상폐/PIT 게이트가 닫혀 있으며, 이번 턴에 API나 화면 데이터 요청은 하지 않았다.

### 공유 장부 접근 안전 상태 — 2026-11-26

- 현재 `lsof` 경로 조회에서는 `TRAIN_TRIALS.csv`에 `pidinfo` PID 37927의 `txt` mapping만 보였고 write descriptor는 보이지 않았다. 장부 행은 읽거나 쓰지 않았다. macOS sandbox가 `ps`/`pgrep` process-list 접근을 거부하므로 전체 프로세스 부재는 증명하지 않았다. 이 확인만으로 새 runner나 장부 쓰기를 허가하지 않는다.

### 독립 시장별 자료원 재검토 — 2026-11-26

- **코인:** Coinbase public candles는 OHLCV endpoint지만 요청 상한 300개, 무거래 봉 생략 및 history 불완전 경고가 있고, current products metadata만으로 과거 listing universe/PIT를 만들 수 없다. Coinbase Market Data Terms는 사전 서면 동의 없이 자료로 AI/ML/algorithm을 개발·검증·개선하는 것을 금지하므로 본 전략 연구에 사용하지 않는다. 기존 공식 범위 검토 `REPORT_COINBASE_EXCHANGE_2018_COVERAGE_20261124_1735KST.md`를 다시 대조했고 `CRYPTO_SOURCES.md`에 이 차단과 coverage 한계를 표시했다.
- **미국:** Nasdaq WIKI 공식 안내는 자료 제공 중단과 제한된 목적을 명시해 2022 및 완전한 G 기간을 채우지 못한다. Nasdaq 개별 종목 historical quote 페이지도 full PIT universe·delisted terminal value를 보장하지 않는다. Stooq 공식 ToS/coverage/상폐 자료는 현 도구에서 검증되지 않았으며 기존 source catalog에는 JavaScript bot check가 기재돼 있다. 이를 우회하지 않는다. [미국 PIT 경로 감사](REPORT_US_PIT_FREE_DATA_ROUTE_AUDIT_20261126.md)에 새로 검토한 Nasdaq/Stooq 경계를 반영한다.
- **한국:** FSC 공식 공지는 금융위 주식시세·KRX상장종목정보 등 10 API의 이용허락을 2026-12-17부터 4유형에서 1유형으로 변경한다고 재확인했다. 이는 날짜가 되기 전 효력이 없고, KRX 원천 권리·API 자격·과거 PIT·상폐 최종회수 패널은 별도다. KIS 약관 원문은 현재 web 도구에서 열리지 않아 기존 공식 약관 분석 보고서만 유지하고, 신규 해석이나 접근 허가는 추가하지 않는다. [공식 FSC 공지](https://www.data.go.kr/bbs/ntc/selectNotice.do?originId=NOTICE_0000000005172)
- 어느 시장도 새 데이터·가격행·API·키·계정·유료 구매·외부 문의를 추가하지 않았다. 현재 전략 후보는 코인 0/2, 한국 0/2, 미국 0/2이며 G 게이트를 낮추지 않았다.

### 기존 KIS 캐시 출처·보관권 메타데이터 재감사 — 2026-11-26

- 로컬 KIS 캐시에는 `KR_*.csv` 92개와 `US_*.csv` 92개가 있고, mtime 범위는 2026-11-12~20이다. 11.67MB 압축본은 CSV 184개만 담고 README/license/consent/contract/manifest가 없다. 두 체크섬 파일은 bytes integrity만 기록하며 취득 출처·계정 권리·장기보관권·PIT를 증명하지 않는다.
- 파일명에는 상폐 status/PIT membership 표식이 없다. 가격 CSV·헤더는 열지 않아 기간·내용·실제 universe를 확인하지 않았다. xattr에서도 별도 권리나 provenance 흔적은 확인되지 않았다.
- 따라서 KIS 캐시는 지금도 `DATA_BLOCKED`; 저장소의 별도 분석 문서는 KIS의 개인 업무 사용·제3자 제공 금지 문구를 기록할 뿐 실제 cache의 취득권/보관 허가를 입증하지 않는다. 자세한 증거는 [한국·미국 로컬 인벤토리 게이트](REPORT_EQUITY_LOCAL_INVENTORY_LICENSE_GATE_20261126.md)에 추가했다. 이미 보유한 별도 계약·동의·취득기록이 있다면 그 문서의 비가격 메타데이터를 먼저 확인하는 것이 유일한 내부 다음 단계다.

### 주식 자료원 후속 선별 — OHLC·FinzData·널스탁 (2026-11-26)

- OHLC는 과거 시점·상폐 listing ID와 전 종목 가격 이력을 제공한다고 설명하지만 무료 개인용은 여섯 심볼/최근 5년뿐이다. 2018 구간과 전체 PIT 유니버스를 충족하지 못한다. 전 종목 Developer는 최근 5년, Pro는 15년이나 유료다. 계정·API 키·호출·결제는 하지 않았다.
- FinzData는 2000년 이후 상폐 포함 전체 미국 OHLCV를 표방하지만 무상 범위는 최근 12개월이고 과거 이력은 유료다. 미국 후보의 권리·기간 게이트를 열지 못한다.
- 널스탁은 상폐 보통주의 마지막 거래일까지의 가격과 시점별 상장 유니버스를 설명하는 한국 서비스 단서다. 공개 자료만으로 원시 데이터 권리·내보내기·장기 보관·상폐 후 회수대가를 확인할 수 없고, 플랫폼 백테스트는 이 연구의 배치 격자·독립 재구현·다중검정·OOS 재현 요건을 충족했다는 증거가 아니다. 전략 문장 입력, 계정·문의는 하지 않았다.
- 상세 검토와 출처는 [대체 주식 자료원 후속 선별](REPORT_EQUITY_ALTERNATE_DATA_LEADS_20261126.md)에 기록했다. 시장 후보는 코인 0/2, 한국 0/2, 미국 0/2로 유지하며 데이터 수집·실험은 시작하지 않았다.

### KRX·KIS 약관 공식 문언 재확인 (2026-11-26)

- KRX OPEN API 현행 약관은 비상업 목적만 허용하고, 제공정보 제3자 제공 금지 및 계약 종료 뒤 제공정보 이용 금지를 명시한다. 서비스 목록의 2010년 이후 시작은 상장중 주권 매매정보 기준이며 전체 상폐 PIT·정리매매 후 회수대가 범위를 입증하지 않는다.
- KIS 공식 Open API 안내는 본인 알고리즘 구현을 지원하고 계좌·HTS 신청, 1년 사용기간, API 별도 이용료 없음을 명시한다. 공개 안내는 과거자료 장기 보관·계약 종료 후 반복 이용·상폐 PIT를 명시하지 않는다.
- 구체적 문언과 다음 확인 순서는 [KRX·KIS 약관 재확인](REPORT_KRX_KIS_TERMS_RECHECK_20261126.md)에 기록했다. 한국 후보는 0/2 유지, 계정·키·API·가격행 접근은 하지 않았다.

### R41 실행 안전성 재감사 및 다음 연구방향 (2026-11-26)

- 현재 확인한 R41 자료는 사전등록·러너·테스트 코드 초안이며, R41 실행 결과 보고서와 STATUS 실행 기록은 확인되지 않았다. 기존 STATUS의 R40 장부 4,217행은 R40 시점의 기록이지 현재 장부 분모 증거가 아니다.
- R41 `_preflight()`는 `TRAIN_TRIALS.csv` 전체 행을 리스트로 읽어 행수 4,217 및 R41 중복 여부를 검사한다. 현재 장부 행을 읽지 말라는 작업 경계와 양립하지 않으므로 실행하지 않았다. 현 장부 행 수·중복·writer 부재, disk·split·심볼 조건은 현재 확인 안 됨이다. 실제 TRAIN 실험도 가격행 로드를 요구한다.
- R41 사전등록에 요구된 독립 코드 승인 및 합성·인과성 테스트 결과는 현재 확인하지 못했다. 테스트·백테스트·장부 접근은 하지 않았다. 구체 근거는 R41 파일과 독립 read-only 감사에 반영됐다.
- Gate 공식 현물 캔들 API는 인증 없는 `from/to` 조회와 요청당 최대 1,000시점을 지원하지만, 상폐 pair 이력·최초 보존시점·장기 보관권은 문서로 입증되지 않았고 Gate의 대한민국 지역 제한도 미해결이다. 상세는 [Gate API 캔들 경로 추가 확인](REPORT_GATEIO_SPOT_2018_BACKTEST_SOURCE_LEAD_20261126.md)에 기록했다. 호출이나 다운로드는 하지 않았다.
- 따라서 연구는 데이터 권리·범위의 공식 확인을 계속한다. Gate spot을 funding perpetual에 합치지 않고, R41 사전등록을 임의 수정하거나 G 기준을 낮추지 않는다. 시장 후보는 코인 0/2, 한국 0/2, 미국 0/2로 유지한다.

### 미국 무상 EOD 자료원 후속 선별 — SimFin·EODHD (2026-11-26)

- SimFin 무료 이용은 약 5,000개 미국 종목과 5년 차트 이력으로 안내돼 2018년 검증 기간에 닿지 않는다. 전체 상폐 종목 패널, 상폐 최종 거래가, PIT 멤버십 완전성은 공개 설명에서 확인되지 않았다. FREE/BASIC 개인 연구 이용은 원자료 재배포를 금지하고 구독 종료 뒤 다운로드 자료와 백업 삭제를 요구한다.
- EODHD 무료 이용은 개인용·하루 20회·최근 1년이며, 전체 이력은 유료다. 방법론은 상폐 종목 자료가 마지막 거래일까지 완전하지 않을 수 있고 과거 정정값의 PIT 버전도 보존하지 않는다고 밝힌다. 결제·계정·키·호출·다운로드는 하지 않았다.
- 공식 근거 및 범위는 [미국 무상 EOD 자료원 보고서](REPORT_US_FREE_EOD_SOURCE_SCREEN_20261126.md)에 기록했다. 두 경로 모두 현재 고정 G의 2018/2022·PIT·상폐 회수 조건을 열지 못한다. 후보 수는 코인 0/2, 한국 0/2, 미국 0/2로 유지한다.

### 미국 상폐 포함 일봉 자료원 — HistoricalData.net (2026-11-26)

- 공개 제품 범위는 2003-10 이후 미국 주식·ETF의 일봉과 상폐 상장 이력을 포함한다고 한다. FAQ는 일봉 archive 단일 사용자 라이선스 가격을 $190로 공개하고, 계약 문언은 로컬 연구·백테스트와 다운로드 파일의 계속 보유를 허용한다. 비용 금지 규칙이 유효하므로 구매는 하지 않았다.
- 이 자료원은 무상 경로가 아니다. 무료 샘플은 2022년 하반기 4종목만 포함한다. 제공자 방법론은 상장 전 상폐된 종목을 제외하며, 역사적 지수 구성·인수 조건·완전한 최종 회수액을 제공하지 않는다고 적는다. 유료 archive도 현 단계에서 고정 G 입력으로 승인하지 않았다.
- 범위, 비용, 이용 조건과 남은 결함은 [HistoricalData.net 경로 평가](REPORT_US_HISTORICALDATA_NET_ROUTE_20261126.md)에 기록했다. 데이터 다운로드·계정·문의·백테스트는 하지 않았다. 후보 수는 코인 0/2, 한국 0/2, 미국 0/2다.

### Bitfinex 현물 캔들 경로와 무기한상품 출시 시점 — 2026-11-26

- Bitfinex 공식 문서는 공개 캔들 endpoint가 지정 기간 OHLCV를 반환하고 1h를 지원한다고 설명한다. API 요구사항은 모든 API 사용이 API 이용약관을 따라야 한다고 명시한다. 공개 endpoint는 계정이 필요 없지만, API 약관의 실질 문언은 열람 화면에서 확인되지 않아 공개 REST 자료를 로컬 연구에 쓸 권리는 미확인이다.
- Bitfinex 법률 페이지는 API 약관과 별도로 Market Data Terms도 제공한다. 두 페이지 모두 열람 도구에서는 법률 메뉴만 보이고 적용 문언은 드러나지 않았다. 이 문언 없이 개인 연구·로컬 보관이 허용된다고 추정하지 않는다.
- Bitfinex Terminal은 별도 P2P 상품이며 Basic 캔들/거래 자료가 무료다. Terminal 약관은 내부 목적의 영구 이용권을 주지만 재배포를 금지하고 완전성을 보장하지 않는다. 미국인 및 지정 관할 이용자는 금지 대상이고, 약관 수락이 필요하다. 사용자 적격성은 확인되지 않았으므로 약관을 수락하거나 feed를 구독하지 않았다. 두 경로의 적용 약관을 혼동하지 않는다.
- Bitfinex 공식 발표에 따르면 파생상품 플랫폼은 2019-09 출시됐다. 따라서 해당 venue의 perpetual 데이터는 2018 gate를 충족할 수 없다. 현물 캔들은 별도 현물 가설을 새로 사전등록하고, API 이용권 및 2018/2022 고정 코호트 커버리지를 먼저 확인해야만 검토 가능하다.
- 다음 단계는 public REST의 API/Market Data 약관 실질 문언과 Terminal 고정 코호트의 정확한 카드/심볼 대응을 확인하는 것이다. 심볼 대응 메타데이터만 검사해도 결과를 사전등록한 뒤 진행하고, CMC 자산 정체성을 바꾸거나 상폐자산을 대체하지 않는다. 완전한 2018/2022 범위가 확인되기 전에는 가격자료 호출을 시작하지 않는다.
- [Bitfinex 2018 데이터 경로 감사](REPORT_BITFINEX_2018_CRYPTO_DATA_ROUTE_20261126.md)에 기록했다. API·계정·키·다운로드·약관수락·실험은 수행하지 않았다. 코인 오더블록 후보는 0/2 유지한다.

### 세 시장 공식 자료 경로 재선별 — 2026-11-26

- **코인:** BitMEX 공식 약관 Annex D는 historical data를 BitMEX Publications에 포함하고, 접근 또는 접근 시도만으로 Annex 동의가 성립한다고 쓴다. 본 약관은 개인 열람을 허용하더라도 복사는 인쇄 발췌로 제한하고 API 자료에도 제한을 적용하며, 데이터 추출 로봇/유사 방법을 금지한다. 로컬 대량 백테스트·보관 권리는 명시적으로 부여되지 않아 공용 아카이브를 데이터 원천으로 승인하지 않았다. ETHUSD perpetual은 2018-08-03, BCHUSD quanto perpetual은 2020-06-16, XBT/ETH/XRP/LTC/BCH/DOGE/SOL USDT perpetual은 2021-11-10에 시작했다. 공통 30개 코호트는 입증되지 않았고 거래소는 2026-09-23 운영을 종료했다. [BitMEX 권리·범위 감사](REPORT_BITMEX_2018_COHORT_AND_RIGHTS_GATE_20261126.md)에 기록했다. 다운로드·API·백테스트는 하지 않았으며 코인 후보는 0/2다.
- **미국:** CRSP의 최신 제품 페이지는 36,000개 이상 현·비활성 종목, 일별·월별 자료, 기업행동과 영구 식별자를 명시한다. 구독/라이선스 경로라 무료 조건을 충족하지 않고, delisting return에는 문서화된 결측 사례가 있다. Nasdaq 개별 종목 페이지는 최대 10년 일별 가격·거래량을 말하지만 전체 PIT 구성 및 상폐 회수값을 보장하지 않는다. 기존 [미국 PIT 경로 감사](REPORT_US_PIT_FREE_DATA_ROUTE_AUDIT_20261126.md)의 CRSP 출처 URL을 최신 제품 페이지로 갱신했다. 후보 0/2다.
- **한국:** 이번 재선별에서도 새 무료 공식 소스가 전체 OHLCV·PIT·상폐 후 회수대가·보관권을 모두 입증하지 못했다. 금융위 공공누리 유형 변경 예고는 2026-12-17 시행이므로 시행 후 실제 약관과 KRX 원천권리·데이터 범위를 다시 확인한다. 그 전에는 게이트를 열지 않는다. 기존 [한국 공식 경로 감사](REPORT_KR_EQUITY_OFFICIAL_PIT_TERMINAL_ROUTE_20261126.md)에 증거가 있다.
- 이번 병렬 자료원 조사는 공식 웹 문서만 사용했다. 현지 파일·장부·가격행 접근, 계정·키·API 호출, 구매, 외부 문의는 없었다. 후보는 코인 0/2, 한국 0/2, 미국 0/2다.

### 자료 이용권·범위 후속 감사 — Binance Vision / Stock Data Archive / KRX 보조 경로 (2026-11-26)

- **코인 — 개인 연구용 명시 라이선스 경로 확인:** Binance Vision Dataset Terms v1.0(2026-08-26)은 자료를 무료로 제공하고 CC BY-NC-SA 4.0을 적용하며, “purely personal non-production research”를 위한 과거 알고리즘 백테스트를 허용한다. 라이브 독점 실행·상업 이용·대가를 받는 신호 배포는 금지한다. 파생 분석물도 약관 대상이고, 이용·접근 시도 자체가 동의로 간주된다. 이 조항은 기존 perpetual 백테스트에 소급해 코호트/전략을 바꾸지 않는다. Binance 본 이용약관과 적용 법인·관할 관계는 별도 검토가 끝나지 않았다. [Binance Vision 약관](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md)
- 기존 사전등록의 고정 CMC 2018 상위 30개 Spot 기술 심볼 조사 결과, 2018년과 2022년 각각 12개월 객체가 모두 있는 자산은 BTCUSDT·ETHUSDT·LTCUSDT·NEOUSDT 4개뿐이다. 이 결과는 30개 코호트 G 기준을 통과시키지 않으며, 별도 사전등록을 거친 4자산 Spot 탐색만 정당화할 수 있다. Spot 탐색은 기존 Binance UM perpetual 결과·펀딩 가설과 분리한다. Binance Futures의 공식 출시일은 2019-09-13이므로 해당 상품은 2018 구간을 채울 수 없다. [Binance 공식 데이터 저장소](https://github.com/binance/binance-public-data), [Futures 출시 공지](https://www.binance.com/en/support/announcement/detail/360033314152)
- 이전 사전등록 실행 기록에는 객체 인덱스/HEAD 메타데이터 조회가 남아 있다. Vision 약관의 “attempt to access” 문구와 시간상 적용 가능성이 있으나, 그 행위의 계약상 귀속·적용 법인 판단은 여기서 확정하지 않는다. 이번 확인에서는 데이터 객체를 추가 요청·다운로드하지 않았고, 기존 객체 결과를 가격자료 품질·실험 결과로 해석하지 않았다.
- **미국 — 일부 유료 자료원의 명시적 개인 연구권은 있지만 현재 채택 불가:** Stock Data Archive는 전 시장 번들을 일회 $89로 표시하고, 2003~2026 자료와 상폐 ticker를 포함하며 구매자가 파일을 영구 보유해 자체 연구·매매·내부 업무에 쓰는 것을 허용한다. 그러나 상폐 종목은 마지막 거래일까지이고, 과거 날짜별 지수 구성과 최종적으로 보유자가 받은 현금·주식 대가는 없다고 스스로 명시한다. 비용 지출 금지와 PIT/상폐 회수 게이트 모두에 걸리므로 무료 승인 경로로 오인하지 않는다. [가격·범위](https://stockdataarchive.com/pricing/), [라이선스](https://stockdataarchive.com/license/), [자료 한계](https://stockdataarchive.com/docs/)
- **한국 — 보조 membership 자료만 추가 확인:** KIND 상장폐지현황과 KRX 상장폐지종목 현황은 종목·시장·상장/폐지일·사유 등 이벤트 확인의 보조 경로다. 별도 상장폐지종목 시세 화면은 OHLCV 항목이 있으나 전체 기간·종목 완전성, 폐지 후 현금/합병 대가, 로컬 백테스트 보관·가공권을 증명하지 않는다. 금융위 주식시세 API의 현재 페이지는 공공누리 제4유형과 제3자 권리·재배포 제한을 표시하며, 예고된 변경은 2026-12-17 시행 전이므로 아직 근거로 쓰지 않는다. [KIND 상폐현황](https://kind.krx.co.kr/investwarn/delcompany.do?method=searchDelCompanyMain), [KRX 상폐종목 현황](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT238.jsp), [KRX 상폐종목 시세](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp), [금융위 API 이용조건](https://www.data.go.kr/data/15094808/openapi.do)
- **현재 판정과 다음 단계:** Binance Vision은 세 시장 중 개인 로컬 연구권을 문서로 특정할 수 있는 유일한 새 진전이며, 고정 30자산 코호트에는 여전히 부족하다. 별도 4자산 Spot 실험을 하더라도 먼저 기존 Binance Spot 사전등록/장부 범위 및 적용 약관 관계를 감사하고, 독립 prereg와 실행 전 데이터 provenance/무결성 검증을 통과해야 한다. 이 기록을 추가하는 동안 로컬 가격행·공유 장부·runner는 열지 않았고 테스트·백테스트·데이터 접근·외부 접촉·구매도 하지 않았다. 후보는 코인 0/2, 한국 0/2, 미국 0/2다.

### 별도 Spot 러너 준비도 정적 검토 — 2026-11-26

- 기존 Spot pilot 메모는 구조 진단만을 허용하며 손익·파라미터 순위·G 후보를 만들지 않는다. 해당 메모의 4자산(BTC/ETH/BNB/LTC)은 이번 고정 CMC 기술 심볼 조사에서 양 구간 월별 객체가 확인된 4자산(BTC/ETH/LTC/NEO)과 다르다. 한 코호트를 다른 코호트로 치환하거나 결과를 합치지 않는다.
- 기존 로컬 Spot 품질 보고서는 BTC/ETH/BNB/LTC 자료의 2018년 월·분 단위 누락과 비정상 close-time 행을 기록하며, 2022년의 완전성만 확인한다. 그러므로 로컬 parquet가 있다는 이유만으로 2018 데이터를 승인하지 않는다. 별도의 고정 쌍별 커버리지와 품질/바이트 provenance 감사가 필요하다.
- R14/R42 러너는 Spot 실행에 그대로 재사용할 수 없다. 현재 data adapter는 orderblock parquet 경로와 funding event를 읽고, market-wide split·perpetual 전용 심볼 수·장부 분모/중복 사전검사를 요구한다. spot 거래 비용·공매도/차입 가능성·펀딩 제거·1분 데이터 집계의 의미를 별도 설계해야 한다. R42는 공유 장부 전체 행을 읽으므로 현재의 장부 행 비열람 제약과도 충돌한다. 기존 시뮬레이터 수학 일부를 재사용할 가능성은 있지만, 독립 Spot adapter와 합성 인과성/체결 테스트·리뷰 전에는 재사용 안전성을 인정하지 않는다.
- **정적 감사 결론:** Binance Vision의 개인 연구용 라이선스 문구는 별도 현물 실험을 검토할 근거를 만들었지만, 현물 실험은 아직 prereg/runner/data gate를 통과하지 않았다. 가격행·테스트·runner·장부는 이번 감사에서 열거나 실행하지 않았다. 다음 구체 작업은 고정 4개 pair identity 및 실제 보유 파일 월별 provenance/무결성 차이를 가격행 없이 대사하고, 이 코호트만 대상으로 하는 분리 사전등록의 적격성을 결정하는 것이다. 30개 G 기준과 2개 전략 목표는 그대로 유지한다.

### 최신 이용조건·다중 quote 경로 및 주식 대체 자료원 재선별 — 2026-11-26

- **Binance 이용조건 연계:** Vision Dataset Terms §1.2는 Binance Terms of Use를 함께 적용한다고 명시한다. 공식 이용약관 페이지의 연결 PDF는 제목에 `Draft - 27 Oct 2026`를 표시하고, 본문은 제한 관할에 거주/소재한 사용자의 접근 제한을 포함한다. 따라서 Vision의 개인 백테스트 허용 문구는 확인했지만, 해당 문서의 발효 상태·사용자에게 적용되는 법인/지역 조건은 현재 자료만으로 확정하지 않는다. [공식 약관 페이지](https://www.binance.com/en/about-legal/terms), [연결된 이용약관 PDF](https://bin.bnbstatic.com/static/cms/cg08ou2ak0tn7mcplvfg/file/f7c3c8a8fbda48eaa272ff503b8c2e54c6c98ad4f0f2a1e5da3667af5962c7de.pdf), [Vision Dataset Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md)
- **대체 quote 경로:** 현 USDT 전용 사전등록은 다른 quote·역방향 pair·거래소로의 대체를 명시적으로 금지한다. 공식 Binance 저장소는 여러 심볼/quote 형태와 공개 Spot 캔들 아카이브를 설명하지만, 현재 심볼 목록 조회는 현재 `exchangeInfo` 기준이라 2018/2022의 고정 CMC 30개 PIT 대응을 증명하지 않는다. multi-quote로 바꾸면 기존 사전등록을 수정하지 말고 30개 CMC 정체성을 그대로 유지하는 별도 prereg를 만들어야 한다. USDT 자기자산과 미해결 BCC identity는 실패 행으로 다뤄야 하며, quote 변환·당시 거래가능기간·상폐 처리도 먼저 고정해야 한다. BTC quote OHLC를 USD OHLC로 봉별 고가/저가를 단순 곱해 변환하면 잘못된 가격경로가 되므로 사용하지 않는다. 신규 pair/quote probe는 실행하지 않았다. [Binance Public Data 문서](https://github.com/binance/binance-public-data)
- **한국:** 최신 독립 검토에서도 저장소 안의 Naver/KIS/KRX 자료에 이용권, 전체 PIT membership, 상폐 후 회수가격을 함께 입증하는 증거가 없었다. KRX 공개 API는 주로 현 상장 주권을 대상으로 한 시세 설명이며, KRX 계약 안내는 단순 참고 이상의 용도에 별도 계약을 안내한다. 공시 API는 사건 정보를 보조할 수 있지만 가격 패널/모든 회수대가/장기 로컬 반복연구권을 대신하지 않는다. [KRX 서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd), [KRX 시세정보 계약 안내](https://openapi.krx.co.kr/contents/OPP/DATA/OPPDATA003.jsp), [금융위 상장종목 API](https://www.data.go.kr/data/15094775/openapi.do), [금융위 공시 API](https://www.data.go.kr/data/15059649/openapi.do), [OPENDART 주요사항보고서](https://opendart.fss.or.kr/disclosureinfo/mainMatter/main.do)
- **미국:** NYSE 마감가격 자료는 2011년부터 일봉을 제시하지만 historical 파일 접근에 로그인/사용자별 entitlement가 필요하다. 공개 S&P 500 PIT 저장소 후보는 원천을 CRSP·Tiingo·Yahoo 등으로 혼합하며 권리와 완전한 OHLCV를 증명하지 못했다. 두 경로 모두 현 무료·명시 라이선스·고정 유니버스·상폐 회수대가 조건을 충족하지 못했다. [NYSE Closing Prices 사양](https://www.nyse.com/publicdocs/nyse/data/Closing_Prices_Client_Spec_v1.2.pdf), [공개 PIT 저장소 설명](https://github.com/Johnbrick123/sp500-data)
- **이번 단계 결과:** 고정 코인 30자산의 다른 quote 자료 메타데이터를 조회하지 않았다. 가격 행·공유 장부·API·키·계정·다운로드·구매·외부 문의·테스트·백테스트도 실행하지 않았다. 시장별 후보는 코인 0/2, 한국 0/2, 미국 0/2로 유지한다. 다음 유효 작업은 Binance Terms 발효·범위 확인을 위한 공식 문서 검토를 계속하고, quote 변경 없이 기존 고정 cohort가 완전한 venue가 있는지 preregistered source screen을 작성하는 것이다. 외부 데이터 probe는 그 사전등록과 이용조건 게이트가 모두 유효할 때만 한다.

### 독립 KR/US 자료원 재검토 — 2026-11-26

- **KR:** 저장소에 있는 Naver/KIS/KRX 파일과 문서에서 이용권·전체 PIT 구성·상폐 후 회수가를 동시에 입증하는 자료는 확인되지 않았다. KRX API 설명은 현 상장 주권의 일별 시세 범위를 중심으로 하고, 시세를 단순 참고 외 목적으로 쓰려면 KRX 안내상 별도 계약이 필요하다. 금융위 종목 API의 공공누리 제4유형 및 제3자 제한도 현 백테스트 목적을 승인하는 근거가 아니다. 공시 API/OPENDART는 사건 보조 자료가 될 수 있으나 가격패널·최종 회수가·보관권을 대체하지 않는다. 해당 API 호출·다운로드는 하지 않았다.
- **US:** NYSE Closing Prices 문서는 일봉을 제공하지만 과거 파일에 로그인과 사용자별 entitlement을 요구한다. 공개 S&P 500 PIT 저장소는 CRSP/Tiingo/Yahoo 등 혼합 원천을 쓰며 이용권과 완전한 OHLCV provenance가 미확인이다. SEC/Nasdaq Trader 기반 상장 이벤트 아카이브는 기록자 수집 시작 이후 범위라 2018 가격 이력을 채우지 못한다. 별도 구매 없이 고정 기준을 채우는 새 경로는 확인되지 않았다.
- 저장소의 `trading_data/`와 `.git/`를 제외한 파일명 메타데이터 검색에서 KIS 권리 감사 노트와 Bitstamp 이용권 감사 노트는 확인됐지만, 사용자 계약·동의·벤더 연구 라이선스 파일명은 나오지 않았다. 이 파일명 검색은 파일 내용이나 저장소 밖 보관물을 검사하지 않았으므로, 외부에 증빙이 없다는 뜻은 아니다.
- 공식/제공자 문서 대조만 수행했고 로컬 가격행·장부·API·다운로드·구매·계정·키·외부 문의·백테스트는 없었다. 후보는 코인 0/2, 한국 0/2, 미국 0/2로 유지한다. 근거 링크는 위의 기존 KR/US 후속 감사 섹션에 보존했다.

### BitConnect(BCC) 식별이 걸린 Binance 재배포 자료 리드 — 2026-11-26

- CryptoArchive 공개 페이지는 Binance에서 가져온 1분 데이터라고 설명하고, `BCC/BTC` 및 `BCC/BNB` 파일을 등록 뒤 무료 다운로드 가능하다고 표시한다. 해당 페이지의 `BCC` exchange symbol이 CMC 2018-01 스냅샷의 BitConnect `BCC`와 같은 자산이라는 매핑은 확인되지 않았다. 기존 고정 사전등록은 그 정체성 혼선을 이유로 `BCC`를 미해결 실패로 고정한다. 이 파일을 BitConnect 가격으로 취급하거나 USDT/BTC/다른 코인으로 대체할 수 없다. [CryptoArchive FAQ](https://www.cryptoarchive.com.au/faq), [BCC market listing](https://www.cryptoarchive.com.au/asset/BTC)
- 공개된 CryptoArchive 약관은 2018-12-28 갱신이라고 표기한다. 데이터는 개인 목적에서만 쓰도록 제한하고, Third Party Data에는 원천 권리자의 추가 라이선스가 필요할 수 있다고 쓴다. 또한 웹사이트 접근 자체가 약관 동의로 간주된다고 한다. 해당 날짜가 오래됐고 데이터 패키지별 접근범위·원천 라이선스는 확인하지 못했으므로 연구자료로 승인하지 않는다. 이번에는 계정 생성·데이터 다운로드·데이터 API 사용은 없었다. [CryptoArchive 이용약관](https://www.cryptoarchive.com.au/terms)
- 공개 FAQ/자산 목록을 먼저 열고 그 후 ToS 문구를 확인했다. ToS의 “접근 자체가 동의” 조항 때문에 해당 열람의 계약상 효과는 미판정으로 기록하며 추가 접근을 중단했다. 이 열람으로 사용자 동의나 계약의 성립을 단정하지 않는다.
- 이 리드는 BCC identity를 해결하지 않으며 30자산 기준에 새 근거를 더하지 않는다. 출처·권리·자산 정체성이 별도로 검증될 때까지 후보에 반영하지 않는다.

### 기존 Gate BTC-quote 경로와 다중 quote 설계 재검토 — 2026-11-26

- 새 다중 quote 사전등록을 만들기 전에 저장소의 기존 Gate 자료원 산출물을 확인했다. Gate 30자산 BTC-pair 화면은 이미 720개 URL에 사전등록된 HEAD를 수행했고, 당시 문자열 기준 월별 객체는 2018년 255/360, 12/12 pair 19/30; 2022년 276/360, 12/12 pair 23/30이었다. 30/30에 미달했으며 가격 본문을 읽은 전략 시험은 아니다. [Gate archive source lead](REPORT_GATEIO_SPOT_2018_BACKTEST_SOURCE_LEAD_20261126.md)
- 후속 Gate 공식 pair 감사는 `BCC_BTC`가 BitConnect가 아닌 Bitcoin Cash의 과거 ticker라고 확인했고, `USDT_BTC`는 사전등록 방향을 공식 공지가 입증하지 못했다고 정정했다. 그러므로 위 19/30·23/30은 잘못된/미확정 문자열 집계이며 CMC 자산 30개 커버리지 수치로 사용할 수 없다. 공식 공지 검색상 9개 pair는 2018-01-01 이전, 9개는 이후, 1개는 BCC identity 충돌, 1개는 USDT 방향 미확정, 나머지 10개는 근거 미확인으로 분류했다. [Gate 공식 identity 감사](REPORT_GATE_OFFICIAL_PAIR_IDENTITY_AUDIT_20261126.md)
- 권리 감사는 Gate Historical Quotation 안내가 백테스트 용도를 언급하는 한편, Gate 일반 User Agreement의 South Korea 제한과 공개 historical archive에 대한 실제 적용범위가 미해결이라고 기록한다. 따라서 Gate 객체 결과는 분석 경로의 기술적 단서일 뿐이며 새 다운로드·API 호출·가격행 실험의 승인 근거가 아니다. [Gate 이용권·범위 재대사](REPORT_GATEIO_SPOT_2018_BACKTEST_SOURCE_LEAD_20261126.md)
- **이번 설계 결정:** 기존 USDT 고정 Binance 사전등록과 기존 BTC quote Gate 사전등록을 합치거나 덮어쓰지 않는다. 새 multi-quote 스크린은 아직 작성·실행하지 않았다. 현재 근거로는 Binance에서 CMC의 BitConnect identity를 연결할 수 없고, Gate는 지역 이용약관 게이트가 닫혀 있다. 다음 자료조사는 정확한 BitConnect spot 자산의 2018 거래기록과 개인 로컬 연구권을 동시에 증명할 수 있는 비우회 경로에 한정한다. 이를 입증하지 못하면 고정 30자산 G는 미통과로 유지한다.

### CoinMarketCap 공식 API의 BCC 시계열 경로 — 2026-11-26

- CoinMarketCap 공식 API 문서는 OHLCV historical endpoint가 `1h` 간격을 지원하고 요청 헤더에 API key를 요구한다고 밝힌다. 요금제 표에서 시간봉 OHLCV의 이력 범위는 Basic 1개월, Builder 3개월, Startup 12개월, Enterprise 2010년부터로 표시된다. 따라서 2018 BitConnect 시간봉은 무상 Basic 범위에서 확보할 수 없고, 장기 시간봉 이력은 Enterprise 요금제 접근을 요구한다. [공식 API endpoint 문서](https://coinmarketcap.com/api/documentation/pro-api-reference/cryptocurrency), [공식 요금제 표](https://coinmarketcap.com/api/pricing/)
- API changelog는 OHLCV endpoint를 2018-11-28 릴리스 항목에서 소개한다. 단, 이는 API 기능 출시 시점의 증거이며 2018년 BitConnect의 거래소별 원시 캔들·체결을 보증하지 않는다. 해당 API의 통화 집계 시계열은 고정된 exchange-spot 거래쌍 데이터와 같은 자료로 취급할 수 없다. [공식 API 변경 이력](https://coinmarketcap.com/api/documentation/changelog)
- **판정:** CMC는 고정 자산의 공식 식별자를 찾는 자료원으로는 유용하지만, 공개된 무상 플랜으로 필요한 2018년 시간봉을 받을 수 있는 경로가 아니다. 유료 플랜 선택·구매, 계정·키 생성, API 호출은 하지 않았다. CMC 경로는 BitConnect 가격 시계열과 이용권 게이트를 열지 못했으며, 코인 후보는 0/2로 유지한다.

### Bitfinex Terminal의 무료 내부용 캔들 라이선스 리드 — 2026-11-26

- Bitfinex 공식 Terminal 약관은 Market Data를 “solely for your internal purposes” 사용하도록 명시적으로 라이선스하고, 수수료 표에서 거래 데이터와 캔들 데이터를 Basic 요금제 무료로 분류한다. 이는 공개 REST API의 일반 약관만 보던 이전 감사보다 더 구체적인 개인 내부 연구 권리 근거다. 약관상 Terminal 구독 시 동의가 성립하며, 재배포·공개·재판매 금지와 적격성 제한이 붙는다. [Bitfinex Terminal 공식 이용약관](https://github.com/bitfinexcom/bitfinex-terminal/blob/master/terms-of-use/README.md)
- Bitfinex API 문서는 공개 API 사용에도 API Terms 준수를 요구한다. 따라서 Terminal의 별도 무료 캔들 라이선스를 공용 REST API 또는 다른 데이터 제품에 자동 적용하지 않는다. [공식 API 제한 문서](https://docs.bitfinex.com/docs/requirements-and-limitations)
- Bitfinex Terminal 공식 저장소는 historical candles를 무료 스트림으로 명시하고, 캔들 예제에 2018-10~2019-10 조회 범위를 보여준다. 이 예제는 historical query 기능과 해당 샘플 구간을 뒷받침하지만, 샘플 데이터가 실제로 반환되는지 또는 2018년 모든 자산·시간대에 완전한지 증명하지 않는다. 공식 REST candles 문서도 1h 등 여러 봉 간격과 start/end timestamp 파라미터를 기술하지만, 공개 REST는 Terminal 전용 라이선스와 별도다. [Terminal 공식 저장소 및 예제](https://github.com/bitfinexcom/bitfinex-terminal), [공식 candles API 명세](https://docs.bitfinex.com/reference/rest-public-candles)
- 이 리드는 **권리와 무료 접근성 측면에서 우선 확인할 가치가 있는 후보**지만, 실제 Terminal candle feed의 과거 시작 시점·월별 연속성·30개 CMC 고정 자산의 venue 매핑·BitConnect(BCC) identity는 아직 미확인이다. 공식 저장소가 보여주는 카드 이름은 BTCUSD 단일 예시이므로, 전체 페어 범위라고 확대 해석하지 않는다. 약관 문언과 예시만으로 G 데이터 게이트를 열 수 없다.
- **현재 판정과 중단점:** Terminal 구독은 무료라 하더라도 약관 동의와 계약 개시를 수반하고, 본 실행환경에는 구독/외부 API 사용 권한이 별도로 주어지지 않았다. 구독, 외부 호출, account/key 생성, 데이터 취득은 수행하지 않았다. 다음 단계는 터미널의 공식 약관·제품 문서에서 과거 범위/시장 목록을 더 검증하고, 구독 전 필요한 사용자 승인을 구체화하는 것이다. 승인 및 공급자 측 historical scope 확인 전까지 코인 0/2 유지, R11/R42 및 기존 고정 코호트 규칙을 바꾸지 않는다.

### KRX Open API의 비상업적 연구 이용과 주식 시계열 범위 — 2026-11-26

- KRX Open API 약관(2025-12-26 시행)은 개인·법인을 API 이용자로 규정하고, 이용 시 약관 동의와 인증키 신청을 요구한다. API 결과는 비상업적 목적으로만 쓸 수 있고, KRX가 제공한 정보를 제3자에게 제공할 수 없으며, 계약 종료 뒤 계속 이용할 수 없다고 명시한다. 이는 **비상업적 개인 연구를 원천 금지하는 문구는 찾지 못했다**는 뜻이지, 로컬 장기보관·재현 가능한 백테스트 권한까지 명시적으로 허용했다는 뜻은 아니다. [KRX Open API 이용약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp)
- KRX API 카탈로그는 유가증권·코스닥 일별 매매정보와 종목 기본정보를 2010-01-04부터 제공한다고 밝힌다. 개별 API 서비스 화면은 유가증권 매매정보를 “시장에 상장되어 있는 주권”이라고 설명한다. API 설명만으로 과거 상장폐지 종목이 과거 날짜 조회에 계속 포함되는지, 마지막 거래/정리매매 가격과 기업행위 전부가 반환되는지 입증되지 않는다. [KRX API 서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd), [유가증권 일별 매매정보 사양](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC)
- KRX 이용안내는 Data Marketplace 회원가입 후 개인 본인인증/소셜 로그인, 인증키 신청, 관리자 승인, 각 API 서비스별 활용신청과 승인을 거쳐야 한다고 설명한다. 약관상 인증키는 1년간 유효하며 갱신 신청을 할 수 있다. 따라서 익명 공개 무인증 자료 경로가 아니고, 사용자 본인의 계정·본인인증·계약 동의가 필요한 조달 절차다. [KRX API 이용방법](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO003.jsp), [KRX Open API 약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp)
- KRX의 별도 데이터 수신 안내는 개인투자자의 단순 참고 목적을 벗어난 시세 이용에는 별도 계약이 필요하다고 한다. 따라서 이 조항이 API 약관의 비상업적 개인 이용에 어떻게 적용되는지, 백테스트를 위해 원자료를 저장·반복 처리할 권리가 있는지는 문서만으로 결론 내리지 않는다. [KRX 데이터 수신방법](https://openapi.krx.co.kr/contents/OPP/DATA/OPPDATA003.jsp)
- **판정:** 이용조건상 전면 금지로 단정할 근거도, 로컬 백테스트 저장·처리까지 명확히 허용한다는 근거도 없다. API 가입·약관 동의·키 신청·API 호출·데이터 수령은 하지 않았다. 남은 게이트는 (1) 개인 비상업 연구에서 로컬 보관 및 반복 백테스트가 허용되는지, (2) 2010년 이후 상폐 종목까지 point-in-time으로 조회되는지, (3) 상장폐지 최종 회수/정리매매 가격과 권리변동이 포함되는지다. 세 항목이 확인되기 전 한국 후보는 0/2로 유지한다.

### 3개 시장 데이터 게이트의 실행 가능한 다음 단계 — 2026-11-26

- **코인 오더블록:** 공개 검토에서 무상 내부 사용권이 명시된 근접 경로는 Bitfinex Terminal이다. 약관상 내부 목적 이용을 허용하지만 피드 구독으로 계약이 시작된다. 실제 피드의 페어 목록과 2018/2022 구간 연속성, CMC 고정 코호트 및 BitConnect 정체성은 검증되지 않았다. 기존 Binance/Gate 대체 pair 자료는 identity·권리 문제 때문에 합치지 않는다.
- **한국 주식:** KRX Open API의 비상업 이용 조건은 긍정적이나, 보관·반복 백테스트의 권리, 구형 상폐 종목 및 종결가격 범위가 모호하다. 계정·본인인증·인증키·서비스 승인이 필요하다. 임의 크롤링이나 기존 포털 자료로 대체하지 않는다.
- **미국 주식:** 현재 저장소 감사에서 무료 자료는 2018 장기 이력, 전체 PIT, 상폐 종결수익, 개인 로컬 연구권을 동시에 충족하지 못했다. SEC/FINRA는 보조 이벤트 데이터일 뿐 완전한 OHLCV 패널이 아니다. HistoricalData.net의 전시장 일봉 묶음은 190달러 유료로 표시되지만 상폐 후 회수액 완전성도 미확인이고 구매 승인이 없어 사용할 수 없다. [미국 데이터 게이트 감사](REPORT_US_PIT_FREE_DATA_ROUTE_AUDIT_20261126.md), [대체 자료원 검토](REPORT_EQUITY_ALTERNATE_DATA_LEADS_20261126.md)
- **실행 원칙:** 사용자가 무료 Bitfinex 또는 KRX의 약관·가입 절차를 승인하면, 먼저 사전등록된 최소 범위 메타데이터 점검을 준비하고 피드/서비스 권한·실제 기간·코호트 정체성부터 대사한다. 데이터 권리와 범위가 모두 맞을 때만 가격행 취득과 새 실험을 검토한다. 미국은 비용 지출 또는 기존의 라이선스 증빙이 없는 상태라, 무상 자료원 문서조사 외에는 진입하지 않는다. 모든 경우 기존 G 기준은 완화하지 않고 후보는 계속 0/2 시장별로 집계한다.

### R42 결과의 사전등록·집계 코드 해시 대조 — 2026-11-26

- 이번 세션 중 읽기 전용 프로세스 요약에서 `search_crypto_r42_ob_btc_relative_strength.py` 실행 프로세스 PID 92762가 보였고, 제한적 재확인에서 100% CPU / RSS 276,896 KiB / 경과 2:10이었다. 30초 후 동일 PID 조회는 exit 1·결과 행 없음으로 종료 상태를 확인했다. 프로세스는 종료됐으며 재실행하지 않았다.
- 종료 직후 생성된 [R42 결과 보고서](REPORT_R42_OB_BTC_RELATIVE_STRENGTH.md)는 TRAIN 수치와 1회 장부 추가를 주장한다. 장부는 읽지 않았고, 데이터 출력은 보고서의 주장으로만 취급한다. 파일 메타데이터만 보면 `TRAIN_TRIALS.csv`는 2026-11-26 14:53:37 KST, 75,923,787 bytes였다.
- 최초 검토에서는 러너 파일 하나의 SHA-256 `bba14b7c…ea7e`를 집계 코드 해시와 비교해 불일치라고 잘못 판정했다. 러너 정의를 확인한 뒤 `CODE_FILES` 15개 파일의 파일명+내용을 연결하는 동일 `_code_hash()` 절차로 재계산했고 결과는 `d7a8bd2084659c7312ce4df12e34b1979475f0432ab52bb4789f24e42809b763`로 R42 보고서와 일치했다. 전용·마스터 사전등록 해시도 각각 `1786592ff9685a4925e4301c775f090e64638900ff36f6f6b611616cc161e0ad`, `65fd900b2fd4b126a7c2f616e26b6c5068487d470a15d4f56707e5484dfe1ad9`로 일치한다.
- **판정:** 이전 단일 파일 비교의 해시 불일치 지적은 철회한다. 코드 집합과 사전등록 해시는 현재 checkout에서 보고서 주장과 일치한다. 다만 가격 입력 fingerprint와 장부 행은 읽지 말라는 제한 때문에 독립 대사하지 않았다. 성과 수치는 R42 결과 보고서에 기록된 TRAIN 결과로만 유지하며 OOS·G 통과 근거로 세지 않는다. 이미 종료된 동일 R42는 재실행하지 않고 코인 후보는 0/2로 유지한다.

### R11·R26·R42 교차 라운드 실패 분석 및 다음 우선순위 — 2026-11-26

- R11의 48개 목표거리 설정은 M2 43.04–74.06%, 기본비용 EV −45.80~−2.00bp, PF 0.633–0.987을 보였고 48개 모두 M2≥80%·양의 EV·PF≥1을 통과하지 못했다. 같은 R14 진입 구조에서 목표거리만 다시 고르는 실험은 중복 실패 위험이 높다. [R11 결과](REPORT_R11_TARGET_DISTANCE.md)
- R26의 깊은 선행 스윕 TRAIN 부분집합은 106건에서 M2 62.26%, EV +81.26bp, PF 2.007이었다. 거래당 수익 구조는 개선됐지만 고정 최소 표본 N=200과 M2≥75% 선별선을 모두 놓쳤고, 최종 80% 기준도 미달했다. 0.25×ATR 깊이를 더 조정하지 않는다. [R26 결과](REPORT_R26_DEEP_SWEEP_ATR.md)
- R42의 24시간 자산-BTC 상대수익 방향 필터는 신호를 11.76% 줄였지만 M2를 0.0413%p 낮추고 EV를 −20.5839bp에서 −21.7163bp로, PF를 0.8304에서 0.8252로 악화했다. 줄어든 신호 수나 낮아진 MDD를 엣지 개선으로 해석하지 않는다. [R42 결과](REPORT_R42_OB_BTC_RELATIVE_STRENGTH.md)
- **다음 탐색 원칙:** 이미 넓게 시도한 목표거리·스윕 깊이·BOS/재방문 필터를 같은 TRAIN에서 더 조정하지 않는다. R26은 별도 미사용 데이터에서 재검증할 때만 다시 볼 가치가 있지만, 2018/PIT/취득권 게이트와 final freeze가 해결되기 전에는 OOS로 승격할 수 없다. 새 TRAIN 아이디어를 추가하더라도 거래 수를 걸러내는 미세 임계값 조정이 아니라 목표 우선도달과 비용 후 기대값을 함께 바꿀 구조적 메커니즘, 유효한 입력 지문·장부 사전대사, 단일 고정 가설을 요구한다. 현재 미검증 L2 흡수/호가 재충전 메커니즘은 과거 L2 접근권이 없으므로 실행 후보가 아니다. 앞선 재대사에서 R43 사전등록은 존재하지만 러너·R43 테스트 파일은 아직 없다고 기록했다. 후속 구현에서는 두 파일을 추가했고, 합성 전용 테스트를 진행 중이다. R43 가격행·장부행·실험 결과는 확인하지 않았다.

### 데이터 경로 봉쇄 재확인 및 주식 공식 대체 경로 조사 — 2026-11-26

- 사용자 재지시대로 `AGENTS.md`, `CODEX.md`, `CLAUDE.md`, `docs/STORAGE_RULES.md` 최상단에 저장소 경로 봉쇄 규칙이 있는지 확인했다. 네 파일 모두 거래·연구 파일은 `/Users/user/CODE/Coin_Trade/` 안에만 생성하고, 데이터는 `/Users/user/CODE/Coin_Trade/trading_data/`만 사용하며, 폐기 경로에 어떤 파일시스템 조회도 하지 말라고 명시한다. 문서 네 개에 대한 `git diff --check`는 exit 0이다. 이번 확인에서 폐기 경로를 파일시스템 경로로 조회하지 않았다.
- 미장에 대해 새로 확인한 GetMarketHistory 공식 문서는 `stocks/us`에 2016년 1월 이후 통합 시세 OHLCV와 비활성 티커 이력이 있다고 설명한다. 공식 데이터 라이선스는 keyless `/api/v1/` 요청에도 개인 내부 연구·백테스트 및 적법하게 받은 데이터의 보관을 허용한다고 적는다. 그러나 무계정 접근은 최신 일봉 100개 또는 최근 2년 범위로 제한되고, 전체 이력 1시간봉 이상 접근은 무료 계정의 월 250,000 bars allowance에 연결돼 있다. 계정 생성/API 호출은 현재 허용되지 않아 전 구간을 받지 않았다. 공급자는 2026-11-26 기준 놓친 상폐 티커(SVB Financial, First Republic, Twitter 등)를 야간 backfill 중이라고 하며, 약관은 일부 자료의 backfill 진행과 정확성·완전성 보증 부재를 명시한다. 기업행위 사양은 cash/stock merger 유형을 포함하지만 전체 상폐 회수대가의 완전성을 입증하지 않는다. 따라서 권리 일부가 명시된 신규 후보 경로이나 데이터 범위·PIT 완전성·조달 권한이 해결되지 않아 미국 후보는 0/2, 게이트는 닫힌 상태다. 출처: [미국 OHLCV 안내](https://getmarkethistory.com/docs/guides/historical-stock-market-data), [약관](https://getmarkethistory.com/docs/terms/), [기업행위 사양](https://getmarkethistory.com/docs/corporate-actions/).
- 국장 공식 경로 추가 조사에서 KSD 증권정보 서비스는 종목·상장·권리 관련 자료를 제공하지만 일별 OHLCV 목록이 확인되지 않았고, 이용신청 및 정보이용계약을 요구한다. OpenDART는 합병 등 사건 공시를 보완할 수 있지만 가격 패널·상폐 회수대가 전체·PIT 종목군을 제공하지 않는다. API 계정·키·호출이나 외부 문의는 진행하지 않았다. 따라서 한국 후보는 계속 0/2다. 출처: [KSD 증권정보 서비스 안내](https://www.ksd.or.kr/ko/api/download/static?fileNm=%EC%A6%9D%EA%B6%8C%EC%A0%95%EB%B3%B4_%EC%84%9C%EB%B9%84%EC%8A%A4_%EB%A6%AC%ED%94%8C%EB%A0%9B.pdf), [OpenDART 주요사항보고서](https://opendart.fss.or.kr/disclosureinfo/mainMatter/main.do), [OpenDART 약관](https://opendart.fss.or.kr/intro/terms.do).
- **조사 결과:** 기존 검토와 겹치지 않는 CryptoDataDownload 무료 아카이브를 찾았으나 원천 권리·고정 코호트·연속성 근거가 부족해 사용 승인을 보류했다. 상세 근거는 아래 「코인 무료 아카이브 대체 경로」 절에 기록했다. 구매·가입·외부 API·다운로드·가격행·장부 접근은 하지 않았다.

### 코인 무료 아카이브 대체 경로 — CryptoDataDownload — 2026-11-26

- 사이트는 2017년 이후 무료 CSV OHLCV, 20개 이상 출처와 1,500개 이상 상품을 표방하고, 현물·선물·funding 자료를 exchange/symbol/timeframe별로 나눈다고 설명한다. 개별 자료의 시작일 표가 있지만, 고정 30자산의 2018·2022 완전성이나 당시 PIT 상장 상태를 증명하지 않는다. [무료 데이터 카탈로그](https://www.cryptodatadownload.com/data/)
- 게시자는 CC BY-NC-SA 4.0과 비상업적 연구 이용을 안내하지만, 약관은 자료가 거래소 웹사이트 또는 CryptoCompare API에서 취합됐고 제3자 IP·사용 제한에 걸릴 수 있으며 게시자가 권리 상태·정확성을 보증하지 않는다고 적는다. 따라서 게시자 라이선스 표기만으로 원천 거래소의 로컬 보관·반복 백테스트 권리가 정리됐다고 판정하지 않는다. [라이선스 안내](https://www.cryptodatadownload.com/data/), [이용약관](https://www.cryptodatadownload.com/terms-of-use/)
- 이미 감사한 Binance·Gate·Bitfinex 등과 겹치지 않는 venue 및 고정 pair 명단, 2018/2022 월별 파일 연속성, funding 완전성, 원천 권리는 확인하지 않았다. 사이트의 무결성 안내도 캡처·운영 문제로 데이터 정확성/수집에 실패할 수 있다고 명시한다. 아직 CSV 다운로드·API 호출·가격행 확인을 하지 않았다. [Data Integrity](https://www.cryptodatadownload.com/data/integrity/)
- **판정:** 다음 데이터 조사 후보일 뿐 실험 입력으로 승인할 수 없다. 저장소 기존 G 게이트의 고정 코호트, 출처 독립성, 캔들 연속성, 권리 증빙을 먼저 해결해야 한다. 이를 충족하기 전 데이터 취득·장부 기록·R43 실행을 하지 않는다. 코인 후보는 계속 0/2다.

### 현재 체크아웃 재대사: R43 등록 상태 및 Binance Vision 이용조건 — 2026-11-26

- 현재 `PREREG.md`에는 R43 섹션이 있고 `PREREG_R43_OB_OPPOSING_ZONE_BARRIER.md`도 있다. R43 고정 가설은 목표와 진입 사이에 남아 있는 반대방향 미완화 4h `bos_origin` 구역이 목표 선도달과 비용 후 EV를 낮추는지 보는 R14 종속 필터다. 당시 별도 runner와 합성 test는 없었으나, 후속 구현과 테스트가 추가됐다(아래 R43 후속 상태 참조). R43 가격행·장부행·실행 결과는 확인하지 않았다.
- R43 사전등록은 기존 Binance UM 1h/4h TRAIN만 쓰고 네트워크·새 다운로드를 금지한다. 등록된 선행조건은 상태기계·gap fail-closed·R14 종단회귀를 포함한 합성검증과 독립 레드팀 검토, 그 뒤의 실행 직전 장부·writer·lock·hash·cutoff-safe 심볼·40GiB 공간 대사다. 장부행은 사용자 승인 없이 열지 않았으며, 사전등록에 적힌 4,219행은 현재 장부행 수로 간주하지 않는다.
- 현행 Binance Vision Dataset Terms는 2026-08-26 개정본으로, 개인의 순수 비상업·비생산 역사 백테스트를 허용범위로 적고 자료를 무료로 제공하며 CC BY-NC-SA 4.0과 추가 조건을 적용한다. 원자료 재배포와 상업 이용 및 실거래 실행은 금지한다. 자료 접근·사용 자체가 동의로 간주되고, 약관에는 정확성·비침해 보증 부인, 배상 및 분쟁 조항이 있다. Binance 공개 저장소 기여자의 답변은 개인이 자기 자금 투자 가능성을 평가하려는 private backtest를 “purely personal non-production research”에 포함한다고 설명하지만, 답변은 공식 데이터 약관 자체를 대체하지 않는다. 따라서 이번 연구 목적은 명시된 허용 용도와 맞아 보이더라도 계약 동의·배상 조항을 포함한 조건의 적용을 임의로 수락하지 않는다. 다운로드·쿼리·로컬 가격행 사용을 진행하지 않았다. [공식 Binance Vision 약관](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md), [Binance 공개 데이터 저장소 질의·답변](https://github.com/binance/binance-public-data/issues/502).
- **현재 안전 작업:** R43는 등록된 규칙 그대로 synthetic-only 구현·검증·독립검토를 준비할 수 있다. 데이터 접근 및 ledger append는 선행조건 완료, 현재 행수·writer 대사 권한 확보, 데이터 이용조건 결정 전까지 시작하지 않는다. Binance UM은 자료 카탈로그상 2019년 이후이므로 이 TRAIN 등록 자체가 2018 선물 구간을 증명하지 않으며 최종 G의 PIT·2018·2022 조건을 별도로 통과해야 한다. 코인/국장/미장 후보는 각각 0/2다.

### R43 합성 구현 후속 상태 — 2026-11-26

- 최신 full runner의 독립 정적 검토는 세 가지를 확인했다: `_ledger_rows()`가 장부 전체 행을 메모리에 읽으므로 현재 행 읽기 경계와 충돌한다; `R43_REVIEWED_CODE_SHA256` 환경변수 일치는 독립 검토 증거를 검증하지 않는다; import 과정에서 저장소 `__pycache__`가 만들어질 수 있다. 따라서 현재 runner를 실데이터 실행하지 않는다. 장부 접근 승인/전용 안전한 대사 경계, 실제 검토 hash artifact 검증, import 전 바이트코드 쓰기 차단이 해결돼야 한다. 경로/hash preflight와 별개로 이 세 결함이 남아 있다. 가격행·장부행은 읽지 않았다.
- 독립 코드 검토에서 setup의 구간 내부 인덱스를 전체 봉 배열 인덱스로 오용하는 결함을 발견했다. R43 gate는 이제 인덱스 대신 R14가 실제 전달한 다음 봉 시각(`nxt.timestamp`)을 사용한다. 2개 연속 구간을 둔 회귀검사가 서로 다른 진입 시각으로 판정되는 것을 확인한다.
- `tests/test_search_crypto_r43_ob_opposing_zone_barrier.py`에는 시간 경계, strict positive overlap, 활성 zone 첫 접촉·무효화 우선순위·24봉 만료, 연속성·갭·미완료봉 fail-closed, 같은 방향 zone 제외, 과거 상태의 미래값 불변성, 차단 setup 소진, 다중 구간 시각 연결, simulator 예외 뒤 R14 함수 원복, production entrypoint의 잘못된 경로·미검토 source hash 차단을 검사한다. 실제 R14 `_simulate_segment`에 합성 봉과 첫 setup 뒤 대기 중인 다음 zone을 넣었다. 기준선은 1건·시간 종료·12bp 비용·adverse-only funding policy를 기록했고, 차단 후 거래 0건과 `superseding_zones_dropped=1`을 확인해 대기 중인 zone이 대체 거래로 승격되지 않았음을 검증했다. `tests.test_crypto`와 R43 테스트를 함께 실행해 **50/50 통과**했다. 실행은 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`로 설정했고, 가격자료와 공용 장부 행은 읽지 않았다.
- 테스트 중 R43 코드가 진입 직전의 24시간 연속성 검사에 앞뒤 경계봉을 요구하도록 공동 작업 상태에서 보강된 것이 확인됐다. 초기 합성 fixture는 이 경계봉이 없어 2개 실패했으며, fixture를 사전등록의 보수적 연속성 요구에 맞춘 뒤 다시 실행해 통과했다. 통합 테스트를 추가하는 중 인자 변경을 반영하지 못해 1개 실패했으며, 수정 뒤 최종 49/49 통과했다.
- 합성 테스트 50/50 통과는 R43 데이터 결과나 G 증거가 아니다. full runner에는 위 안전 결함이 남고, 장부 분모·writer/lock 대사, 데이터 cutoff·universe·여유공간 확인도 미완료라 실데이터 실행·장부 기록은 하지 않았다. 코인·국장·미장 검증 후보는 각각 계속 0/2다.

### 시장별 공식 데이터 경로 병렬 재검토 — 2026-11-26

- **코인 Bitget:** 공식 설명은 다수 자료 범위를 2018-01부터라고 표기하지만, 거래소 현물 출범은 2018-07, USDT-M 선물은 2019-05다. 따라서 perpetual R43의 2018 구간을 충족하지 못하고, 현물도 2018 전체를 채운다고 보장되지 않는다. 약관상 개인·비상업 내부사용 문구와 저장·복제 제한이 함께 있어 과거 자료의 로컬 보관 허용을 확정할 수 없다. API의 1h 이력 범위 및 월별·고정 코호트 연속성도 G 근거가 아니다. [공식 다운로드 문서](https://www.bitget.com/legacy-docs/uta/data-download-center), [거래소 연혁](https://www.bitget.com/activity-hub/8thanniversary), [공식 API 문서](https://www.bitget.com/docs/catalog/classic-contract-market/classic-contract-market), [이용약관](https://www.bitget.com/support/articles/360014944032-terms-of-use/). API·다운로드·계정·키는 사용하지 않았다.
- **미국 주식 Tiingo:** 공식 약관의 2026-11-05 개정본은 free/Starter/Trial 사용자가 Tiingo 자료와 파생 결과를 영구 저장·보관·백업하는 것을 금지하고, 프로세스 종료 전 삭제되는 비영구 캐시만 허용한다. 이 프로젝트의 지속 저장·재현 연구와 충돌하므로 무상 경로에서 제외한다. 유료 Power는 별도 승인 없이 선택하지 않는다. 티커 목록도 완전한 PIT·상폐 최종 회수 패널을 입증하지 않는다. [약관](https://www.tiingo.com/tos/), [가격 안내](https://www.tiingo.com/about/pricing), [EOD 문서](https://www.tiingo.com/documentation/end-of-day), [심볼 문서](https://www.tiingo.com/documentation/appendix/symbology). 계정·토큰·API·다운로드는 사용하지 않았다.
- **국장:** KRX 상장폐지 시세 화면은 일별 OHLCV와 상폐일·사유 필드를 보이지만, 전체 기간·상폐 종목 완전성·회수대가·장기 보관과 재백테스트 권리를 입증하지 않는다. 상장 종목 API는 기준일자별 기본정보이고 키가 필요하며, KSD 발행정보는 상장·상폐 보조자료이지 가격 패널이 아니다. 공공데이터포털의 이용허락 유형 변경 공지는 2026-12-17 시행 예정이므로 현재 권한으로 간주하지 않는다. 그 날짜 이후에도 PIT·상폐 가격·회수대가는 별도 검증해야 한다. [KRX 상장폐지 시세](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp), [상장종목 API](https://www.data.go.kr/en/data/15094775/openapi.do), [주식발행정보 API](https://www.data.go.kr/data/15043423/openapi.do), [시행일 공지](https://www.data.go.kr/bbs/ntc/selectNotice.do?originId=NOTICE_0000000005172). API·키·가격행은 접근하지 않았다.
- **판정과 다음 행동:** 세 경로 중 새로 발견된 자료는 어느 것도 현재 무료·권리·범위·PIT·연속성 게이트를 함께 통과하지 못했다. 그러므로 후보는 코인 0/2, 국장 0/2, 미장 0/2다. 한국 공공 API 이용조건은 2026-12-17 이후 공식 문서만 다시 확인한다. 코인에서는 이미 검토한 Bitfinex 내부용 무료 경로의 월별 자산 범위 및 2018/2022 coverage를 계속 문서로 좁힌다. 미장 무상·지속저장 허용 출처가 나오기 전까지 로컬 보유 주식자료를 실험 입력으로 승격하지 않는다. 가격 데이터·API 호출·계정·키·구매·장부 기록은 이번 재검토에서 하지 않았다.

### Bitfinex Terminal 범위 재검토 — 공식 문서만 사용 — 2026-11-26

- Bitfinex Terminal의 공식 README는 캔들·체결·funding 통계 스트림을 무료라고 설명하고, feed 데이터의 내부 목적 사용권을 약관에 명시한다. 다만 feed 구독으로 약관에 동의하는 binding agreement가 시작된다고 문서가 직접 적는다. [Terminal 안내](https://github.com/bitfinexcom/bitfinex-terminal), [약관](https://github.com/bitfinexcom/bitfinex-terminal/blob/master/terms-of-use/README.md).
- 공식 예시는 BTCUSD candle query가 2018-10 구간까지 조회되는 형식임을 보여줄 뿐, 고정 코호트·월별 지속성이나 2022년 동일 범위를 입증하지 않는다. REST candle 역사 endpoint의 공식 client 문서는 조회 최대 1,000건을 설명한다. [공식 예제](https://github.com/bitfinexcom/bitfinex-terminal), [Bitfinex 공식 API client 문서](https://github.com/bitfinexcom/bitfinex-api-go/blob/master/v2/rest/candles.go).
- Bitfinex는 별도 파생 거래 플랫폼을 2019년에 출시했다고 공식 회고에서 명시한다. 그러므로 Bitfinex 파생 캔들을 2018년 perpetual 약세장 표본으로 쓸 수 없다. Spot 캔들은 별도 전략으로만 다룰 수 있으며, 자체 2018/2022 PIT 유니버스 및 실제 연속성을 따로 입증해야 한다. [Bitfinex 2019 회고](https://blog.bitfinex.com/announcements/bitfinex-2019-a-year-in-review/).
- 이 경로는 개인 내부용 무료 spot history 후보지만, 현재 증거로는 범위 게이트가 닫혀 있다. Dazaar/P2P 구독, 약관 동의, API·가격 요청은 하지 않았다. Bitfinex도 지금 후보 수를 바꾸지 않는다: 코인 0/2.

### Binance Spot 로컬 범위 메타데이터 재검증 — 2026-11-26

- 저장소 내부 `trading_data/external/crypto/binance/spot_klines_1m/`의 폴더명·월별 파일명만 세었다. 33개 symbol directory가 전부 `USDT` quote 형식이며, 2018 전체 12개월 파일은 4자산, 2022 전체는 23자산, 양 연도 모두 12/12인 공통 자산은 4개(`BNB/BTC/ETH/LTC` USDT)다. Parquet 본문과 가격행은 열지 않았다.
- 따라서 다른 quote pair로 보유분을 늘리는 우회 경로는 이 local archive에 없다. 30자산 G gate를 4개로 줄여 백테스트하거나 USDT quote를 결과 확인 뒤 변경하지 않는다. 관련 파일명 대사 시 디스크 가용량은 48 GiB였고 40 GiB 안전 여유 조건은 유지됐다.
- 2018/2022 고정 30자산 spot strategy route는 현재 로컬 자료로 닫혀 있다. 이를 다시 열려면 사전 고정한 추가 공식 pair/venue mapping, 이용권 및 source continuity가 각각 입증돼야 한다. 이 재대사는 데이터행·장부행 접근이나 데이터 변형을 포함하지 않았다.
