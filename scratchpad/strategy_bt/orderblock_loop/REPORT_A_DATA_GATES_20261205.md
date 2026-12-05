# 레인 A 5라운드 미국 공개 데이터 게이트 — 2026-12-05

**가능 0/3.** 기존 가설을 유지한 채 무료 공개 자료로 이번에 입력 게이트를 닫을 수 있는 후보는 없다. 이 판정은 확보·검증한 자료 범위에 한정한다. 세 가족 모두 시장 성과 미평가, 새 ID 0, 새 분모 +0, TRAIN 0회다.

가족별 이전 판정은 [레지스트리 재정리 표](REPORT_C_REGISTRY_BACKFILL_20261204.md)의 134(COT), 135(VIX), 250(CAL)을 사용했다. CAL은 [V3 원문](PREREG_US_CAL_V3_20261202.md), COT·VIX는 [오버레이 원문](PREREG_US_MACRO_OVERLAY_V1.md)과 [이전 독립 검토](REPORT_US_MACRO_OVERLAY_REVIEW_20261124.md)의 계약 및 데이터 요건을 적용했다.

## US-CAL-V3 — 불가

- **출처와 공표 증빙.** ICE가 2016-02-02 배포한 2017년 NYSE 현물시장 공시 PDF를 확보했다. 예정 전일 휴장 9개를 날짜로 대조했고 2017-01-02 신정 대체 휴장과 2017-11-24 조기 폐장을 구분했다. 2008년 SEC 공시의 2009·2010년 표, 2012년 SEC 공시의 2012~2014년 표, 2016-12-12 ICE 공시의 2018년 표는 공개 검색에서 확인했다. 이 문서들의 직접 다운로드는 HTTP 403이었다. 2012년 SEC 공시는 2012년 1월에 나왔으므로 문서 자체는 같은 해 1월 초 휴장 전 공개 증거가 될 수 없다. [ICE 공시 PDF](https://s2.q4cdn.com/154085107/files/doc_news/archive/b273f2b1-f4f0-46ae-b6ec-a64e35cd6b7e.pdf) [2008년 SEC 공시](https://www.sec.gov/Archives/edgar/data/77281/000119312508261082/d424b3.htm) [2012년 SEC 공시](https://www.sec.gov/Archives/edgar/data/77281/000119312512011527/d260683d424b3.htm) [2018년 달력 공시](https://ir.theice.com/press/news-details/2016/NYSE-Group-announces-2018-and-2019-holiday-and-early-closings-calendar/default.aspx)
- **게이트.** 기존 구간 1993-01-29~2018-10-26의 예정 세션과 경계 계산에 필요한 인접 일정을, 주문 결정 전에 공개된 날짜별 증거로 빈틈없이 구성해야 한다. 행마다 공시 원문·공표일·효력일·폐장 종류를 연결하고, 스냅샷과 이후 정정의 시간 순서를 검증한다. 거래일 검증에서는 샌디(2012-10-29·30)로 시가 체결이 불가능했던 사실을 별도로 확인하되, 사후 휴장 반영으로 월말·휴일창의 과거 결정일이 변하면 실패다. 거래소의 사후 발표는 샌디로 두 거래일이 닫혔음을 확인해 준다. [Euronext 샌디 기록](https://www.euronext.com/en/about/media/euronext-press-releases/nyse-euronext-announces-trading-volumes-october-2012) [SEC NYSE Rule 49](https://www.sec.gov/files/rules/sro/nyse/2013/34-70099.pdf)
- **판정.** 2017년의 검증 가능한 예시는 있다. 1990년대부터 이어지는 당시 공표 원문과 변경 이력의 연속 범위는 확보하지 못했다. 사후 XNYS 달력 및 검증 가능한 짧은 구간으로 대체하는 접근은 적용하지 않았다.

## US-COT-OVERLAY — 불가

- **출처와 상품 식별.** CFTC TFF Futures Only 2017년 ZIP은 무결성 검사 통과, 총 2,110행·87열이다. 코드별로 Consolidated `13874+`, E-mini `13874A`, 표준 S&P 500 `138741`이 각각 52행이다. PRE의 2018-01-02~2018-10-23 TRAIN 날짜 제한 조회는 Consolidated와 E-mini 각 43행, 날짜·코드 중복 0건이다. 기존 원문의 입력 절은 Consolidated를 요구하고 가설 설명은 E-mini를 지칭한다. 확인된 두 시리즈는 독립 코드다. 선택을 암묵적으로 바꾸거나 합산하면 실패다. [CFTC 연간 아카이브](https://www.cftc.gov/MarketReports/CommitmentsofTraders/HistoricalCompressed/index.htm) [2017년 Futures Only ZIP](https://www.cftc.gov/files/dea/history/fut_fin_txt_2017.zip)
- **공표 증빙.** 연간 파일의 날짜는 포지션 기준일이며 주별 공개 시각 필드는 없다. CFTC는 통상 금요일 15:30 ET, 공휴일 예외와 과거 공개일 목록의 제한을 명시한다. 2013-10-23 셧다운 공지는 밀린 보고서를 준비되는 대로 순차 공개한다고 밝혔다. TFF 자체는 2010년 7월 공개를 시작했다. 이후 공개된 2006년 이후 역사 자료는 그 각 기준 주에 알려진 값으로 취급할 수 없다. [CFTC 공개 규칙과 제한](https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm) [셧다운 공지](https://www.cftc.gov/PressRoom/PressReleases/6745-13) [TFF 개시 공지](https://www.cftc.gov/PressRoom/PressReleases/5857-10)
- **게이트와 판정.** 예정·실제 예외를 포함한 전체 TRAIN 주별 최초 공표 시각과 해당 빈티지를 공식 자료로 연결하고, 상품 코드·보고 유형을 단일 값으로 검증해야 한다. XNYS 정규·조기 종가 시각까지 공개된 보고만 쓰고, 기존 52주 워밍업과 14일 신선도 조건도 적용한다. 주별 실제 공개 및 정정 이력을 확인하지 못해 불가다. 금요일 일괄 대입, 공개 지연을 임의로 추정하거나 상품을 바꾸는 접근은 적용하지 않았다.

## US-VIX-CURVE-OVERLAY — 불가

- **출처와 만기.** CFE의 2017-08-16 계약 공시는 VX/JUN 18 만기를 2018-06-20, 만기 계약 거래 종료를 08:00 CT로 명시한다. 공식 계약 샘플 `CFE_M18_VX.csv`는 2017-09-25~2018-02-23의 날짜가 고유한 105행이다. 계약 라벨은 전부 `M (Jun 18)`이며 해당 공시와 일치한다. 샘플에는 `Settle` 열이 있고 만기 날짜와 최초 공개 시각 열은 없다. 이 샘플은 만기일까지 이어지지 않는다. [CFE 계약 공시](https://cdn.cboe.com/resources/regulation/circulars/general/CFE-IC-2017-029.pdf) [CFE 계약 표본](https://cdn.cboe.com/resources/futures/archive/volume-and-price/CFE_M18_VX.csv)
- **정산과 공개 증빙.** CFE 2017 규정 신고는 개편 후 VX 정규장 종료를 15:15 CT로 설명한다. 2020 규정 변경 신고는 기존 정상 영업일 일일 정산 기준을 15:15 CT로 명시한다. 이는 예를 들어 2018-02-23 16:15 ET로 SPY 정규 종가 16:00 ET보다 15분 늦다. 이 기준은 시세 산정 기준이고, 최초 배포 시각은 별도 증빙이 필요하다. 만기물의 아침 최종 정산으로 미만기 근월 두 계약의 일일 정산을 대체할 수 없다. [CFE 2017 규정 신고](https://cdn.cboe.com/resources/regulation/rule_filings/approved/2017/SR-CFE-2017-017.pdf) [CFE 정산 기준 변경 신고](https://cdn.cboe.com/resources/regulation/rule_filings/pending/2020/20-028-Daily-Settlement-Determination-Time.pdf)
- **게이트와 판정.** 각 거래일에 만기 날짜가 그날보다 뒤인 계약 2개를 공식 계약 공시와 연결하고 날짜·만기별 중복 없는 정산 원값 및 최초 공개 시각을 확인해야 한다. 두 값이 해당 SPY 종가까지 알려졌는지도 정규장·조기 폐장별로 검증한다. 계약 1개의 만기는 확인했으나 전체 만기·공개 이력은 미확인이다. 정상 세션에서 16:15 ET 기준만으로도 기존 종가 게이트와 충돌한다. 전일 정산으로 교체하거나 주문 시계를 옮기는 접근은 적용하지 않았다.

## 저장 및 실행 대사

- 원문과 메타데이터는 Git에 올리지 않고 `trading_data/cache/orderblock/us-data-gates-20261205/`에 보존했다. `manifest.json`과 `manifest-supplement.json`에 요청 URL·응답 코드·성공 응답의 바이트 수·SHA-256을 기록했다. 20개 요청 중 HTTP 200 12건, 403 8건이다. 성공 12개를 다시 읽어 크기·해시를 대조했고 실패 응답 본문을 파일로 남기지 않았다. 200 중 최초 PRE 탐색 요청 1개는 헤더만 반환하여 증거 건수에서 제외했다. `gate-checks.json`은 휴장 9개·COT 행 수·VX 계약 표본과 정산 시각 대조 결과다.
- 무료 공개 자료의 구조와 시간 범위만 검증했다. 전략 가격 평가, TRAIN 장부 행 열람·추가, TEST·BTC, 유료 데이터·API·AWS는 실행 안 함. 가능 후보가 없어 새 사전등록 및 lint, 독립 검토, 고정, 러너, 합성 전략 테스트, TRAIN은 실행 안 함. 새 분모 +0. codex3 미승인.
