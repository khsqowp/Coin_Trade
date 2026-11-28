# ETF 단일 시계열 데이터 게이트 조사 — 2026-11-28

## 결론

대표 ETF 하나의 공식 발행사 이력 페이지는 찾았지만, 개인 연구용 장기 저장·가공 권리와 실행 가능한 일별 OHLCV를 함께 입증하지 못했다. 따라서 ETF 전략 사전등록 초안 작성, 가격 메타데이터 열람, 다운로드, 백테스트는 진행하지 않았다. 한국 후보는 KODEX 200(069500), 미국 후보는 SPY로 한정해 발행사 공식 자료만 확인했다.

주식 후보 통과 기준은 기존 값 그대로 유지한다: CAGR 20% 이상, 최대낙폭 30% 이하, Sharpe 1 이상, 미사용 OOS 거래 200회 이상. 이 자료 게이트 조사로 기준·전략 성과를 평가하지 않았다.

## 한국 ETF — KODEX 200 (069500)

- 삼성자산운용 공식 상품 페이지는 상장일을 2002-10-14로 표시한다. 시장가격 종가·기준가격(NAV)·과표기준가의 최근 일별 표가 있고, 상장일부터 전체 기준가격을 엑셀로 확인할 수 있다고 명시한다. 기준가격은 해당 일자 NAV 변동을 반영하며, 비영업일의 NAV 변동분도 직전 영업일 기준가격에 반영한다고 설명한다. 상품 페이지는 [KODEX 200 공식 페이지](https://www.samsungfund.com/etf/product/view.do?id=2ETF01)다.
- 발행사 상품설명서는 분배금 재투자를 가정한 세전 수익률을 별도로 표시하고, 상품 페이지는 분배금 지급현황과 지급주기를 제공한다. 그러므로 분배금 포함 수익계열을 만들 가능성은 있으나, 내려받을 수 있다고 명시된 전체 이력은 **기준가격**이다. OHLCV 전부, 특히 실제 체결 가능한 시가·고가·저가·거래량의 전체 기간을 제공한다고 확인되지 않았다.
- 공식 KRX OPEN API ETF 일별매매정보는 제공 기간이 2010-01-04부터라고 명시하지만, 키 신청·승인·약관 동의가 필요하며 과거 검토에서 로컬 반복 백테스트 보관·변환 권리 및 정확한 필드가 확인되지 않았다. 해당 상세는 [KRX ETF 일별매매정보](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES003_S2.cmd?BO_ID=nrEpCLaZpoLCTzPUMxuF)와 [KRX 이용약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp)이다.
- 삼성자산운용이 배포한 공식 자료에는 자료 저작권이 회사에 있고 동의 없는 복제·배포·전송·변형이 허용되지 않는다는 고지가 있다. 그러나 그 고지만으로 상품 페이지의 일별 기준가격 데이터에 대한 개인 로컬 저장·파생계산 이용 범위를 단정할 수 없다. 반대로 개인 연구에 허용된다고도 볼 수 없다. [삼성자산운용 공식 고지 자료](https://www.samsungfund.com/upload/kodex/newsroom/2024102309425654.pdf)
- 결과: 상장일과 발행사 기준가 이력의 존재는 확인. 조정 기준가격이 매일 거래된 시장가격을 대신할 수 있는지, OHLCV 전 기간, 개인 저장·가공·반복이용권은 미확인. 분배금 지급내역만으로 일별 총수익 시계열이 완성됐다고 보지 않는다.

## 미국 ETF — SPDR S&P 500 ETF Trust (SPY)

- State Street 공식 페이지는 SPY 설정일을 1993-01-22로 표시하고, 분기 분배, NAV 이력, ETF 과거 분배금, 상품 데이터 파일 링크를 제공한다. 상품 자료의 수익률은 분배·자본이득 재투자를 가정한다고 설명한다. 다만 페이지에서 일별 전체 OHLCV 이력의 기간과 필드가 확인되지 않는다. [SPY 공식 상품 페이지](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-500-etf-trust-spy)
- State Street 이용약관은 사이트 정보를 개인용 출력물 또는 조직 내부의 합리적 사본 외 방식으로 복제·변형·전송하는 것을 제한하고, 적절한 공급자 라이선스를 대신해 사이트 데이터를 사용하는 것을 허용하지 않는다고 적는다. 개인의 반복 백테스트용으로 시계열을 저장·가공할 권리가 명확히 부여됐다고 해석할 수 없다. [State Street 이용약관](https://www.ssga.com/us/en/footer/terms-and-conditions)
- 결과: 상장일과 일부 분배·성과 자료는 확인. 일별 체결 OHLCV 완전성, 조정 OHLCV 제공 범위, 개인 로컬 연구용 저장·가공권은 미확인.

## 연구 범위와 편향 제한

한 종목을 고정하는 ETF 시계열은 단일 생존 ETF의 시간별 전략 적합성만 시험한다. 이는 ETF 순환·로테이션 성과, 상장폐지 ETF, 시장 전체 유니버스, 종목 생존편향 제거를 입증하지 않는다. 한국 KODEX 200과 미국 SPY도 각 시장을 대표하는 편의상 선택한 고정 상품일 뿐 전체 시장을 대표하는 무편향 투자 가능 집합은 아니다.

## 게이트 판정과 금지 작업 확인

| 게이트 | 한국 KODEX 200 | 미국 SPY |
|---|---|---|
| 공식 발행사 상품/이력 경로 | 확인 | 확인 |
| 시작일 | 2002-10-14 확인 | 1993-01-22 확인 |
| 일별 OHLCV 전체 기간 | 미확인 | 미확인 |
| 분배·조정 처리 | 기준가/NAV와 분배금 자료는 있으나 전체 조정 OHLCV 미확인 | 재투자 총수익 설명과 분배 이력은 있으나 조정 OHLCV 미확인 |
| 개인 로컬 저장·가공·반복 연구권 | 미확인 | 미확인; 사이트 약관상 제한 존재 |
| 백테스트 데이터 게이트 | 차단 | 차단 |

권리 및 OHLCV 적격성이 모두 입증되지 않아 신규 PREREG 파일은 만들지 않았다. 주가 행, API, 다운로드, 계정·키, 결제, 공유 장부, 실제 백테스트에는 접근하지 않았다. 기존 사전등록·보고서·데이터 파일도 변경하지 않았다. 다음으로 게이트를 열려면 발행사 또는 거래소가 개인 내부 연구용 저장·변환·반복계산 권리를 명시하고, 필요한 기간의 OHLCV 및 분배/조정 필드를 문서로 확인해야 한다. 별도 허가나 접근권한을 우회하지 않는다.

## 출처

- 삼성자산운용 [KODEX 200 상품 페이지](https://www.samsungfund.com/etf/product/view.do?id=2ETF01)
- 삼성자산운용 [공식 자료 저작권 고지 PDF](https://www.samsungfund.com/upload/kodex/newsroom/2024102309425654.pdf)
- 한국거래소 [ETF 일별매매정보 서비스 설명](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES003_S2.cmd?BO_ID=nrEpCLaZpoLCTzPUMxuF)
- 한국거래소 [OPEN API 이용약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp)
- State Street [SPY 공식 상품 페이지](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-500-etf-trust-spy)
- State Street [이용약관](https://www.ssga.com/us/en/footer/terms-and-conditions)
