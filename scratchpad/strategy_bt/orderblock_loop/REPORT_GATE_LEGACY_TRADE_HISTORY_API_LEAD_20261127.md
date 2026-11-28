# Gate 구형 현물 체결 이력 API 경로 — 미검증 후보 — 2026-11-27

## 판정

Gate의 공개 API 문서는 체결 이력 endpoint와 2017년 timestamp가 있는 예시를 제공한다. 이는 잠재적인 과거 현물 체결 경로지만, 특정 고정 코호트의 이력 존재·완전성·이용권을 증명하지 않는다. 페이지는 Gate US용이므로 사용자에게 적용되는 서비스/지역 조건도 확인되지 않았다. API 호출이나 데이터 요청은 하지 않았으며, 이 경로를 연구 입력으로 승인하지 않았다.

## 문서에서 확인한 범위

- Gate API 2.0 문서에는 `tradeHistory/[CURR_A]_[CURR_B]`와 선택적 TID 인자 형식이 소개되고, TID 이후 최대 1,000개 체결을 반환한다고 적혀 있다.
- 문서의 `eth_btc` 예시 응답에는 2017-09-29 timestamp가 쓰여 있다. 이것은 문서의 예시 자료이지, 현재 endpoint가 이 체결을 보존·반환한다는 실제 요청 결과가 아니다.
- 개별 체결을 완전하게 수집할 수 있다는 보장, 과거 범위의 시작·끝, 대상 pair의 2018/2022 존재, 누락·중복 처리, 최신 심볼명과 과거 identity 연결, 4h 봉 재구성의 완전성은 확인되지 않았다.
- Gate 과거 자료 공지는 backtesting 목적을 긍정적으로 설명하지만, 서비스 약관의 지역 적용·장기 로컬 보관·파생 백테스트 결과 이용은 별도 게이트로 남아 있다. API 페이지가 Gate US 도메인에 있다는 점도 사용자 적용 여부를 단정하지 못하게 한다.

## 연구 규칙과의 대조

- 기존 Gate spot CMC201801 30자산 코호트 및 기존 고정 pair 매핑은 변경하지 않는다. API 예시 `ETH_BTC` 하나로 다른 자산의 pair나 이력을 추정하지 않는다.
- 실제 체결이 확인되더라도 체결행만으로 미체결 분의 candle, 거래 중단, 상폐 후 대가를 채울 수 없다. 2018·2022 고정 코호트, PIT 목록, terminal return, continuity, 거래비용, 다중검정, out-of-sample 기준은 별도로 통과해야 한다.
- 검색 결과에는 별도 Gate 시세 페이지의 현재 가격 스니펫이 노출됐다. 현재 가격·변동률은 저장·인용·해석에 쓰지 않았으며 2018/2022 성과 판단에도 사용하지 않았다.

## 수행 범위와 다음 허용 단계

- Gate 공식 API 문서만 열람했다. API endpoint 호출, key/계정 생성, 데이터 다운로드, ledger 접근, 가격행 열람, 백테스트는 하지 않았다.
- 현재 Gate의 지역 제한과 데이터 이용권이 해소되기 전에는 API 기능 테스트를 하지 않는다. 사용자가 보유한 권리 문서 또는 공급자의 명시적 허가가 생기면, 먼저 고정 코호트별 historical trade availability와 cursor/pagination 한계를 metadata 수준에서 검증한 별도 사전등록을 만든다.
- Gate 현물은 현재 Binance UM perpetual 연구의 대체 자료가 아니다. 현물 전용 코인 오더블록 전략은 동일한 데이터 권리·PIT·커버리지 게이트를 통과한 뒤 별도 사전등록해야 한다.

## 출처

- [Gate API 2.0 설명서 — historical trade endpoint 예시](https://www.gate.com/api2)
- [Gate의 2021년 과거자료 다운로드 안내](https://www.gate.com/help/annlist/others/21688/Gate.io-Makes-all-Historical-Data-Downloads-Available-Transactions-Depth-Contract-Snapshots-for-Quantitative-Backtesting)
- [Gate 사용자 약관](https://www.gate.com/legal/user-agreement)
