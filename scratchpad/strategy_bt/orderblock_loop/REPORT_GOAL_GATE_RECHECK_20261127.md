# 6개 전략 목표 — 현재 게이트 재점검

확인일: 2026-11-27 (Asia/Seoul)
범위: 기존 사전등록·보고서·상태 기록, 공식 거래소/데이터 제공자 문서에 대한 read-only 검토. 이번 검토에서 가격 행, 공유 `TRAIN_TRIALS.csv` 행, API, 다운로드, 계정, 키를 사용하지 않았다.

## 현재 결론

현재 증거로 고정 연구 게이트를 통과한 전략은 **코인 오더블록 0/2, 한국주식 0/2, 미국주식 0/2 — 합계 0/6**이다. 이는 전략이 절대 존재하지 않는다는 뜻이 아니라, 승인 가능한 데이터·권리·PIT 완전성·강건성·포워드 증거를 갖춘 후보가 현재 없다는 뜻이다.

## 코인 오더블록

### 기존 실험 상태

- R39 보고서는 단일 TRAIN 진단에서 M2 66.08%, EV +9.67bp, PF 1.093을 기록했으나 고정 선별선 M2 75%·EV +15bp·PF 1.30에 미달했다고 판정한다. 결과 보고서와 전용 사전등록의 “실행 전 고정” 표기는 서로 다르다. 두 문서를 사후 수정하지 않고, 실행 결과는 결과 보고서에 한정해 인용한다.
- R40 보고서는 4,247 거래에서 M2 58.7238%, EV −22.7497bp, PF 0.8280으로 반려한다. 전용 사전등록은 여전히 실데이터 실행 전이라고 적혀 있어 결과 보고서와 상태 표기가 불일치한다. prereg 원본은 실행 전 스냅샷으로 보존한다.
- R41 결과 보고서는 1,118 거래, M2 63.685%, EV −0.226bp, PF 0.9979로 반려했다고 기록한다. 별도 실행 전 게이트 감사는 실행 전 상태를 기록한다. 파일 메타데이터상 감사 보고서는 13:49:46 KST, 전용 prereg는 13:53:50, 결과 보고서는 13:58:55에 수정됐다. 이 순서는 감사 당시 미실행과 이후 결과 보고서의 시간상 양립 가능성을 보여주지만, 장부 대사 없이 실제 실행을 독립적으로 입증하지는 않는다. 결과 수치는 결과 보고서에 적힌 진술로만 취급한다.
- R42 결과는 M2 61.1426%, EV −21.7163bp, PF 0.8252로 반려됐다. R14 파생 필터이므로 독립 전략 수로 세지 않는다.
- R43은 사전등록·러너·합성테스트 파일만 있고 결과 보고서는 없다. 별도 코드 검토에서 전체 장부 행을 `list(reader)`로 읽는 경로, 독립 리뷰를 증명하지 않는 환경변수 해시 게이트, 검토 전 모듈 import에 따른 `__pycache__` 부작용 가능성이 발견돼 실행하지 않는다.

### 공식 데이터 경로 추가 확인

- Gate 공식 파생 시세 문서는 무인증 캔들 조회를 설명하고 한 요청에 최대 2,000개 봉을 허용한다. 이것은 API 기능 문서이며, 연구용 장기 저장 권리나 2018년 30개 고정 코호트의 연속성을 증명하지 않는다. [Gate 파생 API 문서](https://www.gate.com/docs/futures/api/index.html)
- Gate의 과거 다운로드 안내는 `futures_usdt` 자료 형식에 `trades`, `candlesticks_*`, `mark_prices`, `funding_updates`, `funding_applies`가 있음을 설명하고 2018-01 월간 URL 예시를 보여준다. 예시 URL은 해당 파일이 현재 존재하거나 완전하다는 증거가 아니다. [Gate 공식 과거 데이터 안내](https://www.gate.com/pt/announcements/article/21688/uni%20english%20center%20review)
- Gate 현재 역사자료 화면은 UI 다운로드의 체결·캔들 시작 시점을 2023-01, 오더북 자료를 2021-08로 표시한다. UI 표기와 과거 월별 API 경로 문서는 범위가 다르며, 실제 2018 파일 완전성·동일 심볼 묶음·지역별 이용권을 이번에 확인하지 않았다. [Gate 과거 시세 페이지](https://www.gate.com/ja/developer/historical_quotes)
- Gate Help Center의 2025-08-18 제한지역 안내는 South Korea를 제한지역에 포함하고, Gate가 해당 지역에서 서비스 전체 또는 일부의 이용을 제한·금지할 수 있다고 명시한다. 공개 페이지는 과거자료 다운로드/API가 제한 대상인지 따로 구분하지 않으므로, 한국 거주 사용자가 Gate archive를 이용할 수 있다고 추정하지 않는다. [Gate 제한지역 안내](https://miniapp.gate.com/help/guide/faq/40959/restricted-locations)
- Gate의 유럽 지역 User Agreement는 Gate의 사이트·서비스 자료에 대한 지식재산권을 Gate 또는 공급자에게 두고, 사용권을 제한적·취소 가능·비양도이며 서비스 이용 목적에 한정한다고 적는다. 이 지역별 문서가 한국 이용자에게 적용된다고 단정하지 않으며, 별도 데이터 저장·반복 백테스트 허용도 확인하지 못했다. [Gate EU User Agreement](https://www.gate.com/en-eu/legal/user-agreement)
- 기존 venue 보고서는 Gate 파생 출시가 2018-12, 당시 BTC/USDT 중심이라고 기록하고, 2018 고정 30자산 선물 코호트를 확인하지 못했다. Binance USDⓈ-M은 공식 연혁상 2019년에 시작해 2018년 같은 상품 자료를 제공할 수 없다. 현물이나 거래소를 바꾸면 기존 perp 연구를 대체하지 않는다. [Binance 공식 연혁](https://www.binance.com/en/blog/all/421499824684900979)
- OKX는 Gate보다 데이터 이용권 근거가 명확한 차기 조달 후보다. 공식 2018년 출시·상장 공지에서 BTC와 연말까지 추가된 소수 perpetual 계약이 확인되며, OKX 자료실은 funding 이력을 2022-03, OHLC를 2023-07부터 제공한다고 표시한다. 별도 약관은 개인 전략개발을 위한 보유·사용을 허용하되 제한적·취소 가능한 권리와 완전성 비보증을 둔다. 따라서 권리 문언은 개선됐지만 현재 2018/2022 동시 가격·funding 이력 및 충분한 동일 코호트는 충족하지 못한다. 별도 범위 변경 시 재검토할 후보로만 남긴다. [OKX 출시 공지](https://www.okx.com/pt-pt/help/perpetual-swap-officially-launched-on-okx-website-and-app-12-19-2018), [OKX 공식 자료실](https://www.okx.com/historical-data), [OKX 과거자료 이용약관](https://www.okx.com/en-sg/help/historicaldata-terms-and-conditions)

**판정:** 데이터/API를 조회하거나 내려받지 않았다. Gate archive는 역사자료의 기술적 단서로만 남긴다. 한국 거주자의 서비스 접근 허용 범위, 보관권, 30자산 perp 자료 연속성이 확인되지 않아 실제 입력 후보로 승인하지 않는다. 현재 코인 후보는 0/2다.

## 한국주식

- 금융위/KRX API 이용허락 유형 변경 공지의 시행일은 2026-12-17이며, 확인일 현재 아직 시행 전이다. 변경 뒤에도 KRX 원천권리, 저장·반복 백테스트 권리, PIT 전체 종목군, 가격 연속성, 상폐 후 회수대가가 별도 미해결이다. [금융위 공지](https://www.data.go.kr/bbs/ntc/selectNotice.do?originId=NOTICE_0000000005172)
- KRX 문서는 상장 종목 시세 API와 상장폐지 시세 화면을 안내하지만, 공개 문서만으로 과거 전 종목 OHLCV와 상폐 후 최종 회수액이 완전하다고 확인되지 않는다. [KRX 일별 시세 API](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd), [KRX 폐지종목 화면](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp)
- 기존 KIS cache 및 equities 경로에 가격 파일과 출처명 메타데이터가 있으나 조사 범위의 권리·보관 허가 증빙은 확인되지 않았다. 파일 존재만으로 사용권을 추정하지 않는다.
- 키움 REST 일봉 API는 OHLCV의 기술 경로지만 계좌·로그인·앱키/시크릿·토큰을 요구하고, 공개 문서는 전체 과거기간, 상폐 코호트·최종 회수액, 영구 보관·반복 백테스트 권리를 입증하지 않는다. OpenDART는 기업 사건 공시를 보완할 수 있어도 OHLCV/PIT 전체 구성/회수액을 제공하는 대체 가격자료가 아니다. [키움 일봉 API](https://openapi.kiwoom.com/m/guide/apiguide/07/ka11081), [키움 서비스 안내](https://openapi.kiwoom.com/intro/serviceInfo), [OpenDART 이용약관](https://opendart.fss.or.kr/intro/terms.do)

**다음 점검:** 12월 17일 이후 공식 공지·상품 페이지·약관을 재확인한다. 그 전에 API 키 발급·호출·다운로드를 하지 않는다. 한국 후보는 0/2다.

## 미국주식

- 새로 확인한 Alpaca Basic은 2016년부터의 무료 이력이라는 기술적 단서가 있지만, 공식 문서끼리 무상 SIP 전체시장 접근을 명확히 맞춰주지 않는다. 한 문서는 Basic 및 지연 데이터 제한을 안내하고, 별도 역사 자료 문서는 구독 없이 가능한 feed를 IEX로 한정하며 IEX 거래량 비중을 약 2.5%로 설명한다. [요금·데이터 접근](https://docs.alpaca.markets/us/docs/about-market-data-api), [과거 주식자료 feed](https://docs.alpaca.markets/us/docs/historical-stock-data)
- 이용약관과 고객계약은 개인·비상업 용도를 언급하지만, 저장소의 반복 백테스트를 위한 영구 로컬 보관권과 거래소별 자료 권한을 분명히 보장하지 않는다. API 접근에는 계정과 키가 필요해 생성·호출하지 않았다. [Alpaca 이용약관](https://files.alpaca.markets/disclosures/library/TermsAndConditions.pdf), [고객계약 §30](https://files.alpaca.markets/disclosures/library/AcctAppMarginAndCustAgmt.pdf)
- Alpaca `asof` ticker 이력은 기업명/심볼 변경을 다루는 기능이지 PIT 전체 상장·상폐 회원권을 증명하지 않는다. 상폐 주식의 OTC 거래 데이터나 최종 합병·청산 회수값 완전성도 확인되지 않았다. [Market Data FAQ](https://docs.alpaca.markets/us/docs/market-data-faq), [Broker API FAQ](https://docs.alpaca.markets/us/docs/broker-api-faq)
- Nasdaq WIKI/PRICES는 공식 안내상 3,000개 이상 미국 종목의 일별 가격·배당·분할 자료를 1996년부터 제공했고 공개 도메인으로 풀렸으나, 지원은 2018-04-11 종료됐으며 투자분석용으로 권고되지 않는다. 2022년 포함 장기검증, PIT 전 종목 구성, 상폐 최종 회수액을 입증하지 못하므로 후보 입력은 아니다. 승인된 equities 경로의 무시 파일까지 포함해 파일명만 검색했을 때 `wiki`, `nasdaq`, `prices`, `sharadar`, `alpaca`가 포함된 파일은 없었다. 해당 검색에서는 한국 상폐 OHLC·상장목록 parquet 이름 2개가 보였으나 미국 WIKI 자료로 식별되는 파일은 없었다(가격 내용은 읽지 않음). [Nasdaq WIKI/PRICES](https://data.nasdaq.com/databases/WIKIP)
- Nasdaq US Equity Tick History와 NYSE Daily TAQ는 더 넓은 공식 이력을 설명하지만 구매·라이선스 기반이다. SEC Form 25는 상장폐지 사건 자료일 뿐 OHLCV, PIT 전체 종목 membership, 최종 회수액을 채우지 않는다. [Nasdaq US Equity Tick History](https://www.nasdaq.com/products/data/equities/us-equity-tick-history), [NYSE Daily TAQ](https://www.nyse.com/data-products/catalog/daily-taq), [SEC exchange delistings](https://www.sec.gov/rules-regulations/exchange-delistings)

**판정:** Alpaca는 추가 조사 후보지만 현재 데이터 입력으로 승인할 수 없다. 미국 후보는 0/2다.

## 다음 행동 및 차단 조건

1. 문서 상태를 정리할 때 사전등록 본문·해시를 결과를 본 뒤 고치지 않는다. R39/R40의 이전 “실행 전” 표기와 R41 실행 전 감사는 당시 스냅샷으로 보존하고, 후속 상태는 별도 정정 기록으로 연결한다.
2. R43 러너는 장부 행 읽기와 실제 독립 리뷰 증명 문제가 해결되기 전 실행하지 않는다. R43은 R14 종속 TRAIN 필터이므로 실행되더라도 G 후보 승격을 입증하지 않는다.
3. 시장별 전체 G 게이트(벤치마크 상대 2018·2022, 고정 PIT 코호트, 비용 2배, 1봉 지연, 무작위·순환 귀무, 평탄도, 미사용 종목, 다중검정, OOS 및 포워드)를 채우지 않은 결과를 후보 합격으로 세지 않는다. 2026-11-27 적용 지침의 약세장 기준은 벤치마크 대비 상대성과이며, 과거 사전등록의 다른 문구를 소급해 조용히 변경하지 않는다.
4. 저장소 밖 경로에는 접근하지 않았고, 이 보고서는 `/Users/user/CODE/Coin_Trade/` 아래에만 생성했다. 데이터 루트의 정확한 환경변수를 요구하는 명령, API 호출, 다운로드, 실험, 장부 기록은 이번에 실행하지 않았다.

## 검증 한계

이 보고서는 공식 문서 설명과 저장소 안 기존 보고서의 교차 정리다. 공식 API 응답, 객체 HEAD, 파일 체크섬, 장부 내용, 가격행을 확인하지 않았다. 따라서 데이터 가용성·권리·전략 수익성의 실증 확인으로 간주하지 않는다.
