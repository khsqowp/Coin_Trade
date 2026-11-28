# 데이터 접근 경로 후속 조사 — 2026-11-28

## 결론

무료 공식 자료에서 개인 백테스트용 보관·가공 권한과 완전한 과거 종목군·가격 이력을 함께 입증하는 미국·한국 주식 경로는 이번 확인에서도 찾지 못했다. 데이터 접근 권한과 완전성 게이트는 닫힌 상태다. 기존 원칙을 유지해 유료 구매, 계정/API 키, 기관 문의, 자동 수집, 데이터 다운로드를 하지 않았다.

## 정규 저장 경로 강제

- 모든 거래·시장데이터·백테스트·전략 연구의 코드, 원본, 캐시, 로그, 임시파일, 보고서는 `/Users/user/CODE/Coin_Trade/` 안에서만 생성·수정한다.
- 가격 데이터 루트는 `/Users/user/CODE/Coin_Trade/trading_data/` 하나다. 모든 연구 실행과 자식 프로세스에는 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 명시한다.
- 실행 전에 현재 작업 디렉터리, 입력·출력·캐시·로그·임시 경로 및 fallback을 확인한다. 출력 경로를 저장소 내부로 고정할 수 없으면 실행하지 않는다.
- 저장소 밖 기록이 의심돼도 그 위치를 조회·열람·검색·이동·삭제하지 않는다. 작성자 판단은 저장소 내부에 이미 존재하는 허용된 기록만 근거로 삼고, 근거가 없으면 식별 불가로 남긴다.
- 위 규칙이 `AGENTS.md`, `CODEX.md`, `CLAUDE.md` 모두에 있는지 필수 문구 기준으로 확인했다: 각 문서 4/4 통과. 규칙 문서화는 파일시스템 수준 차단을 대신하지 않으므로, 각 실행의 경로 사전 검증을 계속 적용한다.

## 이번 공식 주식 자료 확인

### 한국

- KRX 상장폐지종목 시세 화면은 상장폐지일·사유와 일별 OHLCV 항목을 노출한다. 이 화면만으로 전체 상장폐지 종목의 가격 구간, 최종 회수액, PIT(당시 상장 종목군) 전체를 입증하지 못한다. KRX 약관은 자동화 수단을 이용한 무단 수집·복제를 제한한다. [KRX 상장폐지종목 시세](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp), [KRX Data Marketplace 이용약관](https://data.krx.co.kr/contents/MMC/COMS/client/MMCCOMS002_S1.cmd?type=P)
- 금융위원회의 주식시세 API는 실시간 시세 서비스로 표시된다. 데이터 이용 허락은 공공누리 제4유형 조건(제3자 권리 포함, 비영리, 변경 금지)과 함께 검토해야 하며, 과거 일별 가격 수집·가공 권한을 입증하지 않는다. [공공데이터포털 주식시세 API](https://www.data.go.kr/data/15094808/openapi.do)
- 주식발행정보 API는 상장·상장폐지 일자 같은 사건 정보에 도움을 줄 수 있지만 가격 이력을 제공하지 않는다. 안내된 원천기관 이용계약 조건도 별도 확인이 필요하다. [공공데이터포털 주식발행정보 API](https://www.data.go.kr/data/15043423/openapi.do)
- 한국투자증권 Open API 안내는 시세수신 기능과 신청 절차를 제공하고 API 별도 이용료가 없다고 설명한다. 무료라는 표시는 신청·키 발급 금지, 데이터 재배포·장기보관 권리, 상장폐지 PIT 완전성을 대신하지 않는다. 신청이나 호출은 하지 않았다. [한국투자증권 Open API 안내](https://securities.koreainvestment.com/main/customer/systemdown/OpenAPI.jsp)

### 미국

- Nasdaq의 종목별 공개 가격 자료는 최대 10년 범위로 안내된다. 이 안내는 상장폐지 종목 포함, 전체 과거 PIT 종목군, 자동 수집·장기 보관 허가를 입증하지 않는다. [Nasdaq Historical Data](https://www.nasdaq.com/market-activity/quotes/historical)
- SEC 제출 자료는 기업행위·최종 대가 조사에 일부 쓸 수 있지만, 전체 가격 이력과 과거 종목군을 제공하는 가격 패널은 아니다. NYSE TAQ는 유료 상품이며 사용자 지출 제한을 유지했다. [SEC EDGAR API 안내](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), [NYSE TAQ Closing Prices](https://www.nyse.com/data-products/catalog/taq-nyse-closing-prices)
- 유료 Sharadar/Zacks 상품은 가격·상장폐지 범위를 더 넓게 설명하지만, 가격 확인이나 구매를 진행하지 않았다. [Sharadar Equity Prices](https://data.nasdaq.com/databases/SEP/documentation), [Zacks Historical Daily Maintenance](https://data.nasdaq.com/databases/ZHDM)

## 결과와 한계

- 검증된 전략 후보 수는 코인 0/2, 한국 0/2, 미국 0/2로 유지한다. 데이터 권리·완전성 자료 조사는 전략 성과 검증이 아니다.
- 현재 대화의 저장소 증거만으로 저장소 밖 생성의 작성자를 식별하지 않았다. 금지 위치에 접근하지 말라는 지침을 지켰다.
- 이 보고서는 법률 의견이 아니다. 약관·상품 안내에서 개인용 백테스트 권한이 명시적으로 확인되지 않는 자료는 보수적으로 사용 보류로 둔다.
- 파일을 추가했으며 외부 데이터 파일, API 키, 계정, 다운로드, 백테스트, 장부 행 접근, 장부 기록, 커밋·푸시는 하지 않았다.

## 다음 단계

1. 이미 보유한 자료는 각 출처·취득 경로·이용권·상장폐지/PIT 범위가 내부 manifest나 기존 문서에서 입증되는지 메타데이터 수준으로 분류한다. 가격 행과 `TRAIN_TRIALS.csv` 행은 별도 사용자 승인 전까지 열지 않는다.
2. 입증 가능한 데이터에 한해 사전등록된 실험 계획을 계속 검토한다. 가격 행 접근이나 실행이 현행 경로·권리·승인 규칙과 충돌하면 실행하지 않고 정확한 차단 원인을 기록한다.
3. 닫힌 게이트를 열기 위한 다음 유효 경로는 사용자가 이미 보유한 명확한 라이선스 자료의 내부 경로 제공, 또는 별도 사용자 승인 후의 합법적 이용권 확보 절차다. 유료 구매·대외 문의·계정/API 키 발급은 자동 진행하지 않는다.

## 추가 대체자료 조사 — 미국 S&P 500 공개 저장소

공개 GitHub 저장소 `Johnbrick123/sp500-data`를 대체자료 후보로 검토했다. 저장소 설명은 1970년 이후 시점별 S&P 500 구성과 가격을 내세우며 약 1,895개 종목, 1970년부터의 구성일을 주장한다. 그러나 아래 이유로 현재 하네스에 쓸 수 있는 권리·품질 게이트를 통과하지 못했다.

- README는 1996년 이전 가격에 CRSP 자료를 사용하고, 가격·배당 검증에도 CRSP를 쓰며, Yahoo·Tiingo·Quandl WIKI·아카이브 자료를 결합했다고 밝힌다. 데이터의 공개 배포가 원천 데이터의 재사용·로컬 보관 권한을 부여한다는 근거는 제시되지 않았다.
- README에 데이터 라이선스 문구가 없고, 저장소의 라이선스 파일은 이번 웹 확인에서 열리지 않았다(HTTP 503). 따라서 데이터 라이선스가 없다고 확정할 수는 없지만, 허용된다고 간주할 근거도 없다.
- 전 시장 PIT 종목군이 아니라 S&P 500 구성 종목군이다. 현재 KR/US 사전등록의 코호트·미사용 종목 검증 요구를 대체할 수 있다고 입증되지 않았다.
- 저장소 설명 자체가 2025–2026년 NYSE 배당의 독립 검증 공백과 일부 인수 종목의 단일 출처 의존을 인정한다. 2018·2022·장기 연도, 심볼 재사용, 상장폐지 종료 및 기업행위의 독립 대사를 별도 수행해야 한다.

공식 저장소 페이지의 데이터 범위와 출처 설명은 [README](https://github.com/Johnbrick123/sp500-data/blob/main/README.md), 공개 스냅샷 목록은 [GitHub Releases](https://github.com/Johnbrick123/sp500-data/releases)에서 확인했다. 원격 parquet는 열거나 내려받지 않았고, 계정·키·API도 사용하지 않았다. 현 상태 분류는 `공개 열람 가능 / 데이터 재사용 권리 미확인 / 전시장 코호트 아님 / 미사용`이다.

## Nasdaq Data Link WIKI 공개자료 확인

Nasdaq Data Link의 WIKI Prices 공식 상품 설명은 이를 커뮤니티가 수집한 미국 주식 일별 가격·배당·분할 자료라고 설명하고, 데이터가 public domain으로 공개됐다고 명시한다. 같은 안내는 2018-04-11 이후 커뮤니티 유지보수가 중단됐고 투자·분석용 사용을 권하지 않는다고 적는다. 설명 페이지에는 로그인 없이 전체 파일을 받는 절차가 표시되지 않고, API·export 예시에는 계정 인증이 요구된다. [Nasdaq Data Link WIKI Prices](https://data.nasdaq.com/databases/WIKIP)

- 공식 설명의 “public domain”은 WIKI 자체 데이터 권리에 대한 긍정 근거로 기록한다. 그러나 공개된 GitHub 재배포본이 실제로 해당 WIKI 원본과 일치하는지, 그 mirror 안의 다른 출처 데이터 권리까지 정리됐는지는 증명하지 않는다.
- 이 자료는 2018년 이후 업데이트되지 않았으므로 고정 평가에 필요한 2022년 약세장 자료를 제공하지 않는다. 공식 안내도 투자·분석 사용을 권하지 않는다. 따라서 단독으로는 현재 미국 전략 사전등록의 전체 기간·2018/2022·완전한 PIT 가격 게이트를 충족하지 못한다.
- 계정 로그인이나 API 인증이 없는 적법한 원본 접근 경로 및 동일 코호트·상장폐지·기업행위 완전성이 확인되지 않았으므로 파일 접근·다운로드·백테스트는 하지 않았다. 현 판정은 `권리 문구 일부 확인 / 데이터 접근·완전성 미충족 / 미사용`이다.

## 암호화폐 공식 아카이브 후속 조사

### Kraken

- Kraken 공식 OHLCVT archive는 각 거래쌍의 첫 거래부터 2026-09-30까지 1m·5m·15m·1h·4h·12h·1d 봉을 CSV로 제공한다고 안내한다. 거래가 전혀 없던 구간은 행을 생략하므로 빈 봉과 데이터 누락을 구분해야 한다. 전체 파일은 약 2GB 조각 여러 개로 제공된다. [Kraken OHLCVT archive](https://support.kraken.com/ca/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data)
- Kraken의 공식 time-and-sales 자료도 모든 거래쌍의 거래 이력을 첫 거래부터 2026-09-30까지 제공한다고 안내한다. 이는 체결 자료이지 과거 호가창/L2가 아니다. [Kraken trade archive](https://support.kraken.com/in/articles/360047543791-downloadable-historical-market-data-time-and-sales-)
- pair별 2018·2022 월별 연속성, 고정 30자산 코호트 커버리지, 상장폐지/거래중단 처리, 개인 백테스트용 장기 저장 권리는 확인되지 않았다. 후속으로 Kraken 공식 Global Terms도 확인했다. 이 약관은 브라질·캐나다·EEA 거주자를 제외한 사용자에게 적용된다고 설명한다. 약관은 플랫폼 콘텐츠 사용을 제한적·취소 가능하게 허용하고 개인 이익을 위한 사용으로 제한하며, 다른 목적은 사전 허가를 받게 한다. 별도로 자동화·스크립트 등을 이용한 데이터 추출을 금지한다. [Kraken Global Terms](https://www.kraken.com/legal/global-terms)
- 공개 OHLCVT 페이지는 직접 다운로드 파일을 제공하고 코드에서 사용할 수 있다고 설명하지만, Global Terms가 개인 로컬 백테스트용 장기 보관·반복 처리까지 명시적으로 허용한다고 단정할 수는 없다. 공개 다운로드 페이지와 일반 약관의 범위가 이 사용을 분명히 보장하는지 확인되지 않아 보류한다.
- 따라서 Kraken은 향후 pair 목록·월별 존재를 메타데이터만으로 조사할 가치가 있는 보류 경로다. 권리와 데이터 범위를 통과하기 전까지 내려받거나 시험에 사용하지 않는다.

### Binance 대체 quote

- Binance 공식 공개 데이터 README는 월별·일별 파일이 있고 “모든 심볼 지원”이라고 설명하며, `ADABKRW` 월별 현물 파일 URL을 예시로 든다. 이는 archive 구조가 여러 quote를 지원한다는 근거이지, 고정 코호트의 특정 quote pair가 2018·2022 전 기간에 존재한다는 근거는 아니다. [Binance Public Data README](https://github.com/binance/binance-public-data/blob/master/README.md)
- 대체 quote별 고정 코호트 coverage matrix는 아직 없다. 다른 quote를 조합해 BTC 성과를 만들려면 변환 가격, 동기화, benchmark와 pair 생존 처리 방식을 먼저 별도 사전등록해야 한다. 지금 결과를 보완하려고 quote를 바꾸거나 혼합하지 않았다.

### Kraken 전체 아카이브 저장 사전조건

- 저장소가 올라간 파일시스템의 현재 가용 공간은 `df -h .` 기준 50 GiB다. 연구 작업은 가용 공간이 40 GB 미만이면 중단해야 한다.
- Kraken은 OHLCVT 전체 파일을 약 2 GB씩 5개 조각으로 나눠 제공한다고 안내한다. 조각을 합치고 ZIP을 풀려면 다운로드 크기 외에 추가 공간이 필요하지만, 공식 체크섬 문서에는 파일 크기가 적혀 있지 않다. 실제 압축 해제 크기와 pair별 선택 추출 가능성도 확인되지 않았다. [Kraken OHLCVT archive](https://support.kraken.com/ca/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data), [published part checksums](https://assets.kraken.com/marketing/institutions/OHLCVT_Full_PARTS_SHA256SUMS.txt)
- 현재 여유 공간에서 전체 조각과 재조립·압축 해제 파일을 동시에 보관하면 40 GB 여유 기준을 지킬 수 있다고 입증할 수 없다. 따라서 다운로드를 시작하지 않았다. 이 판정은 이용권 판정과 별도다.
- `trading_data/`가 Git에서 제외되는 경로임을 `.gitignore` 규칙으로 확인했다. 예상 경로는 사전 검토만 했고, Kraken 데이터 디렉터리나 파일은 만들지 않았다.
- Binance Vision 공식 디렉터리 경로 네 개를 공개 웹 도구에서 직접 열 수 없었다. 이 실패는 해당 ZIP 파일이 없다는 증거가 아니며, quote별 월간 존재 행렬도 아직 작성되지 않았다. HEAD/object coverage 확인 없이 대체 quote의 자료 완전성을 주장하지 않는다.

## 2026-11-28 후속 확인 — 공개 메타데이터 접근과 한국 무료 API

- 고정된 Binance preregistration에서 허용한 첫 `XRPBTC` 2018-01 ZIP sibling checksum URL에 대해 HTTPS HEAD를 한 번 시도했다. 실행 결과는 DNS 이름 해석 실패(`curl: (6) Could not resolve host`), HTTP 상태 `000`, 본문 0바이트였다. 명령은 정확한 `TRADING_DATA_DIR`를 전달했고 응답 파일·로그·캐시·임시 파일을 만들지 않았다. 사전등록 규칙에 따라 재시도하지 않았다. 이는 객체의 존재·부재를 판정하지 못한 `unverified`이며, 전체 29심볼 coverage 조회를 시작하지 않았다.
- 공공데이터포털의 금융위원회 `주식시세정보`(15094808)는 KRX 상장 주식의 시가·종가·고가·저가·거래량을 종목 및 기준일자로 조회하는 무료 REST API라고 명시한다. 날짜 범위 검색 필드도 있으나, 공개 설명에는 과거 보유 기간·상장폐지 종목 포함 범위·시작 연도·시계열 완전성이 제시되지 않는다. 호출에는 포털 발급 `serviceKey`가 필수다. 라이선스는 제3자 권리 포함 공공누리 제4유형(출처표시·비영리·변경금지)이고, 제3자 무단 제공·재배포를 금한다고 명시한다. 전략 백테스트에 필요한 데이터 가공·장기 로컬 보관의 허용 범위는 이 설명만으로 확정되지 않는다. [공공데이터포털 금융위원회_주식시세정보](https://www.data.go.kr/data/15094808/openapi.do), [공공누리 제4유형](https://www.kogl.or.kr/info/licenseType4.do)
- 따라서 이 API는 새로 확인된 공식 무료 조사 경로지만, 현재의 PIT·상폐·2018/2022 연속성·이용권 게이트를 닫지 못한다. 본 조사에서는 계정·인증키를 신청하거나 API를 호출하지 않았고 데이터를 취득·가공하지 않았다. `KRX상장종목정보`(15094775)는 기준일자별 상장 종목 기본정보를 제공하지만 역시 제4유형이며, 가격·상폐 시계열을 대신하지 않는다. [공공데이터포털 금융위원회_KRX상장종목정보](https://www.data.go.kr/data/15094775/openapi.do)
- 공식 Binance 저장소의 2026-08-26 Vision Dataset Terms는 비상업적 사용에 개인 비생산 알고리즘 역사 백테스트를 명시적으로 허용하고, 다운로드·캐시·조회 시 해당 약관과 CC BY-NC-SA 4.0 적용을 규정한다. 저장소 issue #481에는 Spot archive의 계정/KYC 적용 여부를 공식적으로 묻는 질문이 계속 열려 있고, 본문에는 유지관리자 확답이 없다. 이는 데이터의 개인 연구 이용 허용 조항과 별개인 익명 접근 요건의 미확인 사항이다. 현재 preregistration이 허용한 URL HEAD가 DNS 단계에서 실패했으므로 이 쟁점은 데이터 접근으로 해결하지 않았다. [Vision Dataset Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md), [공식 저장소 issue #481](https://github.com/binance/binance-public-data/issues/481)
- 미국 무료 대안 조사에서 HF Data Library의 자체 안내를 확인했다. 1,253개 IEX 거래소 주식·ETF의 1분 OHLCV를 2022-03-07부터 제공하고, 해당 제공자는 compilation/documentation에 CC BY 4.0을 표시한다. 그러나 제공자의 2026-10-10 Terms는 자료를 academic/educational research에 한정하고 trading/investment decision의 기초로 삼거나 실제 자금에 쓰일 전략을 만들고 보정하는 것을 금지한다. 동시에 IEX 원천 약관은 데이터를 거래 결정의 기초가 아닌 참고 정보라고 제한하며, 제공자 약관은 시장 전체가 아니고 survivorship bias가 없다고 보장하지 않는다고 명시한다. 따라서 이 사용자의 수익 전략 후보 목표에는 사용할 수 없고, 2018 기간·전체 시장 PIT 조건도 충족하지 않는다. 홈페이지는 기본 다운로드에 계정이 필요 없다고 적지만 이용약관은 다운로드에 계정이 필요하다고 적어 접근 절차도 상충한다. 계정 생성·API키 발급·다운로드는 하지 않았다. [HF Data Library 범위 안내](https://hfdatalibrary.com/), [HF Data Library 이용약관](https://hfdatalibrary.com/pages/terms), [IEX Historical Data Terms](https://www.iex.io/legal/hist-data-terms)
- AWS Marketplace의 AlgoSeek 무료 2020년 월간 OHLC 표본도 확인했다. 표시는 무료지만 단일 월만 제공하고 구독 시 공급자 EULA 동의가 필요하며 추가 AWS 인프라 비용이 생길 수 있다고 명시한다. 2018/2022 완전성·PIT·상폐 결말을 제공하지 않고, 계정·구독·비용 금지와도 맞지 않아 신청하지 않았다. [AWS Marketplace AlgoSeek sample](https://aws.amazon.com/marketplace/pp/prodview-mzop6wylx3zme)
- **새 미국 후보 경로 — GetMarketHistory `stocks/us`:** 공급자 문서는 미국 consolidated-tape OHLCV를 2016년 1월부터 제공하고, 상폐/비활성 심볼의 전체 이력을 보유한다고 설명한다. 2016년 이후 분할·배당·심볼변경·합병 등의 corporate action도 별도 제공한다. 현재 이용약관(2026-11-23)은 받은 자료를 내부 연구·백테스트에 저장·분석하고, raw series를 재구성할 수 없는 파생 결과를 만들며, 무료 계정 종료 후에도 적법하게 받은 데이터를 계속 쓰는 권리를 명시한다. 다만 제공자 스스로 누락된 퇴출 기업을 계속 야간 backfill 중이라고 밝혀 전체 PIT 유니버스와 상폐 종결값 완전성은 아직 증명되지 않았다. 데이터는 보정되지 않은 원시 시세이고 정확성·완전성 보증도 없다. [미국 주식 데이터 범위](https://getmarkethistory.com/docs/guides/historical-stock-market-data/), [이용약관](https://getmarkethistory.com/docs/terms), [corporate actions](https://getmarkethistory.com/docs/corporate-actions)
- 이 경로의 최근 100개 봉 또는 비로그인 최근 2년 요청으로는 2018년 구간을 채울 수 없다. 전 기간 1h 이상 바는 월 250,000개 무료 allowance가 있는 계정·API key 경로로 안내된다. 이는 잠재적으로 2018/2022를 포함할 수 있는 새 무상 데이터 경로지만, 현재 계정·key/API 요청은 별도 승인 없이 만들지 않는다. 월 allowance가 고정 cohort 요구량을 충족하는지도 미확인이다. 업체의 coverage 화면은 약 18.2K ticker를 보여주나, 이 목록 자체가 기준시점별 PIT membership이나 상폐 종결값을 증명하지 않는다.
- 저장소 내부 spot manifest의 메타데이터만 고정 CMC 2018 상위 30자산/USDT quote 등록과 대사했다. 33개의 `spot_klines_1m` 심볼 디렉터리 중, preregistration의 30자산에 대응시킨 경로는 BTCUSDT 2018·2022 각 12/12, ETHUSDT 12/12, LTCUSDT 12/12, XRPUSDT 8/12·12/12, ADAUSDT 9/12·12/12, BCHUSDT 0/12·12/12, TRXUSDT와 ETCUSDT 각각 7/12·12/12였다. 고정 30행 기준 양 연도 모두 12/12로 기록된 것은 3/30뿐이며, 이 중 BTC는 benchmark이므로 전략 자산은 2개뿐이다. 매니페스트의 경로·월 파일 수만 읽었고, parquet 존재·내용·체크섬은 검사하지 않았다. 이 spot 목록은 기존 Binance USD-M 선물 결과나 R46 입력을 대체하지 않고, 25/29 소스 게이트도 충족하지 않는다.
- 연구 산출물 후보 수는 이 조사로 달라지지 않았다: 코인 오더블록 0/2, 한국주식 0/2, 미국주식 0/2. 가격 데이터 다운로드·API 호출·키 발급·백테스트·장부 기록은 수행하지 않았다.

## 2026-11-28 후속 확인 — GetMarketHistory 코인 자료 범위

- GetMarketHistory 공개 홈페이지의 crypto 안내는 Binance 현물 20개 주요 페어의 1초 자료를 2017년부터, Binance USD-margined 무기한 선물은 2019년 이후 상장된 종목을 상폐 종목 포함 제공한다고 설명한다. 따라서 미국 주식 경로와 같은 내부 연구 이용권이 적용되더라도, 이 코인 경로는 현재 고정된 30자산 오더블록 코호트의 2018년 약세장 조건을 채우지 못한다. 현물 20페어 수는 고정 코호트 30자산보다 작고, USD-M 선물은 안내된 시작 시점이 2019년이므로 2018 구간을 포함하지 않는다. [GetMarketHistory 공식 홈페이지](https://getmarkethistory.com/)
- 이 범위 안내는 정확한 2018·2022 월별 심볼 목록, 개별 파일 존재, 봉 연속성, 해당 고정 코호트의 PIT 상장/상폐 상태를 증명하지 않는다. 따라서 이를 실제 파일 부재나 모든 데이터의 결손 증거로 확대하지 않는다. 기존 2018/2022·고정 코호트 게이트의 대체 자료로 인정하지 않았다.
- 과거 데이터 전체를 받는 무료 경로는 계정/API key와 월간 250,000개 bar allowance에 연결돼 있다. 계정·키 생성, API 호출, 다운로드는 하지 않았다. [공식 과거 주식 데이터 요청 안내](https://getmarkethistory.com/docs/guides/historical-stock-market-data/), [공식 이용약관](https://getmarkethistory.com/docs/terms)
- 이 경로 추가로 후보 판정은 바뀌지 않는다: 코인 오더블록 0/2, 한국주식 0/2, 미국주식 0/2. 이는 공개 문서 기준 source-scope screen이며, 실데이터 완전성 검증이나 전략 성과 검증이 아니다.

## 병렬 공식 경로 조사 요약

- 한국: KRX 화면은 상장폐지 일자·사유와 일별 OHLCV 필드를 보여주지만, 완전한 PIT 종목군·상폐 후 최종 회수액과 개인 로컬 백테스트 이용권을 동시에 입증하지 못했다. KRX 이용약관은 무단 자동수집·복제를 제한한다. [KRX 약관](https://data.krx.co.kr/contents/MDC/INFO/informationController/MDCINFO003.cmd), [KRX 상장폐지 종목 시세](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp)
- 미국: 무료 공식 자료 가운데 전체 PIT 종목군·상장폐지 가격·최종 기업행위 대가·명시적 연구 이용권을 동시에 갖춘 경로는 확인되지 않았다. WIKI의 public domain 표시는 긍정적인 권리 근거지만 2018년 중단·분석 비권고와 2022 자료 부재가 남는다. SEC 제출자료는 OHLCV 가격 패널을 대신하지 않는다.
- 이 조사는 새 데이터 행이나 실험 결과를 만들지 않았다. 후보 수는 계속 코인 0/2, 한국 0/2, 미국 0/2다.
