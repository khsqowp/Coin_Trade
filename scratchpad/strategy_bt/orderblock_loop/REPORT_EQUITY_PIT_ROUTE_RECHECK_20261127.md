# 한국·미국 주식 PIT 데이터 경로 추가 재검토 — 2026-11-27

## 판정

한국과 미국 모두 이번 추가 조사로 무료·명시적 사용권·상장폐지 OHLCV·필요 기간의 PIT 종목군을 동시에 증명하는 입력 경로를 확보하지 못했다. 한국은 KRX의 구성종목 변경이력 정보상품과 기존 공공 API 조합이 추가 후보지만, 공개 문서에서 개인 로컬 보관·백테스트 권리 및 전체 상폐 가격 범위가 해결되지 않았다. 미국에서는 무료로 보이는 자료의 목적 제한 또는 범위 부족, 전체 데이터의 구매 조건이 확인됐다. 두 시장 전략 데이터 게이트와 후보 수는 그대로 닫혀 있다.

## 한국 주식 — KRX PIT 자료 및 학술 자료

- KRX 지수구성종목 화면은 조회일자별 구성 종목을 조회하는 인터페이스를 제공한다. 이는 날짜별 구성원 자료가 존재한다는 근거이지, 무인 자동 수집·보관 권한은 아니다. KRX 약관은 사전 허락 없는 정보 복사·복제와 자동 무단 수집을 제한한다.
- KRX 지수정보상품 소개는 구성종목정보 파일과 지수조치정보 파일을 구분하며, 지수조치정보에는 구성종목 변경을 포함한다고 설명한다. 이는 PIT membership을 받을 수 있는 공급 경로 후보지만, 공개 안내만으로 무상 개인 백테스트 권리가 확인되지는 않는다.
- Zenodo의 `Is the sentiment priced?` 자료 설명은 2000-02~2022-06 KOSPI/KOSDAQ 비금융 보통주와 상폐 종목을 포함한다고 한다. 자료는 주식 초과수익률 SAS 파일이며 OHLCV 제공을 약속하지 않는다. 현재 record 화면의 권리/라이선스 표시도 확인되지 않아 재사용 권리를 승인할 수 없다.
- 금융위원회 주식시세정보 API와 주식발행정보 API 조합은 여전히 검증 대기 경로다. 가격 API의 상폐 OHLCV 포함 여부, 전체 날짜와 종목 범위, 공공누리 4유형(변경금지) 가격 자료를 파생 계산·로컬 백테스트에 이용할 수 있는 범위를 확인하지 못했다. 인증키 신청·API 호출은 하지 않았다.

## 미국 주식 — 무료·유료 경로 재분류

- HF Data Library는 데이터 편집물에 CC BY 4.0을 표시하지만, 별도 이용약관은 데이터를 학술·교육 연구 목적으로만 제공하며 매매·투자 결정을 만들거나 보정하거나 실행하는 용도로 사용할 수 없다고 명시한다. 데이터는 IEX 단일 거래소 활동이며 2022-03-07 이후 약 1,253개 종목/ETF에 한정되고, 제공자도 불완전성과 생존편향을 고지한다. 본 전략 연구 목적·범위에 부적합하므로 제외한다.
- Nasdaq Data Link Wiki Prices는 무료 공개 자료에 상폐 종목을 포함한다고 설명하지만 시계열은 2018-03-27에 끝나며 PIT 구성 이력이 입증되지 않았다. 2022 구간 필수 조건을 충족하지 못한다.
- FirstRate Data는 2000년부터 상폐 종목을 포함한 미국 주식 OHLCV와 과거 S&P 500 구성 이력을 별도 데이터셋으로 광고한다. 2주 샘플은 전체 2018·2022 고정 코호트 검증을 대체하지 못하며, 전체 이력은 구매 대상이다. 구매·약관 확인은 하지 않았다.
- `Johnbrick123/sp500-data`는 S&P 500 PIT 구성과 가격 자료를 제공한다고 주장하지만 전체 거래소가 아닌 지수 표본이고 혼합 출처에 CRSP가 포함되며, 명시 데이터 라이선스를 확인하지 못했다. 공개 저장소를 데이터 사용 허가로 간주하지 않는다.

## 다음 허용 단계

1. 무료 공개 경로만으로는 현재 전제조건을 모두 만족하는 한국·미국 전략 입력이 확인되지 않았다. 새로 조사할 때는 저장소 안의 기존 경로 보고서를 먼저 대조해 같은 리드를 반복하지 않는다.
2. 유료 데이터는 비용이 승인되기 전 구매하지 않는다. 계정·키 발급과 대외 문의도 별도 승인 전 진행하지 않는다.
3. 사용자가 이미 보유한 데이터 라이선스 또는 명시적 공급자 허가 문서를 제공하면, 다운로드 전에 허용된 보관·파생 계산 범위와 고정 PIT/상폐 범위를 검토한다.
4. 어떤 데이터 경로도 2018/2022 약세장 상대 벤치마크, 60/40 시계열 분할, 거래비용 스트레스, 무작위·순환 귀무, 다중검정, 미사용 종목, 포워드 검증을 대신하지 않는다.

## 실행 범위

- 공식 거래소/API 안내, 공공 학술 저장소 설명, 제공자 데이터 설명·약관만 조사했다. 계정 생성, 키 발급, API 호출, 데이터 다운로드, 구매, 제공자 연락, 장부 행 및 가격 행 열람, 백테스트는 없었다.
- 새로 검증된 한국·미국 전략 성과는 없다. 이 보고서는 데이터 경로 분류 자료이며 후보 승인 증거가 아니다.

## 출처

- [KRX 지수구성종목 화면](https://data.krx.co.kr/contents/MDC/STAT/standard/MDCSTAT006.jsp)
- [KRX 지수정보상품 및 지수조치정보 안내](https://openapi.krx.co.kr/contents/OPP/DATA/OPPDATA005.jsp)
- [KRX 데이터마켓플레이스 이용약관](https://data.krx.co.kr/contents/MDC/INFO/informationController/MDCINFO003.cmd)
- [Zenodo: Is the sentiment priced?](https://zenodo.org/records/8395057)
- [HF Data Library 이용약관](https://hfdatalibrary.com/pages/terms)
- [HF Data Library 데이터 범위](https://hfdatalibrary.com/)
- [Nasdaq Data Link Wiki Prices](https://data.nasdaq.com/databases/WIKIP)
- [FirstRate Data 미국 OHLCV 데이터셋](https://firstratedata.com/ai/datasets/us-stocks-intraday)
- [FirstRate Data PIT S&P 500 구성 이력](https://firstratedata.com/fundamental-data/sp500-index-components/)
- [S&P 500 공개 PIT 데이터 설명](https://github.com/Johnbrick123/sp500-data/blob/main/README.md)
- [GitHub 라이선스 안내](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)
