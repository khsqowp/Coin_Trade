# 한국·미국 주식 로컬 자료 재점검 — 보유 인벤토리와 이용권 분리

확인일: 2026-11-26

접근 범위: `/Users/user/CODE/Coin_Trade/trading_data/` 내부 파일 목록·크기·`MANIFEST.csv` 설명 및 프로젝트 문서만 확인. 가격 parquet 행, 폐기된 경로, 외부 자료 다운로드는 열지 않았다.

## 결론

주가 파일은 저장소 내부에 이미 있다. 하지만 파일이 존재한다는 사실은 적법한 수집·장기보관·반복 백테스트 권리, 완전한 point-in-time 유니버스, 상장폐지 최종 회수가격을 증명하지 않는다. 현재 자료는 사용권과 PIT/무결성 게이트가 확인되지 않아 전략 연구 입력으로 승인하지 않았다. 한국 0/2, 미국 0/2 후보다.

## 로컬 자료 인벤토리

| 시장 | 파일 | 행수 / 크기 | manifest 출처 | 현재 확인 범위 |
|---|---|---:|---|---|
| 미국 | `external/equities/us/yahoo_daily_us_stocks.parquet` | 10,885,803 / 190,515,494 bytes | Yahoo Finance via yfinance, 전체기간 일봉 | 보유·출처·범위만 확인. 자동 수집 허가, PIT 전체 유니버스, 상폐 회수값, 계약상 저장·분석 권리는 미확인 |
| 미국 | `external/equities/us/sp500_historical_components_fja05680.parquet` | 2,595 / 80,566 bytes | 커뮤니티 S&P 500 이력, 1996-01-02~2019-01-11 | 설명과 범위만 확인. 전체 미국 시장이 아니며 구성원 가격 행의 생존편향·라이선스 대사 미실시 |
| 한국 | `external/equities/kr/daily_stocks_current.parquet` | 6,516,623 / 99,313,276 bytes | FinanceDataReader / Naver fchart 조정가격 | 보유·출처만 확인. 자동 수집 허가, PIT·기업행위·연속성 미확인 |
| 한국 | `external/equities/kr/daily_stocks_delisted.parquet` | 2,345,921 / 36,555,538 bytes | FinanceDataReader / Naver fchart 조정가격 | 프로젝트 과거 노트는 4,229개 상폐 코드 중 1,190개만 가격을 돌려받았다고 기록. 최종 회수가격 패널은 아님 |
| 한국 | `external/equities/kr/listing_krx_current.parquet`, `listing_krx_delisted.parquet` | 각각 172,261 / 139,200 bytes | FinanceDataReader / KRX KIND 목록 | 종목목록 메타데이터만 확인. 일별 가격·폐지 후 대가가 아님 |

동일 디렉터리에는 미국 파일 8개, 한국 파일 7개가 있다. 위 수치와 manifest SHA는 로컬 `trading_data/external/equities/MANIFEST.csv`에 기록된 메타데이터다. 이번 확인에서 해당 parquet의 시장가격 행을 읽거나 해시를 재계산하지 않았다. 기존 KR PIT 노트는 membership 6,973행(상폐 4,204 + 현재상장 2,769), universe와 membership 간 market 라벨 불일치, 상폐 가격을 받은 1,190/4,229개라는 한계도 기록한다. 이 통계는 과거 보고서 기록이며 이번 턴에 원자료에서 재계산하지 않았다.

## 공식 이용 조건 대조

- 네이버 법적 고지는 사전 허락, 네이버가 제공한 적법한 API, 또는 허용된 robots 범위를 제외하고 자동화된 수단으로 네이버 서비스에 접속하거나 정보를 수집하는 것을 금지한다고 명시한다. 기존 Naver fchart 파일은 개인 연구라는 목적이나 로컬 보유만으로 자동 수집·장기보관 권한이 확인되지 않는다. [네이버 법적 고지](https://policy.naver.com/rules/disclaimer.html)
- Yahoo 미국 이용약관은 명시적 사전 허락 없이 자동화 수단으로 Yahoo 서비스의 데이터를 수집하는 것을 금지한다. 현재 확인된 로컬 manifest는 yfinance 경로를 기록하지만 자동 수집 허가나 별도 데이터 라이선스를 증명하지 않는다. [Yahoo 이용약관](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html)
- KRX는 개인투자자가 단순 참고 외 목적으로 시세정보를 사용하려면 별도 계약이 필요하다고 안내한다. 코스콤 시장정보 정책은 실시간 정보의 계량분석·포트폴리오 관리 등 비조회형 이용에 신고·요금 규칙을 두고, 지수 산출 또는 거래 금융상품 생성·가격도출 목적에는 사전동의를 요구한다. 이 자료만으로 과거자료를 이용한 개인 비공개 전략 백테스트가 어느 계약 범위에 해당하는지 판단하지 않는다. [KRX 데이터 수신·계약 안내](https://openapi.krx.co.kr/contents/OPP/DATA/OPPDATA003.jsp), [코스콤 시장정보 이용정책](https://data.krx.co.kr/inc/datasale/Market%20Data%20Usage%20Polices_ko.pdf?v=20230121_1)

## 해석과 다음 단계

“외부 공개를 하지 않는다”만으로 데이터 공급자의 자동 수집·복제·보관 권리가 생기지 않는다. 동시에 현재 확인된 문서만으로 개인 비공개 연구 자체가 전면 금지라고도 단정할 수 없다. 결론은 **기존 자료 사용권이 미확인**이라는 것이다. 저장소 경로를 내부로 고정한 조치는 파일 권리와 별개다.

다음 단계는 이미 보유한 KIS·KRX·Yahoo·Naver 관련 이용약관 동의/계약/사전허가 증거를 메타데이터만으로 확인하는 것이다. 적격 권리 증거가 확인된 데이터만 대상으로 별도 고정 코호트의 PIT 구성원, 상폐·합병 종결가, 분할·배당 조정, 날짜 연속성, 가격 이상치를 검증할 수 있다. 허가가 확인되지 않은 Naver·Yahoo 자동 수집 자료는 백테스트에 투입하지 않는다. KRX API 키·계정 생성, 외부 문의, 계약, 구매, 자동수집 및 백테스트는 이 재점검에서 수행하지 않았다. 후보 수는 한국 0/2, 미국 0/2로 유지한다.

## 현재 체크아웃 재대사 — 파일명·manifest 메타데이터만 확인

2026-11-26 후속 점검은 가격 행을 열지 않고 저장소 내부의 `trading_data/external/equities/` 파일명과 `MANIFEST.csv`의 해당 네 행만 다시 읽었다. KR/US 하위 폴더에는 가격·상장목록 parquet만 있고 라이선스·계약·허가 증빙 파일은 발견되지 않았다. 이는 해당 하위 폴더의 파일명 점검 결과일 뿐, 저장소 전체나 사용자 외부 보관물에 증빙이 전혀 없다는 증명은 아니다.

manifest에서 확인한 현재 메타데이터는 미국 Yahoo 일봉 10,885,803행, 1962-01-02~2026-11-19, 출처 `Yahoo Finance via yfinance`; 한국 현재종목 일봉 6,516,623행, 2007-06-05~2026-11-20; 한국 상폐종목 일봉 2,345,921행, 1996-01-30~2026-11-19, 두 한국 파일의 출처는 `FinanceDataReader.DataReader (Naver fchart, adjusted prices)`; 커뮤니티 S&P 500 구성 2,595행, 1996-01-02~2019-01-11이다. manifest는 전체 393개 항목이며 해당 네 항목의 SHA-256은 행 메타데이터로 확인했을 뿐 parquet 내용을 재해시하지 않았다.

미국·한국 파일의 기록 종료일은 2026-06-01 봉인 기준 이후다. 이번에는 manifest 메타데이터만 열었고 이후 가격 행은 읽지 않았다. 해당 파일을 향후 승인된 실험 입력으로 검토하더라도 파일 전체를 로드한 뒤 잘라내지 말고, 저장 단계에서부터 2026-06-01 이전 행만 선택하는 경로를 별도로 검증해야 한다. 기록된 출처와 해시는 수집·보관 권리나 PIT·상폐 완전성을 입증하지 않으므로 현재 후보 판정은 변하지 않는다.

## 재확인 — KIS 캐시 권리 증거 파일명 점검 (2026-11-26)

저장소 내부 `trading_data/market_data/kis-cache/`의 파일명만 다시 열거했다. 확인된 파일은 `KR_*.csv` 92개와 `US_*.csv` 92개, 합계 184개뿐이었고, 이 캐시 폴더에서는 별도 계약·동의·라이선스 파일명이 나오지 않았다. 가격 CSV 본문이나 헤더는 읽지 않았다. 프로젝트의 카탈로그와 기존 KIS 보고서는 출처 경로·API 이용을 기록하지만, 데이터 취득 당시 승인/약관, 저장기간, 장기 반복 연구권을 증명하는 별도 자료는 검색 범위에서 확인되지 않았다. 이는 저장소 내 해당 캐시/문서 범위의 검색 결과이며, 사용자 외부 보관물의 부재를 뜻하지 않는다. 기존 KIS 파일을 사용 가능한 자료로 승격하지 않는다.

### 보유 KIS 캐시 압축본·xattr 메타데이터 추가 감사 — 2026-11-26

별도 독립 메타데이터 점검에서 `trading_data/market_data/kis-cache/`는 KR CSV 92개와 US CSV 92개, 총 184개 regular file로 확인됐다. 각 파일의 생성/수정시간은 2026-11-12~2026-11-20 구간이지만 이는 취득 시각인지 복사·압축 시각인지 구별하지 못한다. 파일명은 현재 ticker/ETF처럼 보이는 구성이며 delisted status나 PIT membership을 나타내는 이름은 없었다. 가격 행·헤더는 열지 않아 파일별 기간이나 실제 종목 universe는 확인하지 않았다.

`trading_data/market_data/33__kis_cache.tar.zst`는 11,674,323 bytes, 2026-11-20 21:33 KST 생성/수정으로 기록됐다. archive member 목록에는 `.kis-cache/{KR,US}_*.csv` 184개만 있으며 README·license·consent·contract·manifest/provenance member는 없다. 옆의 `.sha256` 파일들은 바이트 체크섬 대사 자료이지 원천·수집권·보관권·PIT의 증거가 아니다. 해당 폴더·압축본에 xattr 권리/출처 기록도 나오지 않았다.

기존 KIS 권리 메모(`docs/research/kis_openapi_personal_cache_rights_20261124.md`)는 약관상 개인 업무 목적 사용 및 제3자 제공 금지를 정리하지만, 취득 당시 본인 승인, 과거 응답 보관, 장기 로컬 저장, 반복 오프라인 백테스트를 명시적으로 결론내리지 않는다. 따라서 새 메타데이터 감사 후에도 KIS cache는 `DATA_BLOCKED`다. 이미 보유한 별도 계약/동의/취득기록이 존재하면 저장소 내부 문서 사본의 비가격 메타데이터를 먼저 확인할 수 있지만, 그 외 증거 없이 cache 행을 연구에 투입하지 않는다.
