# 전략 연구 이어가기 체크포인트 — 2026-11-28 후속

## 결론

현재 검증 통과 후보는 국장 0/2, 미장 0/2, 코인 오더블록 0/2다. 이번 단계는 기존 경로 규칙의 반영 여부와 시장별 실행 가능성 근거를 재확인했다. 신규 백테스트·장부 기록·다운로드는 없으며, 미검증 아이디어를 성과 후보로 세지 않는다.

## 저장 경로 차단

- 현재 작업 디렉터리는 `/Users/user/CODE/Coin_Trade`이며 브랜치는 `main`, HEAD는 `94d2db4f`다. 작업 트리에 이미 252개 변경 항목이 있어 기존 변경은 보존한다.
- `AGENTS.md`, `CODEX.md`, `CLAUDE.md`, `docs/STORAGE_RULES.md` 상단에 거래·시장데이터·백테스트·캐시·로그·임시파일을 이 저장소 안에만 두고, `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 강제하는 조항이 이미 존재한다. 폐기 경로를 확인하거나 위반 작성자를 추적하지 않는다는 조항도 있다. 중복 문구를 추가하지 않았다.
- 해당 지침 및 이어가기 문서의 `git diff --check`는 출력 오류 없이 통과했다. 문서 변경은 이미 작업 트리에 있던 것으로, 이번 단계에서 경로 지침을 수정하거나 커밋하지 않았다.
- 승인된 `ps` 명령행 패턴 조회에서는 연구 runner 일치 항목이 없었다. 뒤이은 `pgrep`는 시스템 프로세스 목록 서비스 오류로 실패했다. `lsof`에는 장부에 대한 `pidinfo`의 `txt` 항목만 관측됐고 append/write FD는 보이지 않았다. 이는 전체 writer 부재의 증명이 아니다. `TRAIN_TRIALS.csv` 행은 읽지 않았다.

## 네 역할 검토 결과

네 개의 독립 읽기전용 검토를 보냈다. 세 역할은 보고를 완료했고, 코인 담당 하나는 저장소 실행 환경을 시작하지 못해 문서 대조를 수행하지 못했다. 실패한 에이전트 결과는 시장 판단 근거로 세지 않는다.

### 국장

- 기존 자료의 이용권, 시점별 유니버스(PIT), 상장폐지 후 최종 회수값, ETF 분배금 반영이 입증되지 않아 실행 적격 후보는 0/2다.
- 검토자가 제안한 고정 ETF 간 126일 상대추세 전환과 KOSPI200 ETF 급락 후 단기 반전은 사전등록용 아이디어일 뿐이다. 기존 ETF 로테이션·GAPDN 계열과 독립인지 추가 확인이 필요하고, 현재 자료로 수익·OOS·비용 후 기대값을 확인하지 못했다.

### 미장

- 기존 미국 일봉 파일의 권리·기업행위 정합성·미사용 OOS와, 전체 종목 PIT 및 상폐값이 확인되지 않아 실행 적격 후보는 0/2다.
- 검토자가 제안한 SPY 갭 하락 후 종가 회복과 SPY 중기 고점 돌파는 신규 가설 초안이다. 단일 SPY는 목표 G의 미사용 종목군 기준을 채울 수 없고, 가격행도 사용권도 검증되지 않아 백테스트하지 않았다.
- 공식 Nasdaq 웹 자료는 개별 종목에 대해 최대 10년 일별 가격·거래량 이력을 안내하지만 완전한 과거 유니버스나 상폐 OHLC를 보증하지 않는다. Nasdaq Data Link의 SHARADAR/SEP는 1998년 이후 상폐 포함 일봉·기업행위 자료를 설명하지만 Premium으로 표시된다. SEC API는 공시·XBRL 자료이며 시세 OHLC를 제공하는 가격 API가 아니다. [Nasdaq 개별 종목 이력 안내](https://www.nasdaq.com/market-activity/quotes/historical), [Nasdaq SHARADAR/SEP 명세](https://data.nasdaq.com/databases/SEP/documentation?anchor=sample-data), [SEC API 범위](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
- HistoricalData.net은 현재 일봉 보관본 가격을 미화 190달러로 표시하고 상폐 종목을 포함한다고 설명한다. 기존 저장 샘플은 형식 검사 자료일 뿐 전체 archive 이용권이나 G 적격성을 제공하지 않는다. 구매 승인 없이 사용하지 않는다. [상품·가격](https://historicaldata.net/), [라이선스·FAQ](https://historicaldata.net/faq.html)

### 코인 오더블록

- 최신 저장소 게이트 보고서상 2018 고정 코호트·펀딩 이력, 전체 writer 안전성, 현재 해시의 독립 승인 및 허용된 장부 분모 대사가 미해결이다. R46는 합성 테스트만 있으며 가격 백테스트를 승인받지 못했다.
- 새 코인 담당 에이전트는 저장소를 열기 전 런타임 시작에 실패했다. 따라서 이번 검토에서 새 가설이나 데이터 적격성을 확인하지 못했다. 기존 R14 계열·R41–R46 결과를 독립 후보로 다시 세지 않는다.
- Binance Vision 현행 공개 약관은 개인 비상업 비생산 역사 백테스트를 허용하지만, 기존 로컬 archive의 취득 시점 권리/provenance가 불명확하고 현물 파일의 2018 완전연도 고정 코호트는 기준 미달이다. 새 자료는 받지 않았다. [Binance Vision 약관](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md)

## 국장 공식 데이터 권리 재확인

금융위원회 주식시세 Open API 페이지는 일별 주식·수익증권 시세 및 OHLCV 항목을 설명하고, 데이터가 공공누리 제4유형(상업적 이용 금지·변경 금지)이며 제3자 무단 제공·재배포가 금지된다고 적는다. 이 조건은 오프라인 전략 연구에서 파생 지표를 만들고 장기 보관하는 권리를 자동으로 입증하지 않는다. KRX OPEN API 약관도 비상업적 이용을 명시한다. 키 신청·API 호출·계정 작업은 하지 않았다. [금융위 주식시세정보](https://www.data.go.kr/data/15094808/openapi.do), [KRX OPEN API 이용약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp)

## 다음 실행 게이트

1. 현재 장부 writer 전체를 일관된 강제 잠금으로 묶고, 장부 읽기·중복 ID 검사·분모 확인·append가 한 임계 구간에 있는지 소스 전수 목록과 동시성 합성 테스트로 입증한다. 정적 파일명 검색이나 순간 `lsof`만으로 완료 처리하지 않는다.
2. 각 실행기의 입력·출력·자식 프로세스·캐시·임시 파일 경로를 개별 감사한다. 정확한 `TRADING_DATA_DIR`와 저장소 내부 파일 생성이 입증되지 않은 실행기는 사용하지 않는다.
3. 시장별 데이터 권리·PIT/상폐·기업행위·연속성 기준을 각각 열 수 있는 무료 공식 경로가 있는지 추가 조사한다. 유료 구매, 인증키 발급, API 사용은 승인된 범위 밖이므로 하지 않는다.
4. 위 게이트를 통과한 시장만 기존에 미실행된 사전등록 가설을 검토하고, 모든 탐색을 장부 분모에 반영한 뒤에만 고정 TEST를 사용한다. 현재 검토된 KR·US 제안은 사전등록/실행되지 않았고 성과 후보가 아니다.

## 공용 writer 잠금 현재 스냅샷 재검사

- 현재 `test_ledger_writer_lock.py`는 고정 함수 목록 외에 `search_crypto` R2–R18의 18개 및 R19/R21–R38의 19개 실행기를 소스 파일 glob으로 찾고, 알려진 장부·시장 데이터 진입 호출 전에 stable process lock을 얻는지 AST로 검사한다. R39/R40, R41–R44, 미국 배치 writer와 helper 자체도 별도 검사한다.
- 정규 가상환경과 정확한 `TRADING_DATA_DIR`로 합성 잠금 시험을 재실행해 **12/12 통과**했다. 기본 macOS Python 3.9는 `research_paths.py`의 `str | None` 타입 문법에서 import 오류가 났다. 정규 저장소 Python 3.15 가상환경으로 재실행했다. 첫 sandbox run의 저장 권한 오류는 canonical `trading_data/cache/orderblock/` 아래 tempfile 생성에 한정됐고, 승인된 저장소 내부 쓰기 권한으로 전체 suite를 다시 실행해 통과시켰다.
- 실제 `TRAIN_TRIALS.csv` 행·실험 입력은 읽거나 쓰지 않았다. 이 12개는 합성 잠금·AST 회귀시험이며 55개 helper 호출 모듈 전체의 완전한 dynamic writer graph, 비협조 writer 부재, ledger 분모 정합성, R46 실행 승인을 증명하지 않는다.
- `trading_data` 볼륨 여유는 시험 전에 50 GiB로 확인돼 40 GiB 최소선보다 높았다. 이는 전략 실행 승인과 무관하다. 프로세스 목록의 후속 `pgrep`는 시스템 서비스 오류로 확인되지 않았고, 현재 writer 부재는 여전히 미확인이다.

## 이번 단계에서 하지 않은 일

백테스트 0건, 공유 장부 append 0건, 가격 데이터 행 열람 0건, 새 데이터 다운로드 0건, 실거래·서버 변경 0건이다. 코인 오더블록 2개와 주식 시장별 2개 목표는 미달이며, 후보 기준을 낮추지 않았다.

## 2026-11-28 후속 레드팀 주장 코드 대조

- 독립 레드팀은 R39/R40이 장부 분모를 공용 잠금 획득 전에 확인하고 나중에 stale 분모를 append할 수 있다고 주장했다. 현재 소스의 append 경로를 직접 대조한 결과, 두 러너 모두 `_durable_append()` 안에서 `locked_append(..., nonblocking=True)`로 잠금을 얻은 뒤 장부 스키마·기존 행 수·동일 round 재등록을 검사하고, 기대 행 수가 다르면 append 전에 거부한다. R39의 `_append()`는 `expected_rows=denominator-1`, `expected_round=ROUND`를 넘기고, R40은 같은 조건을 필수 인자로 넘긴다.
- 따라서 “R39/R40이 stale 분모를 기록할 수 있다”는 주장은 현 코드와 맞지 않는다. 분모는 사전 계산 단계에서 오래됐을 수 있지만, append 시 동일 잠금 아래 최신 행 수가 기대치와 다르면 그 시도는 기록되지 않고 실패한다. 관련 코드: `search_crypto_r39_cross_sectional_ob_breadth.py`의 `_durable_append()`/`_append()`, `search_crypto_r40_ob_shallow_first_retest.py`의 `_durable_append()`/`_append()`.
- 이 정정은 두 실행기의 해당 race 주장에만 적용한다. 현재 전체 writer graph, 이미 실행 중인 비협력 writer 부재, 승인된 ledger 분모, 정확한 R46 해시의 독립 승인 2건을 증명하지 않으며 R46 실행을 허가하지 않는다. 이번 대조에서 `TRAIN_TRIALS.csv`와 가격 데이터 행은 열지 않았고, 테스트·백테스트·파일 다운로드도 하지 않았다.
- R46 사전등록 자체는 단일 TRAIN 진단을 명시하고, 2018/PIT·데이터 권리 게이트가 미해결이므로 이 TRAIN 결과만으로 최종 G 승인을 받을 수 없다고 고정한다. R46는 독립 후보 2개 확보 목표를 대신하지 않는다.
