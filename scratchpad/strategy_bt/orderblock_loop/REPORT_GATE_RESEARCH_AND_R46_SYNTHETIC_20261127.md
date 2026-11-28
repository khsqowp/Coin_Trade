# 데이터 권리 게이트 및 R46 합성 검증 기록

작성일: 2026-11-27 (Asia/Seoul)
범위: 고정된 연구 조건 유지. 시장 데이터 다운로드, 가격 행 열람, `TRAIN_TRIALS.csv` 열람, 백테스트 실험은 하지 않았다.

## 저장 경로 통제

- `AGENTS.md`, `CLAUDE.md`, `CODEX.md`의 최상위 규칙에 연구 코드·데이터·캐시·로그·임시 파일·보고서를 `/Users/user/CODE/Coin_Trade/` 내부에만 저장하고, 데이터는 `/Users/user/CODE/Coin_Trade/trading_data/`만 사용하도록 적혀 있음을 확인했다.
- `git diff --check -- AGENTS.md CLAUDE.md CODEX.md` 통과. 기존 수정은 보존했고 commit/push는 하지 않았다.
- 금지된 외부 경로를 조회하지 않았다. 허용된 현재 기록만으로는 외부 경로에 파일을 만든 주체를 확인할 수 없다. 작성자를 찾기 위한 금지 경로 조사도 하지 않는다.

## 코인: Binance Vision 접근 게이트

- Binance Vision 약관은 개인 비상업적 용도 중 알고리즘 과거 백테스트를 허용 용도로 열거한다. 동시에 약관은 Binance 이용약관에 종속되며, 데이터에 접근하거나 접근을 시도하면 약관 동의로 간주한다고 밝힌다. 공식 README는 월별 공개 파일의 GET 다운로드 방식을 안내한다. [Vision Dataset Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md), [공식 데이터 저장소 README](https://github.com/binance/binance-public-data)
- 사용자의 연구 목적은 개인 백테스트라고 전달되어 있으나, 실제 거주 지역과 Binance 이용약관상 자격은 확인되지 않았다. 이 환경에서는 사용자 확인 전 실제 ZIP GET을 하지 않는다. 다운로드 요청·계정·키·S3 목록/HEAD 요청은 없었다.
- 기존 고정 코호트와 threshold는 그대로 유지한다. 다운로드 후 용량·요청 수·체크섬 검증 범위를 포함한 재현 가능한 데이터 사전등록을 먼저 확정해야 한다.

## 한국 주식: 새 공식 경로 조사

- 코스콤 DATAMALL은 KOSPI 1975년~, KOSDAQ 1996년~ 일별 과거정보와 기업조치 반영 수정주가, 사용자 PC 저장·분석 기능을 소개한다. 그러나 공개 설명에서 상장폐지 전체의 연속 가격과 최종 회수 대가, 날짜별 전체 유니버스, 개인 로컬 반복 백테스트 및 장기보관 권한은 확인되지 않는다. 서비스는 데이터 구매 경로로 소개된다. [코스콤 DATAMALL 소개](https://www.koscom.co.kr/portal/main/contents.do?menuNo=200580), [상품 목록](https://datamall.koscom.co.kr/kor/main.do), [사용자 저장·분석 설명](https://www.koscom.co.kr/portal/bbs/B0000037/view.do?menuNo=200433&nttId=714)
- 따라서 무료·권리명확·완전성 조건을 충족하는 새 경로로 인정하지 않는다. 구매·문의·계정·다운로드를 하지 않았다.

## 미국 주식: 새 공식 경로 조사

- SEC EDGAR 공개 제출자료는 복사 가능한 공식 기록이지만 일별 OHLCV와 날짜별 전체 투자 가능 유니버스를 제공하지 않는다. Nasdaq Daily List는 상장·삭제 등의 이력 일부에 가깝고 Nasdaq Data Link에서 유료 상품으로 표시되며 가격 및 최종 정산 대가를 채우지 못한다. NYSE Daily TAQ는 거래·호가 및 심볼 정보를 제공하지만 기간별 데이터 라이선스가 필요하다. [SEC 사이트 이용 정책](https://www.sec.gov/files/privacy.htm), [SEC EDGAR API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), [Nasdaq Data Link 목록](https://data.nasdaq.com/databases/NDL), [Nasdaq 필드 사양](https://www.nasdaqtrader.com/content/technicalSupport/specifications/dataproducts/dlcompletespec.pdf), [NYSE Daily TAQ 사양](https://www.nyse.com/publicdocs/nyse/data/Daily_TAQ_Client_Spec_v4.3.pdf)
- 세 조건(상폐 포함 가격·최종 대가, 시점별 전체 유니버스, 개인 로컬 보관·가공 권리)을 함께 충족하는 무료 공식 경로는 확인되지 않았다. 유료 구매·계정·문의·키·데이터 요청은 하지 않았다.

## R46 합성 테스트 — 시장 데이터 미사용

- 테스트 파일: `tests/test_search_crypto_r46_retest_wick_anchored_stop.py`. 러너는 실행하지 않았으며 합성 입력만 사용했다.
- 잘못된 최초 호출은 테스트 import 경로 오류로 끝났다. Python 3.9 호출은 프로젝트의 타입 표기 구문과 맞지 않아 실행되지 않았다. Homebrew Python 3.15에서 실행한 첫 전체 테스트는 12개 중 11개 통과, 1개 `NameError`였다. 독립 코드 검토에서 `_r14_event_record`가 모듈 최상위에 정의돼 현재 코드와 traceback이 일치하지 않음을 확인했고, 같은 통합 테스트 단독 재실행은 통과했다.
- 이어진 전체 테스트는 14개 중 13개 통과, 1개 만료·대체 생명주기 기대치 실패였다. 해당 테스트 단독 재실행 및 같은 명령의 최종 전체 재실행은 각각 통과했고, 최종 전체 결과는 **14/14 통과**였다. 실패가 재현되지 않아 코드 변경은 하지 않았다. 첫 오류와 한 차례 실패는 기록에 남기며, 간헐성의 원인은 확인되지 않았다.
- 재현 명령:
  `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data PYTHONPATH=/Users/user/CODE/Coin_Trade/scratchpad/strategy_bt/orderblock_loop python3.15 -B -m unittest tests.test_search_crypto_r46_retest_wick_anchored_stop -v`
- 이 합성 통과는 시장 성과나 R46의 G 통과 증거가 아니다. 사전등록의 장부 대사·정확한 해시·독립 승인·실데이터 조건은 별도 게이트로 유지한다.

## 판정과 다음 단계

- 현재 인정 후보: 코인 오더블록 0/2, 한국 주식 0/2, 미국 주식 0/2 (총 0/6).
- 다음 작업: 사용자로부터 Binance Vision 접근 동의와 실제 거주 지역/자격을 확인하고, 그때까지 R46의 실험 게이트를 열지 않는다. 한국·미국은 기존에 이미 라이선스된 자료의 존재 여부를 저장소 내 카탈로그에서만 점검하거나, 공개 권리와 완전성을 동시에 입증하는 새 공식 경로를 계속 찾는다. 기준은 완화하지 않는다.

## 2026-11-28 후속: 기존 주식 파일 메타데이터와 R46 승인 상태

파일명·매니페스트 행·파일 메타데이터만 확인했고 Parquet 행은 읽지 않았다.

- 로컬 한국 상폐 가격 파일은 2,345,921행 메타데이터이고 원천 표시는 FinanceDataReader/Naver fchart 조정 가격이다. 데이터 카탈로그는 4,229개 상폐코드 중 1,190개만 가격 응답을 가졌다고 기록한다. [EQUITY_SOURCES.md](/Users/user/CODE/Coin_Trade/data_sources/EQUITY_SOURCES.md)와 `trading_data/external/equities/MANIFEST.csv`의 경로별 설명이다. 네이버 공식 `finance.naver.com/robots.txt`는 모든 경로를 disallow하며, 네이버 검색 수집 정책은 robots.txt 등 보호 장치를 무시한 수집에 책임을 묻겠다고 명시한다. 이 자료는 개인 보유 파일이어도 취득 권리를 확인하기 전 연구 입력으로 사용하지 않는다. [네이버 Finance robots.txt](https://finance.naver.com/robots.txt), [네이버 수집 정책](https://policy.naver.com/rules/search_policy.html)
- 로컬 KRX 상폐목록 파일의 매니페스트는 4,229행이며 FDR `KRX-DELISTING`/KRX KIND를 원천으로 표시한다. 상폐 가격과 PIT 멤버십을 완성하지 못하고, 가격 원천·저장·가공 권리도 별도 확인이 필요하다.
- 로컬 미국 S&P 500 구성 파일은 2,595행, 1996-01-02~2019-01-11 메타데이터를 가진다. 출처는 커뮤니티 `fja05680/sp500`이다. GitHub 저장소는 MIT로 표시되지만 이는 코드와 포함 데이터 각각의 권리를 자동 증명하지 않으며, 미국 종목의 과거 가격·상폐 정산 대가는 별도로 충족되지 않는다. [GitHub 원본 저장소](https://github.com/fja05680/sp500)
- 로컬 Yahoo/yfinance 미국 주식 패널은 manifest상 10,885,803행, 1962-01-02~2026-11-19로 기록되어 있다. 저장소 카탈로그는 Yahoo 패널을 생존 종목 위주로 분류하고 삭제된 종목 가격이 빠졌다고 경고한다. 현재 공개 약관을 통한 장기 로컬 백테스트·보관 권리도 별도 입증되지 않아, 이 패널을 survivorship-free 실험 입력으로 간주하지 않는다.
- 이 파일들로 완전한 국장·미장 실험을 시작하지 않는다. 시장 데이터 행 열람, 수집, 복사, 캐시 작성은 없었다.
- R46 전체 코드셋의 계산된 해시는 `13145f4025f43ac36815925c522cfbc33be765a89012986c36ff809ba0c5bcea`; 사전등록은 `1ea49c574a74e5b3ab3dfee46330f2fa6d1765673a7f6b95a90d82ce6b10983d`, master 사전등록은 `a8b00d3321a9758c1e696c38e089a93a6a0c83f1819baa6140e291b101c44230`이었다. 두 전체 독립 검토 에이전트가 사용량 제한으로 검토를 완료하지 못했다. 이전 단일 검토는 NameError 불일치만 봤으므로 사전등록이 요구하는 해시 고정 2인 승인이 아니다. R46 실험을 실행하지 않는다.
- 공유 장부 메타데이터는 2026-11-27 22:26:59, 76,038,983 bytes였다. 같은 시점의 `lsof`는 출력이 없었지만, 현재 writer 부재나 전체 runner 부재를 증명하지 않는다. 장부 행은 열지 않았다.

## 2026-11-28 후속: R46 최신 스냅샷 재검증

- R46 러너·테스트·사전등록은 이전 해시 이후 수정되어 현재 스냅샷이 달라졌다. 변경 주체는 확인되지 않았으며 추정하지 않는다.
- 현재 R46 code hash: `633100c24d70667b1a43047bcbc3e9325e8ab9d36a7bb773aeb64e9823ad4927`; 현재 R46 prereg SHA256: `b92bc2bc7fb011a8271626b58e22957744b2d780b13e21a2e365544751c63917`; master prereg SHA256: `a8b00d3321a9758c1e696c38e089a93a6a0c83f1819baa6140e291b101c44230`.
- 현재 해시를 테스트 전·후 계산해 동일함을 확인한 상태에서 R46 합성 단위 테스트 **15/15 통과**. 입력은 합성이며 시장 데이터·장부 행 접근은 없다. 이는 이전 14개 테스트 스냅샷의 결과를 대체하는 최신 검증이다.
- 전체 독립 리뷰 2건은 사용량 제한으로 실패했고, 유효한 해시 일치 승인 문서는 없다. 따라서 현재 스냅샷은 사전등록의 두 승인 조건을 충족하지 못하며, 실데이터·장부 접근·R46 runner 실행을 하지 않는다.

## 2026-11-28 후속: R46 재변경 뒤 최신 합성 검증

- 이후 checkout에서 R46 파일의 수정 시각이 2026-11-28 01:35 KST로 바뀌고 코드 해시가 다시 변경된 것을 확인했다. 작성자는 확인되지 않았고 추정하지 않는다.
- 새 현재 스냅샷: aggregate code hash `1a664256865f424677321fbfc2b7d97f28cc1241ec7b1af8dd1862555229f184`; R46 prereg SHA256 `937c216e7bf93b1f8bf42143225f0113b20529941b085bc90dc887abb9556283`; master SHA256 `a8b00d3321a9758c1e696c38e089a93a6a0c83f1819baa6140e291b101c44230`.
- 정적 경로 검토 후 합성 테스트 19/19 통과를 확인했고, 테스트 전후 aggregate code hash가 같았다. 새 테스트에는 data-root containment 검사보다 ledger-path 검사를 먼저 하지 않는 순서 검증이 포함된다. 실험 runner는 호출하지 않았다.
- 두 해시 고정 독립 승인 문서는 여전히 없으므로 실데이터 gate는 닫혀 있다. 최신 코드는 이전 스냅샷과 다른 독립 검토가 필요하다.

## 2026-11-28 후속: 단일 지수 ETF 대체 경로 조사

단일 지수 ETF 실험이 전체 종목 전략의 대체재가 되는지 별도로 검토했다. 판정은 대체 불가다.

- KRX Open API는 KOSPI 지수 및 ETF 일별 시세 자료를 2010년부터 제공한다고 안내한다. 그러나 신청·인증키가 필요하다. 약관은 비상업적 이용을 허용하지만 계약 종료 뒤 자료 사용 및 제3자 제공을 제한하고, 계약 종료 뒤 개인 로컬 장기 보관·반복 연구를 허용하는지 명확하지 않다. [KRX API 서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd), [KRX API 약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp). 신청·키·데이터 접근은 하지 않았다.
- 삼성자산운용 KODEX 200 페이지는 일별 NAV 전체 이력 Excel 제공을 안내하지만, 거래 가격 전체 이력이나 백테스트 보관권은 확인하지 못했다. [KODEX 200 상품 페이지](https://m.samsungfund.com/etf/product/view.do?id=2ETF01)
- 저장소의 KIS cache에는 `KR_069500.csv`, `KR_102110.csv`, `KR_229200.csv`가 있다. 경로와 `KR_069500.csv` 파일 메타데이터만 확인했으며 가격 행은 열지 않았다. 기존 자료를 사용하더라도 KIS 계약의 로컬 보관·반복 백테스트 범위를 확인해야 하며, 이들 ETF만으로는 시장 전체 목표를 충족하지 않는다.
- 미국 FRED S&P 500 지수는 일별 종가이지만 출처가 저작권 있는 S&P Dow Jones이며 최근 10년만 제공된다. 지수 가격은 SPY의 거래 가능한 총수익 이력도 아니다. [FRED S&P 500](https://fred.stlouisfed.org/series/sp500). State Street는 SPY가 1993년 1월부터 거래됐다고 안내하지만, 공식 페이지에서 무료 일별 전체 이력과 개인 보관권을 확인하지 못했다. [SPY 상품 페이지](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-s-p-500-etf-trust-spy)
- 따라서 지수 ETF만 시험하는 방식은 미국·한국 전체 주식 전략 및 미사용 종목군 확인을 대체하지 않는다. 별도 하위 연구로 사전등록하더라도 총 6개 목표 후보의 증거로 세지 않는다.
- 이 조사에서 API 요청, 데이터 다운로드, 계정·키 신청, 공급자 연락은 없었다.

## 2026-11-28 후속: 기존 Binance USDⓈ-M bookDepth의 범위

- 저장소 카탈로그는 Binance USDⓈ-M `bookDepth`를 BTC·ETH 2종, 94개월 파일, 2023-01~2026-11 범위로 기록한다. 자료는 약 30초 간격의 ±1%~5% depth/notional snapshot이다. [CRYPTO_SOURCES.md](/Users/user/CODE/Coin_Trade/data_sources/CRYPTO_SOURCES.md)
- 파일 경로 목록에서 ETHUSDT 월별 Parquet를 확인했지만 파일 본문·행은 읽지 않았다. 이 범위는 2018·2022 구간을 포함하지 않으므로, L2/깊이 정보에 의존하는 별도 OB 전략은 현재의 약세장·벤치마크 게이트를 충족할 수 없다.
- 30초 스냅샷으로 주문별 체결·대기열 변화나 실제 depth replenishment를 입증할 수 있는지는 스키마·시간 연속성 검증 전에는 미확인이다. 현 자료만으로 흡수·재충전 가설의 측정 적격성을 단정하지 않는다. 신규 다운로드나 depth row 열람은 없었다.

## 2026-11-28 후속: R11–R46 가설 공백 지도

기존 오더블록 보고서·사전등록을 행 데이터 없이 대조했다.

- R11–R17, R22, R24–R44의 전략 실험은 선택 기준 미달/반려이며 R18–R20은 진단, R23은 귀속 분석이다. R21만 TRAIN EV +50.55bp, PF 1.548, M2 63.27%였으나 scoreable 표본 196건으로 최소 200에 미달했고 80% M2 기준도 못 넘었다. 4건을 채우려고 필터를 풀거나 재실행하지 않는다.
- R45 OI 축소는 `create_time`·OI 단위·계약 연속성이 미확인이라 미실행이다. R45 동일방향 zone confluence 초안은 R14의 단일 활성 zone lifecycle 변경 위험으로 데이터 전에 막혔다. R46은 현재 합성 15/15만 통과했고 해시 고정 이중 검토는 미완료다.
- 중복되지 않는 다음 OHLCV 아이디어는 (A) 확인봉을 기다리지 않고 4h OB 첫 활성 후 24개 1h봉 동안 midpoint 매수/매도 제한가를 대기하는 passive first-mitigation fade, (B) 4h BOS가 OB를 만든 뒤 다음 4h 시가에 같은 방향 진입하는 OB-birth continuation이다. 둘 다 1개 고정 설정만으로 먼저 가설을 반증한다. 각 실험은 separate event ID와 동일한 보수 비용·체결·funding 규칙을 적용한다.
- (A)는 1h OHLC에서 limit touch와 같은 봉의 stop 순서를 알 수 없으므로 stop-first로 처리하거나 하위 분봉을 사용해야 한다. 체결 대기열 정보가 없으면 단순 touch fill은 체결률 과대추정 위험으로 명시한다. (B)는 완료 BOS 이후 다음 4h open만 사용하고 gap-through-stop은 취소한다.
- 두 전략은 같은 BOS-origin 구역과 심볼을 공유하므로 독립 전략 후보 2개라고 미리 세지 않는다. OOS에서 이벤트 중첩 및 일별 손익 상관을 계산해 같은 상관 군집인지 판정한다. 아직 사전등록·코드·테스트·실행은 하지 않았다.
