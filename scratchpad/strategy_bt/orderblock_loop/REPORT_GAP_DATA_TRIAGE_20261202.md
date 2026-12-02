# 갭 연구 입력 점검과 091160 결함 분석 — 2026-12-02

**091160 원본은 고정 OHLC 기준에서 불가다. 미국 개별주 공식 무키 일봉 패널은 확인하지 못했다. 기존 미국 ETF 두 가족의 가격 열은 확보돼 있다.**

## 091160의 OHLC 불일치

독립 확인된 한국 ETF 파생물의 해시·행 수·날짜 경계를 재확인했다. 091160은 1,020일 중 184일(18.04%)에 종가가 고가를 넘는다. 시가 무효·범위 이탈은 0건이었다. 고가보다 높은 종가의 차이 분포는 파생물의 저장 가격 단위다. [기존 전체 이상 날짜](REPORT_TRAIN_GAP_PRICE_QA_20261202.md)

| 종가−고가 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 행 | 9 | 32 | 50 | 50 | 28 | 14 | 1 |

2014년 19건, 2015년 47건, 2016년 56건, 2017년 42건, 2018년 20건이다. 091160의 인접 관측일 시가 대비 전일 종가 검사에서 절댓값 30% 이상 단절은 0건이었다. 한국 ETF 파생물은 분할·분배금 열이 없어 기업행위 자체를 배제할 수 없다. 여러 해에 흩어진 1~7단위 불일치는 한 차례 분할이나 일정 배율의 단위 혼용보다 필드별 수정계수·반올림 또는 시세 필드의 원천 불일치와 더 잘 맞는다. 관측된 크기만으로 단순 1단위 반올림이라고 설명할 수 없다. 어느 필드가 틀렸는지와 정확한 원인은 독립 원시/수정 시세 및 기업행위 대조 전까지 **확인 안 됨**이다.

| 후속 규칙 후보 | 적용 범위와 제한 |
|---|---|
| 현행 판정 유지 | 1% 한도를 넘으므로 091160 고정 편입 가족은 DATA_BLOCKED로 기록한다. 고정 유니버스에서 사후 탈락시키고 같은 설계를 재실행하는 방식은 배제한다. |
| 사전 제외를 정의한 새 가족 | 종목별 고정 QA 실패를 사전 제외 조건으로 명시하고 결과 열람 전에 다른 적격 종목으로 바구니를 확정한다. 120 상한과 전체 시도 분모를 codex3가 확인한 뒤 적용한다. |
| 원천 복원 | 권리가 확인된 독립 OHLC와 분할·분배금 내역을 사용해 불일치 필드와 정확한 가격 단위를 확인한 뒤 별도 파생물에서 동일 기업행위 처리 기준으로 다시 만든다. 원본 보존, 검증값과 정정 내역 기록이 전제다. |
| 합성 민감도 비교만 | 고가를 종가로 올리면 고가 자체를 바꾸고 종가를 고가로 낮추면 수익률·갭·신호가 바뀐다. 한쪽을 정답으로 채택할 근거가 없다. 사전등록 전 실제 보정 규칙을 확정하지 않으며, 이런 변형은 원천 복원이 아니므로 실가격 적합성 근거로 쓰지 않는다. |

KS200 승인 파생물은 2,176행, 마지막 2018-10-26, 동일 OHLC 범위 위반과 인접 관측일 ±30% 시가 갭 0건이었다. 069500도 기존 QA상 1,020행에서 시가·종가 무효 및 OHLC 위반 0건이었다. KS200 대용 구간 및 분배금 없는 결과는 TRAIN_ONLY_NOT_G다.

## 미국 개별주 공식 일봉 OHLC 조사

| 경로 | 접속 및 권리 | OHLC·상폐 범위 | 판정 |
|---|---|---|---|
| SEC 공개 EDGAR | 공개 조회에 키 없음. 공개 접근 정책 적용. [API 설명](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) | 공시 제출 이력·XBRL. 개별 상폐·합병 공시의 보조 근거는 될 수 있으나 일봉 OHLC 및 상폐 가격 패널은 없음 | 가격 경로 제외 |
| NYSE TAQ Closing Prices | 독점 시장 데이터 상품. 공개 샘플과 정식 과거 상품의 접근·이용권이 다름. [상품](https://www.nyse.com/data-products/catalog/taq-nyse-closing-prices) · [공개 샘플 목록](https://ftp.m1p.nyse.com/Historical%20Data%20Samples/TAQ%20CLOSING%20PRICES/) | 거래소별 일간 Open/High/Low/Last, 2001-11부터의 상품. 당시 거래된 종목을 담는 구조지만 상폐 최종 회수값·전 미국 시장 완전성 미입증. 공개 샘플로는 TRAIN 이력 불충분 | 유료 상품 제외, 샘플 미수집 |
| Nasdaq 공개 Historical Quotes | 웹에서 최대 10년 조회. 사이트 약관은 명시 서면 허가 없이 데이터 분석 소프트웨어 개발을 위한 콘텐츠 추출을 제한. [공개 안내](https://www.nasdaq.com/market-activity/quotes/historical) · [이용약관](https://www.nasdaq.com/legal) | 전수 일봉 파일 및 상폐 이력 포함 확인 안 됨 | 자동수집 제외 |
| Nasdaq Data Link Sharadar SEP·Nasdaq Daily List | SEP 전체는 구독 상품, Daily List도 월 구독. [SEP 문서](https://data.nasdaq.com/databases/SEP/documentation) · [Daily List](https://classic.nasdaqtrader.com/Trader.aspx?id=DailyListPD) | SEP는 일봉·기업행위 및 현재·상폐 티커 21,000개 이상, 1998년부터라고 명시. 최종 회수값 완전성 확인 안 됨. Daily List는 상폐·분할 등 이벤트 자료로 일봉 OHLC는 아니다 | 유료 제외 |
| Nasdaq Trader Symbol Directory | 공개 심볼 파일의 공식 경로. [필드 정의](https://www.nasdaqtrader.com/Trader.aspx?id=symboldirdefs) | 현행 심볼 목록이며 일봉 OHLC와 상폐 과거 패널 미제공 | 가격 경로 제외 |
| Toss 공개 안내·Open API | 공식 API 시세도 OAuth client_id/client_secret 필요. 공개 화면은 자동 추출·보관 허가 근거가 아님. [인증](https://developers.tossinvest.com/docs/auth) · [이용약관](https://home.tossinvest.com/ko/terms/v2?id=752) | 시세 기능 있음. 상폐 종목, 2018년 이전 전체 범위·연구 보관권 확인 안 됨 | 무키 요건 미달. 키는 사용자 소관, 요청 0회 |

공식 무키·무가입·무료·약관 허용·일봉 OHLC·상폐 포함을 모두 만족한 소스는 **0개 확인**이다. 공개 문서만 조사했고, 실데이터 수집은 codex3 약관 승인 전 금지다. 서버의 기존 미국 개별주 원본과 Yahoo 자동수집은 이 조사에서 사용하지 않았다.

## 미국 ETF 가족 (a)/(b) 입력 계획

현재 총괄 문서의 두 가족을 (a) LQD/IEF 신용 스트레스, (b) 자산별 실현변동성으로 대응했다. 승인 파생물 us_design_etf는 11종 51,226행, 최대 날짜 2018-10-26으로 open·high·low·close·adj_close가 있고 시가·종가 무효 0건이다. (a)의 SPY·LQD·IEF와 (b)의 9종 SPY·QQQ·IWM·EFA·EEM·TLT·IEF·LQD·GLD가 모두 있다. 해당 두 정의에는 새 파생물이 필요 없다. [총괄 계획](REPORT_CLAUDE1_CANDIDATES_AND_US_PLAN_20261202.md) · [시가 QA](REPORT_TRAIN_GAP_PRICE_QA_20261202.md)

섹터 ETF는 원본의 기존 날짜 인벤토리에 있다. XLB·XLE·XLF·XLI·XLK·XLP·XLU·XLV·XLY 각각 TRAIN 4,995일이지만, 승인 파생물의 허용 목록에는 없다. 섹터 확장이나 HYG판이 고정되면 다음 절차를 적용한다.

1. codex3가 해당 종목의 과거 탐색·홀드아웃 충돌과 원본 이용권을 검토한다. 동일 종목을 새로 분리한다고 과거 TEST 오염이 해소되지는 않는다.
2. codex2가 승인 요청할 새 파생 계약에 정확한 티커 목록, date ≤ 2018-10-26, open/high/low/close/adj_close 및 기업행위 열을 고정한다. 바구니 확장은 분리부터 실행까지 새 승인과 사전등록에 따른다.
3. 이미 승인·소진된 1회 분리를 재사용하지 않는다. 추가 분리 승인 후 전용 신규 경로에 게시하고 행 수·최대 날짜·SHA-256을 codex3가 독립 확인한다. codex1이 그 파생물만 QA한다.

전략 설정 추가, 백테스트, TEST 열람, 키·유료 자료·배포·실주문은 실행 안 함이다.
