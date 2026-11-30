# 한국 TRAIN 연장 공개 소스 후보 — 2026-11-30

**확인된 한국 ETF 체결 TRAIN 연장 0일, KODEX200 로컬 기준 1,020일 유지.** BIS 한국 정책금리는 1999년, OECD 한국 월간 주가지수는 공개 메타데이터 기준 1981년까지 보조 신호를 검토할 수 있다. 두 시리즈는 체결 가능한 일별 ETF OHLC나 총수익이 아니다.

이번 작업은 공식 문서와 서버 인벤토리 대조다. 시장 시계열 다운로드, 키 발급, 가입, 구매, 가격값 디코딩은 실행 안 함. 용량은 명시한 한 시리즈 또는 소수 종목을 컷오프까지 받는 경우의 계획 추정치이며 검증된 HTTP 응답 크기가 아니다. 기간은 달력 범위다. 실제 관측 수와 당시 이용 가능 시각은 별도다.

## 키 없는 공식 경로의 후보

| 소스·공식 URL | 접속 및 수집 판정 | 약관·라이선스 | 목표 TRAIN 범위·종목 | 분배금·수정·생존편향 | 예상 용량 |
|---|---|---|---|---|---:|
| BIS 정책금리 `WS_CBPOL/D.KR` | 공개 CSV 내보내기·SDMX. 키·가입 요구가 공식 공개 경로에 명시되지 않음. **codex3 검토 우선**. [시리즈](https://data.bis.org/topics/CBPOL/BIS%2CWS_CBPOL%2C1.0/D.KR) · [API](https://stats.bis.org/api-doc/v2/) | BIS 통계 이용 조건은 출처 표시, 오인 금지, 상업 제품에 넣을 때 추가 요금 금지 등을 규정한다. 정책금리 문서는 해당 국가 원천도 인용하도록 안내한다. 별도 CC 라이선스를 가정하지 않는다. [BIS 약관](https://www.bis.org/about/legal/permitted-use-statistics) · [방법론](https://www.bis.org/pages/statistics/cbpol-doc.pdf) | 한국 일간 1개, 1999-05-06~2018-10-26 요청 범위. BOK 기록은 2008년 2월까지 콜금리 목표임을 명시한다. [BOK 정의](https://www.bok.or.kr/portal/singl/baseRate/list.do?dataSeCd=01&menuNo=200656) | 금리 수준. 기업행위·상폐는 해당 없음. 정책금리 변경일과 시장이 처음 알 수 있었던 시각은 별도 | 약 0.1~2 MB |
| BIS 원·달러 `WS_XRU` | 공식 CSV·SDMX. 키 요구 미표기. **중복 우선 제외**. [시리즈 예시](https://data.bis.org/topics/XRU/BIS%2CWS_XRU%2C1.0/M.KR.KRW.E) · [내보내기 문서](https://data.bis.org/help/export) | BIS 인용·이용 조건. 한국 일간 키, 표본 시작일 및 현지 고시시각 대조는 확인 안 됨. 링크는 월말 시리즈다. [BIS 약관](https://www.bis.org/about/legal/permitted-use-statistics) | 원·달러 1개 후보. 서버 FRED DEXKOUS에 1981-04-13~2018-10-26, 9,388개 관측일이 이미 있음 | 환율. 분배금·상폐 해당 없음. 제공사별 고시시각 차이 가능 | 약 0.1~2 MB |
| OECD 한국 월간 주가지수 | OECD의 공개 SDMX API는 무료, 키 요구 미표기. **codex3 검토 후보**. 제출 전 공식 Data Explorer에서 KOR·SHARE·월간 키와 제3자 권리 표시를 확정. [지표](https://www.oecd.org/en/data/indicators/share-prices.html) · [API 안내](https://www.oecd.org/en/data/insights/data-explainers/2024/09/api.html) | OECD 데이터 이용·인용 조건 준수. 공개 정책의 기본 CC BY 4.0을 이 시리즈에 자동 적용하지 않는다. 제3자 출처 조건 별도. API 60회/시간, VPN·익명화 우회 금지. [약관](https://www.oecd.org/en/about/terms-conditions.html) · [공개 정책](https://www.oecd.org/en/about/oecd-open-by-default-policy.html) · [호출 제한](https://www.oecd.org/en/data/insights/data-explainers/2024/11/Api-best-practices-and-recommendations.html) | 한국 1개. FRED에 실린 OECD 메타데이터는 1981-01부터다. 1981-01~2018-10 최대 454개월, 실제 관측·공표일 확인 안 됨. [시리즈 메타데이터](https://fred.stlouisfed.org/series/SPASTT01KRM661N) | 월간 가격지수. 배당 재투자·ETF OHLC·상폐 구성종목 패널을 제공하지 않음. 월초 날짜 표기를 그날 이용 가능했다고 해석하지 않는다 | 약 30~250 KB |
| 한국은행 기준금리·금융경제 스냅샷 | 공식 공개 표와 다운로드 기능. **권리·범위 미확인으로 수집 제외**. ECOS API와 별개 경로. [기준금리](https://www.bok.or.kr/portal/singl/baseRate/list.do?dataSeCd=01&menuNo=200656) · [스냅샷](https://snapshot.bok.or.kr/dashboard/A) | 한국은행 공표 공공데이터와 제3자 자료의 이용 조건이 다르다. 해당 파일의 개방 표시, 내보내기 경계 및 반복 연구 권한 확인 안 됨. [저작권 정책](https://www.bok.or.kr/portal/main/contents.do?menuNo=200228) · [스냅샷 이용지침](https://snapshot.bok.or.kr/guideline) | 기준금리 변경일 1999-05-06 이후. TRAIN 컷오프까지만 목표. 현물 ETF 없음 | 금리. 분배금·상폐 해당 없음 | 약 10~100 KB |
| FRED 한국 통계 | 웹 공개 다운로드는 계정 없이 접근, API는 별도 키 조건. **기존 인벤토리 유지, 신규 다운로드 제외**. [DEXKOUS](https://fred.stlouisfed.org/series/DEXKOUS) · [단기금리](https://fred.stlouisfed.org/series/IR3TIB01KRM156N) · [장기금리](https://fred.stlouisfed.org/series/IRLTLT01KRM156N) | 개인 비상업 다운로드 범위, 출처별 저작권, 소프트웨어 개발·훈련 관련 이용 제한이 있다. 이 프로젝트의 자동화·보관·반복 연구에 대한 적용은 확인 안 됨. [FRED 약관](https://fred.stlouisfed.org/legal/terms/) | 기존 DEXKOUS 9,388일, 단기금리 334개월, 장기금리 217개월. 상장 종목 범위와 무관 | 당시 공개값·정정 이력 확인 안 됨 | 3개 약 0.15~0.5 MB, 신규 불필요 |
| 삼성자산운용 Kodex 분배금·기준가 | 발행사 공개 엑셀 기능 및 상품 페이지. **권리 미확인으로 수집 제외**. [분배금](https://www.samsungfund.com/etf/product/distribution.do) · [KODEX200 상품](https://www.samsungfund.com/etf/product/view.do?id=2ETF01) | 열람·다운로드 기능은 확인했다. 자동화, 내부 반복 연구, 로컬 보관·파생 처리에 대한 구체적 허락은 확인 안 됨 | 069500 및 국고채 ETF의 상장 이후 지급 내역 검토 후보. 컷오프까지의 실제 완전성과 일별 체결가 내려받기 확인 안 됨 | 분배금 지급 이력과 NAV는 종가·시가 체결가와 구분한다. 상폐·합병 전체 포함 확인 안 됨 | 지정 소수 종목 약 20~500 KB |

## 사용자 결정 필요 또는 제외

| 소스·공식 URL | 키·접속과 분류 | 약관·권리 및 TRAIN 가능 범위 | 분배금·생존편향 | 예상 용량 |
|---|---|---|---|---:|
| 한국은행 ECOS Open API | 인증키 신청 필요. **사용자 몫**. 샘플 제약을 우회하지 않는다. [API 안내](https://ecos.bok.or.kr/api/) | 금리·환율·거시 통계. 개별 코드별 시작일·사용조건 확인 안 됨. 키 발급·가입은 하지 않는다 | ETF 체결가·총수익 아님. 거시 값의 정정·공표 시각 별도 | 소수 시리즈 약 0.05~2 MB |
| KRX 공식 Open API | 인증키·승인 필요. **사용자 몫**. Data Marketplace 로그인 스크래핑·자동 수집 경로는 **제외**. [서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd) · [API 약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp) | ETF 일별매매 2010-01-04 이후. 2018-10-26까지 KODEX200 연속 이력이 확인되면 로컬 달력 기준 최대 2,176일, **최대 +1,156일 잠재**. 계약 종료 후 제공정보 사용 금지 및 제3자 제공 제한 | 가격·분배금·분할 조정 및 상폐 ETF 포괄성 확인 안 됨. G 활용 승인과 별개 | 소수 종목 CSV 환산 약 0.2~5 MB. API 전시장 응답 용량 확인 안 됨 |
| 공공데이터포털 금융위 증권상품·지수시세 | REST 활용신청/서비스키 경로. **무키 수집 제외, 키는 사용자 몫**. [증권상품시세](https://www.data.go.kr/data/15094806/openapi.do) · [지수시세](https://www.data.go.kr/en/data/15094807/openapi.do) | 증권상품시세 카탈로그는 공공누리 4유형과 제3자 권리, 무단 제공·재배포 제한을 명시. 검증된 공개 무키 파일 또는 충분한 2018 이전 이력 확인 안 됨 | ETF·ETN 시세, 분배금 조정과 상폐 포함 확인 안 됨 | 확인 안 됨 |
| OpenDART | 가입·인증키 신청 필요. **사용자 몫**. [신청·약관](https://opendart.fss.or.kr/uss/umt/EgovMberInsertView.do) | 공시로 기업행위 근거를 보조할 수 있다. TRAIN 일별 OHLC·상폐 회수값 패널 범위는 확인 안 됨 | ETF 분배금·전 종목 가격 완전성 확인 안 됨 | 문서 수에 따라 달라 확인 안 됨 |
| Yahoo Finance | 공개 화면과 별개로 사전 서면 허락 없는 자동 접근·수집을 제한. **제외**. [Yahoo 약관](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) | 기존 ^KS11 TRAIN 5,392일, ^KQ11 4,453일은 로컬 인벤토리 수치. 신규 자동 수집 및 기존 자료 연구권 보류 | 수정종가 열 유무가 배당 반영을 증명하지 않는다. 구성·상폐 종목의 당시 모집단 확인 안 됨 | 신규 수집 없음 |

## codex3 검토 요청과 수집 경계

1. **먼저 BIS D.KR** 1개에 대해 공식 공개 CSV/SDMX, 국가 원천 인용, 서버 장기 보관, 내부 파생·반복 연구의 허용 범위를 검토한다. **OECD 한국 월간 주가지수**는 정확한 카탈로그 코드·종목별 권리를 확인한 뒤 검토한다. 비공개 URL·로그인·키가 요구되거나 권리가 불명확하면 수집하지 않는다.
2. 승인 기록에 출처·정확한 데이터 요청 범위·약관 근거가 남은 경우에만 1개 시리즈씩 요청한다. 출처의 레이트 리밋과 429/차단을 존중한다. 가능한 경우 서버 쿼리에서 2018-10-26까지만 요청한다. 인증 우회와 약관 확인을 위한 데이터 시험 다운로드는 하지 않는다.
3. 저장은 정규 HDD 링크를 검증한 `trading_data/external/equities/public_kr/<source>/20261130/` 아래 새 폴더에서만 한다. 바이트 원본을 신규 파일로 보존하고 SHA-256·출처·수집시각·용량을 매니페스트에 기록한다. 기존 파일 덮어쓰기는 금지다. 저장·해시는 값 해석 없이 수행한다.
4. TRAIN 파생은 별도 승인된 분리 도구 및 소스별 스키마 계약으로 생성한다. 기존 ETF 분리 도구 승인과 신규 입력 승인은 별개다. TEST·봉인 값과 로그는 열지 않는다. 승인된 파생물에만 값 QA를 적용하고, 분배금·수정 범위와 상폐·생존편향을 기록한다.

서버 기준은 [한국 장기 데이터 인벤토리](REPORT_KR_DATA_EXTENSION_20261130.md)다. KOSPI 계열 로컬 2,176일은 이미 존재하며 D5의 지수 대용 결정과 구분한다. 공개 데이터 수집의 사용자 승인으로 TRAIN 동결 200건, TEST 60건, G 기준이 바뀌지 않는다.
