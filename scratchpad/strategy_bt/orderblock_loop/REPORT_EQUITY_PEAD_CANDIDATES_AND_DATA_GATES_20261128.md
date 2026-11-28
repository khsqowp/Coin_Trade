# 국장·미장 PEAD 후보 가설과 기존 자료 게이트 — 2026-11-28

상태: **문헌 기반 후보 구상. 미등록·미실행.** 기존 로컬 입력으로 권리, PIT universe, 상폐 가격 요건을 함께 통과한 시장이 없어 성과 숫자는 산출하지 않았다.

## 고정 평가 원칙

후보의 최종 기준은 기존 수치 그대로 유지한다: CAGR ≥20%, MDD ≤30%, Sharpe ≥1, 미사용 OOS 거래 ≥200, 기존 비용·지연·무작위 귀무·다중검정·2018/2022 벤치마크 비교 게이트 모두 충족. 시간 순 60/40 분할, 선택·튜닝은 TRAIN에서만 하고 TEST는 한 번만 연다. 2026-06-01 이후 가격자료는 열지 않는다. 이 문서는 사전등록이나 성과 평가가 아니다.

## 후보 KR-PEAD-1: 실적 호재인데 개인 순매도가 큰 종목의 지연반응

**문헌 근거:** 한국시장 연구는 개인투자자가 실적 뉴스와 반대 방향으로 거래할 때 PEAD가 나타나고, 호재 종목의 개인 매도가 강할수록 drift가 더 커질 수 있다고 보고했다. [Eom, Hahn & Sohn (2019), *Individual investors and post-earnings-announcement drift: Evidence from Korea*](https://www.sciencedirect.com/science/article/pii/S0927538X17305930)

**검증 전 가설:** 과거 같은 분기의 EPS로 계산한 양(+)의 표준화 실적 서프라이즈가 확인되고, 해당 공시일의 개인투자자 순매도가 음수인 KOSPI/KOSDAQ 보통주만 매수한다. 공시와 개인 수급 양쪽이 공개된 뒤의 첫 거래일 시가 진입, 20거래일 보유 후 종가 청산을 단일 기본 규칙으로 둔다. 공시일 이후에 공개된 수급 데이터면 그 공개 이후 첫 거래일로 진입을 미룬다. 동시 공시·실적정정·분할/합병·거래정지·상장폐지는 PIT timestamp와 기업행위 규칙이 확정되기 전까지 신호로 쓰지 않는다.

**필요 입력:** 원본 발표값 및 이용 가능 시각, 당시 존재한 과거 분기값(서프라이즈 산출), KRX 개인투자자별 순매수의 시점별 공개기록, 과거 상장·상폐를 포함한 OHLCV와 최종 현금/주식 대가, 기업행위 조정. KRX 개인수급 자료는 별도 키/로그인과 권리 확인이 필요하다는 카탈로그 기록이 있다. KRX/KIS/Naver 로컬 가격·수급 파일도 장기 보관·자동 수집·반복 백테스트 권리가 확인되지 않았다. 상폐 종목 가격은 4,229개 중 1,190개만 확보됐다는 기존 메타데이터 보고가 있어 고정 전체 유니버스를 증명하지 못한다.

**판정:** 문헌은 후보 가설의 근거일 뿐 이 저장소의 거래 우위를 입증하지 않는다. KR 가격권리·PIT/상폐 universe·개인수급 공개시각이 닫혀 있어 preregistration과 백테스트를 시작하지 않는다.

## 후보 US-PEAD-1: 음(−)의 실적 서프라이즈가 시장 정보량이 큰 날에 발표된 경우

**문헌 근거:** 미국 연구는 절대 시장수익률이 큰 “market-moving” 발표일에 PEAD가 강해지며, 이 효과가 음의 서프라이즈·소형/가치주·낮은 애널리스트 커버리지 쪽에 집중된다고 보고했다. 이는 시장 정보 과부하가 부정 뉴스 반응을 늦춘다는 검증 가능한 설명이다. [*Attention to Market Information and Underreaction to Earnings on Market Moving Days*](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/abs/attention-to-market-information-and-underreaction-to-earnings-on-market-moving-days/10D872F0E8756FF1C84971CA0C9B9B2F)

**검증 전 가설:** SEC에 제출된 분기 EPS가 전년 동기보다 낮은 표준화 서프라이즈 하위 10%이고, 같은 거래일 시장지수 절대수익률이 TRAIN에서 고정한 상위 10% 경계 이상일 때만 단기 반응을 연구한다. filing acceptance 시각을 기준으로, 장중 공개면 다음 거래 가능 시가, 장 마감 이후 공개면 그 다음 거래일 시가에 진입하고 20거래일 뒤 청산한다. 비교군은 같은 음의 서프라이즈 중 시장 움직임이 낮은 발표일이다. acceptance 시각과 값의 최초 공개시점이 확인되지 않는 이벤트는 제외가 아니라 데이터 적격성 실패로 처리한다.

**필요 입력:** SEC filing 원문/접수 timestamp, 정정까지 고려한 as-of EPS 값, 2018·2022 당시 상장 유니버스와 CIK–증권 매핑, 거래정지·상폐 및 최종 회수값을 포함한 OHLCV, 기업행위, 시장 기준지수 가격. 로컬 SEC facts는 공시 source로 후보가 될 수 있지만 현재 로컬 Yahoo 일봉은 자동수집 사전허락·반복 저장 권리가 미확인이고, 현재 종목 생존자 중심이다. 로컬 S&P 구성원 메타데이터는 2019-01-11까지라 전체 2018·2022 cross-sectional PIT universe와 가격 패널을 해결하지 않는다.

**판정:** SEC의 filing 정보만으로 개별 주식의 실행수익은 계산할 수 없다. 가격 권리와 완전한 상폐/PIT 매핑이 닫혀 있어 preregistration과 백테스트를 시작하지 않는다.

## 기존 저장 자료의 실제 게이트 근거

- KR 카탈로그는 FinanceDataReader/Naver 조정 OHLCV에 자동 수집·장기 저장권이 확인되지 않았다고 기록한다. 현재 상장 일봉과 부분 상폐 가격 패널의 보유 사실은 권리·완전성 증명이 아니다.
- KR KIS cache 인벤토리에는 KR/US 각 92개 CSV가 있으나, 기존 보고서는 계약·동의·취득시각·반복 오프라인 연구권 증거가 없어 `DATA_BLOCKED`로 판정했다. CSV 본문/헤더는 이번 검토에서 열지 않았다.
- KRX/FSC 일별 OHLCV와 상장종목 API는 현재 공개 범위에서 키 신청이 필요하고, 2026-12-17 예정 라이선스 변경은 현재 날짜(2026-11-28)에 아직 시행되지 않았다. 그 변경 공지만으로 PIT/상폐 전체 범위나 최종 정산값까지 증명되지 않는다.
- US Yahoo/yfinance 일봉의 자동 수집권은 명시적 사전 허가가 확인되지 않았다. 기존 현 종목 중심 패널만으로는 상장폐지 종목을 포함한 거래 universe가 완성되지 않는다. 커뮤니티 S&P 500 구성 자료는 2019년 초에 끝나고 별도 가격권리·전체 시장 범위를 해결하지 않는다.
- 기존 로컬 manifest와 메타데이터는 보고서에 기록된 범위만 재사용했다. 이번에 가격행, 공유 장부, 계정/API, 신규 데이터 다운로드에 접근하지 않았다.

## 다음 데이터 해제 조건

1. 시장별 로컬 OHLCV의 명시적 수집·보관·반복 백테스트 허가 및 파일별 source/acquisition provenance.
2. 2018/2022 포함 당시 상장 universe, 정정/상폐, 상장폐지 후 현금·주식 대가를 동일한 보안 식별자로 대사한 자료.
3. 공시/실적/개인수급을 실제 공개 가능 시각으로 재구성한 자료와 그 이후 체결 가능한 가격·비용 입력.
4. 동일한 입력과 정확한 universe에 대한 60/40 시계열 분할, 최소 OOS 200건, 기존 고정 비용·지연·귀무·다중검정 기준의 사전등록.

조건이 닫힌 동안 두 후보는 문헌 기반 연구 아이디어로만 보관한다. 수익 후보 수에 더하지 않는다.

## 출처와 저장소 기록

- 한국 PEAD: Eom, Hahn & Sohn (2019), [Pacific-Basin Finance Journal](https://www.sciencedirect.com/science/article/pii/S0927538X17305930).
- 미국 발표일 정보 과부하/PEAD: [Journal of Financial and Quantitative Analysis 연구](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/abs/attention-to-market-information-and-underreaction-to-earnings-on-market-moving-days/10D872F0E8756FF1C84971CA0C9B9B2F).
- SEC 공개 filing index/API의 날짜 필드와 timestamp 취급 범위: [SEC Accessing EDGAR Data](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data).
- 내부 데이터 게이트 근거: `data_sources/EQUITY_SOURCES.md`, `REPORT_EQUITY_LOCAL_INVENTORY_LICENSE_GATE_20261126.md`, `REPORT_EQUITY_PIT_ROUTE_RECHECK_20261127.md`, `REPORT_EQUITY_DATA_RIGHTS_GATE_20261126.md`, `REPORT_ETF_SINGLE_SERIES_GATE_20261128.md`.
- 이 보고서는 문헌과 문서/manifest 기록을 대조한 것이다. 연구 데이터 행을 열거나 성과를 생성하지 않았다.
