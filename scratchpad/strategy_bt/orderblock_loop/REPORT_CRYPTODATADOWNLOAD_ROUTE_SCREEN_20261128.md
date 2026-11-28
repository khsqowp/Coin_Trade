# CryptoDataDownload 현물 데이터 경로 1차 검토

확인일: 2026-11-28 (Asia/Seoul)
상태: 자료원 후보 screen만 완료. 데이터 파일, API 또는 전략 결과에 접근하지 않음.

## 결론

CryptoDataDownload(CDD)는 Binance 현물 OHLCV의 1시간/1분 데이터를 2017년부터 보유한다고 자체 카탈로그에 표시하는 새 후보 경로다. 현재 25/29 전체연도 커버리지를 입증하지 않아 기존 Binance source gate를 열지 않는다. 2018·2022의 고정 CMC 코호트, 각 심볼·간격별 첫/마지막 시각, 누락봉, 과거 상장폐지 심볼 보존, 원시 행 provenance는 확인되지 않았다.

## 확인된 공식 자료

- CDD historical data 페이지는 20개 이상 자료원, 현물·선물 OHLCV, 일/시간/분 CSV 및 CC BY-NC-SA 4.0 라이선스를 표시한다. 연구·모델개발 사용 사례도 언급하지만, 이 소개문은 특정 고정 유니버스의 completeness를 보증하지 않는다. https://www.cryptodatadownload.com/data/
- CDD Binance 페이지는 1,100개 이상 현물 심볼의 일/시간/분 OHLCV를 설명하고 거래수·UTC 시각 필드도 제시한다. 같은 페이지는 Binance 현물 hourly/minute 파일 접근에 무료 계정 등록이 필요하다고 별도 표기한다. 계정 생성·로그인·다운로드는 하지 않았다. https://www.cryptodatadownload.com/data/binance/
- CDD API catalog(Edition 2026.06)는 `binance.spot.hourly`를 public, 2017-01-01–2026-11-25, 1,104 symbols로 기록한다. 이 집계는 endpoint 설명의 전체 universe metadata이며, 고정 CMC 심볼 각각의 파일 존재·2018/2022 전체연도 연속성을 증명하지 않는다. catalog는 인증 token 기반 API 접근을 안내하고, 비인증은 catalog 조회에 한정한다고 적는다. API endpoint 호출·token 사용은 하지 않았다. https://api.cryptodatadownload.com/static/catalog/CDD_Data_Catalog.html
- 비인증 public availability endpoint의 문서는 결과를 Binance의 일봉 심볼 목록이라고 명시한다. endpoint의 ticker 목록은 확인 가능해도 날짜 범위·시간봉 보유·연속성 값이 없어, 이를 hourly/2018/2022 coverage 증명으로 사용할 수 없다. https://api.cryptodatadownload.com/v1/data/ohlc/binance/all/available/
- CDD data integrity 페이지는 기술적·운영상 문제로 캡처나 정확성이 저해될 수 있음을 명시한다. 따라서 독립 출처와의 행 대조, 누락·중복·OHLC 유효성 검사가 필요하다. https://www.cryptodatadownload.com/data/integrity/
- CDD는 공개 페이지에서 CC BY-NC-SA 4.0을 표시한다. CC 요약은 저작자 표시, 비상업 용도, 개작물 동일 라이선스를 요구한다. 내부 개인 연구와 GitHub 공유 산출물에 대한 구체적 적합성은 raw/derived 데이터의 경계와 저장소 공개 여부를 확인하기 전까지 확정하지 않는다. https://creativecommons.org/licenses/by-nc-sa/4.0/
- Kraken의 공식 OHLCVT 안내는 거래소 현물 pair별 첫 거래부터 2026-09-30까지의 전체 archive와 1h/4h 포함 간격을 설명한다. 무거운 파일이지만 archive 존재의 근거일 뿐 CMC 코호트 25/29 또는 파일별 연속성·가공/보관 권리를 단독 입증하지 않는다. https://support.kraken.com/in/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data

## 연구 게이트에 미치는 영향

1. Binance 2018/2022 fixed-cohort 공식 archive가 최대 24/29였다는 기존 screen은 바뀌지 않는다. CDD의 전체 심볼 수를 고정 코호트 커버리지로 대체할 수 없다.
2. CDD의 Binance hourly 파일 접근에 계정이 필요한 것으로 표시되지만, 이 단계에서는 계정·token·다운로드를 만들지 않았다. 이후 계정·데이터 사용이 필요하면 해당 단계 전에 별도 권한과 이용조건을 검토한다.
3. CDD는 third-party transformed archive다. 원거래소 archive와의 checksum 대조가 불가능할 수 있으므로 독립 origin, adjustment/rebuild 규칙, timestamp/timezone, null/empty interval 의미, deletion policy 및 row provenance를 입증해야 한다.
4. CDD에서 25/29 미달이면 코호트 기준을 줄이지 않고 해당 route를 탈락시킨다. 커버리지 통과 전에는 가격행을 열거나 백테스트하지 않는다.
5. 이 screen은 전략 후보, 성과, G 통과를 만들지 않았다. 현재 승인 후보는 코인 0/2, 국장 0/2, 미장 0/2로 유지한다.

## 다음 안전 단계

1. 저장소의 고정 CMC cohort와 CDD 공개 catalog의 심볼 identity를 가격행 없이 대조할 수는 있지만, 공개 Binance availability endpoint는 일봉 심볼 목록뿐이며 날짜·hourly interval coverage를 제공하지 않는다.
2. 따라서 공개 metadata만으로 2018·2022 exact hourly coverage를 산출할 수 없다. 계정/API 없는 이 route는 현재 `coverage unproven`으로 유지한다.
3. 데이터 파일 접근이 불가피하면 실제 약관, 개인/비상업 목적, 보관·변환·Git 공유 조건을 다시 확인한 후 별도 사전등록과 source fingerprint 규격을 고정한다.

현재 본문은 공식 페이지의 요약과 2차 수준의 license deed만 근거로 한다. 법률 자문이나 데이터 적격 판정이 아니다.
