# Gate.io 현물 2018 데이터 경로 — 백테스트 목적 공식 출처 검토

조사일: 2026-11-26
범위: Gate 공식 과거 데이터 안내·현재 다운로드 페이지·사용자 약관의 공개 문구. 이 문서는 source lead 조사이며, 고정 코호트 통과나 전략 결과가 아니다.

## 결론

Gate 현물 아카이브는 2018년 가격·체결의 잠재적 무료 경로로서 기존 Gate 선물 조사보다 유망하다. 공식 발표는 모든 현물·선물 시장의 과거 데이터 다운로드를 퀀트 전략 backtest용으로 제공한다고 설명하며, 2018년 1월 현물 `ADA_BTC` 체결 파일 URL 예시를 든다. 그러나 실제 객체 존재, 30개 공통 자산의 2018/2022 기록, PIT 상장·상폐 처리, OHLCV 완전성 및 로컬 장기 보관 조건은 아직 검증되지 않았다. 따라서 현물 소스도 아직 승인하지 않으며 후보 수는 코인 0/2다.

## 공식 자료에서 확인한 사실

1. Gate의 2021-07-26 공식 발표는 과거 데이터를 퀀트 전략을 만들고 백테스트할 수 있게 다운로드하도록 했다고 설명한다. 공지 본문은 당시 “all currencies, all trading pairs” 역사 데이터를 제공한다고 적는다. [Gate 공식 과거 데이터 발표](https://www.gate.com/help/annlist/others/21688/Gate.io-Makes-all-Historical-Data-Downloads-Available-Transactions-Depth-Contract-Snapshots-for-Quantitative-Backtesting)
2. 같은 발표는 경로 형식을 `https://download.gatedata.org/${biz}/${type}/${year}${month}/${market}-${year}${month}.csv.gz`로 제시하고, 현물 예시로 `spot/deals/201801/ADA_BTC-201801.csv.gz`를 적는다. 이 문구는 2018년 현물 데이터 경로가 공식 안내에 포함됨을 보이지만, 예시 객체가 현재 존재하거나 완전하다는 검증은 아니다.
3. Gate 공식 다운로드 페이지는 현재 사용자 인터페이스의 현물·선물 캔들 다운로드 시작을 2023년 1월, 시장 깊이를 2021년 8월로 표시한다. 이는 archive의 더 오래된 파일 URL 패턴과 별개이며, 해당 UI만으로 2018 파일을 받을 수 있다고 보지 않는다. [Gate Historical Quotation](https://www.gate.com/developer/historical_quotes)
4. 과거 보고서가 참고한 Gate US User Agreement와 달리, 이번 재대사에서는 공개된 일반 Gate User Agreement와 별도 EU User Agreement를 함께 확인했다. 일반 약관은 개인·비상업 서비스 접근을 허용하되, historical CSV의 로컬 보관·가공·파생 분석을 구체적으로 규정하지 않는다. EU 약관은 Gate 콘텐츠의 수정·파생 이용을 제한하지만, 해당 지역 약관이 본 사용자에게 적용되는지 확인되지 않았다. 역사 데이터 페이지의 백테스트 목적 설명은 긍정 근거로 남기되, 이용 지역·계약 주체·약관 우선순위가 정해지지 않아 권리 승인을 하지 않는다. [일반 Gate User Agreement](https://www.gate.com/legal/user-agreement), [Gate EU User Agreement](https://www.gate.com/en-eu/legal/user-agreement)

## 고정 G 요건과 현재 격차

| 요건 | 현재 근거 | 판정 |
|---|---|---|
| 2018 자료 존재 | 공식 공지의 2018-01 ADA_BTC 체결 URL 예시 | 잠재 경로. 실제 객체 확인 안 됨 |
| 동일 30자산의 2018·2022 가격 | 공지는 모든 시장 자료라고 서술하나 심볼별 월 인벤토리는 제공하지 않음 | 확인 안 됨 |
| 고정/PIT 심볼 코호트 | 공식 과거 날짜별 상장·폐지 목록이나 안정된 자산 ID 매핑을 확인하지 못함 | 미충족 |
| 오더블록 입력 | 공지는 현물 체결·호가 자료를 안내함. 4h candle 종류, 생성법, 결측 의미는 아직 대사 안 됨 | 확인 안 됨 |
| 종결가·폐지 후 대가 | 공지에 체결·호가 파일 유형만 있고 현물 상폐 후 전환·청구 대가는 명시되지 않음 | 미충족 |
| 개인 로컬 backtest | 다운로드를 퀀트 전략 backtest 목적으로 제공한다는 공식 목적 문구가 있음 | 목적상 긍정적이나 장기 저장 범위 미확인 |
| 기존 Gate 선물 연구 대체 | 현물 체결은 무기한 계약의 mark/funding/contract mechanics를 포함하지 않음 | 비동등. 현물 전용 별도 전략만 가능 |

## 다음 검증 단계

1. 결과를 보기 전에 2018년 1월 object inventory에서 자산을 선택하는 규칙과 2022년 동일자산 재검증 조건을 사전등록한다. 현재 `CRYPTO_35.csv` 선물 유니버스를 Gate 현물 상장 코호트인 것처럼 간주하지 않는다.
2. 데이터 저장·가공 범위는 Gate 공식 공지 및 적용 User Agreement를 대조한다. 현물 개인 연구용 다운로드가 명백히 허용되는 범위에서만 정적 파일 메타데이터 요청을 수행한다. 적용 법인·지역 또는 보관 조건이 불분명하면 이용권 미확인으로 닫아 둔다.
3. 승인 뒤에만 가격 내용을 열기 전 정적 메타데이터로 후보 심볼 월별 객체 존재를 일괄 확인한다. 30개 미만이거나 지정 파일이 빠지면 데이터 받기 전에 실패로 기록한다. 30개 이상인 경우에도 이는 2018년 1월 관측된 자산 목록의 후보일 뿐, 상장 시점·중간 폐지·2022년 지속성을 별도로 증명해야 한다.
4. G의 2026-06-01 cutoff를 강제하고, cutoff 이후 행은 파일 읽기 단계에서 차단한다. 데이터 적격성·PIT·정합성·실행모형을 통과하기 전에는 전략 성과시험과 공용 장부 기록을 시작하지 않는다.

## 실행하지 않은 작업

Gate URL에 정적 HTTP HEAD로 메타데이터만 요청했다. 공식 공지의 예시 파일 `spot/deals/201801/ADA_BTC-201801.csv.gz`는 HTTP 200, `application/gzip`으로 응답했고 응답 본문 다운로드 바이트는 0이었다. 이는 그 단일 거래 파일 객체가 현재 요청 시점에 있다는 증거다. 캔들 커버리지·다른 월·다른 심볼·2018/2022 공통 코호트는 전혀 검증하지 않는다.

파일·계정·키를 만들거나 데이터 본문을 내려받지 않았다. 가격 행을 읽지 않았고, 백테스트·장부 접근도 하지 않았다. 이 단일 HEAD 응답으로 Gate 현물 경로의 데이터 게이트가 열린 것은 아니다.

## 사전등록 probe 결과 — ADA_BTC 4h 월별 객체

위 사전등록 범위의 24개 URL에 대해 정적 HEAD만 수행했다. 결과는 2018년 12/12, 2022년 12/12가 모두 HTTP 200이었다. 2018 객체 길이는 2,572–4,196 bytes, 2022 객체 길이는 3,265–3,898 bytes로 응답했다.

| 연도 | 월별 Content-Length (bytes; 01→12) | 객체 존재 |
|---|---|---:|
| 2018 | 4196, 3664, 3854, 3799, 3896, 3434, 3698, 3270, 3281, 2572, 3067, 3318 | 12/12 |
| 2022 | 3821, 3265, 3665, 3524, 3768, 3719, 3759, 3861, 3817, 3898, 3750, 3735 | 12/12 |

이는 월별 압축 파일 객체가 있다는 증거일 뿐, 각 파일에 유효 봉이 있는지, 시간축이 연속인지, 30개 코호트가 있는지 입증하지 않는다. 4h 파일의 본문을 검토하려면 본문을 읽기 전용으로 저장소 내부에 내려받아 내용 검증하는 별도 사전등록이 필요하다. 여전히 G 미통과다.

## 사전등록 콘텐츠 QA — ADA_BTC 단일 pair 결과

사전등록된 24개 candle 파일(총 86,631 bytes)과 2018년 `spot/deals` 파일 12개(총 1,582,047 bytes)를 다운로드했다. 총 36개 원본은 모두 canonical 경로 `trading_data/external/crypto/gate/spot_ada_btc_4h_2018_2022_qa/` 아래에 있고 `.gitignore` 규칙으로 제외된다. 각 파일의 크기·원 URL·SHA-256은 그 폴더의 `SOURCE_MANIFEST.csv`, 요약 결과는 `QA_SUMMARY.json`에 저장했다.

- Official archive 문서의 spot candle field order(`timestamp, volume, close, high, low, open`)에 맞춰 6필드 CSV를 해석했다. 2018년 2,114행, 2022년 2,190행, 합계 4,304행이다. 각 월 파일은 시간순·timestamp 고유였고, timestamp는 4h UTC grid에 정렬됐다. 비정상 길이 행, 비유한/비양수 OHLCV, OHLC 관계 위반은 0건이었다.
- 2022년 전체 2,190개 expected 4h slot이 모두 존재했다. 2018년에는 expected 2,190 slot 중 2,114개가 있어 76개가 빠졌다. Gate 공식 체결 아카이브에서 2018년 117,072건의 체결 timestamp를 대사했을 때 결손 slot 76개 모두에 기록 체결이 없었다. 따라서 관측된 결손은 이 아카이브 체결기록 기준으로 무거래 구간과 일치한다. 이는 exchange 체결원장의 외부 독립 검증이나 매매 가능성 증명이 아니다.
- 결론: **ADA_BTC 4h의 2018/2022 파일 형식·월 커버리지 QA 통과, 2018 결손은 archived deals 기준 무거래 구간과 일치.** 그래도 단일 asset이고 월별 listing history·상폐 종결대가·30자산 PIT·order execution·비용 스트레스가 없으므로 G 통과가 아니며 전략 수익시험도 하지 않았다.

이 다운로드는 Gate의 공식 공지가 해당 자료를 퀀트 backtest 지원용으로 제공한다고 밝힌 범위에서 사용자 본인의 비공개·비상업 원자료 QA 용도로 제한했다. 자료를 공개·재배포하거나 상업적으로 사용하지 않았다. 적용 약관의 지역별 세부사항 및 장기 보관에 대한 별도 법률 해석은 수행하지 않았다.

## 사전등록 coverage matrix — CMC 2018-01 표시 상위 30

Gate archive에서 더 넓은 고정 후보를 살펴보기 위해 CMC 2018-01-01 historical snapshot의 화면 순서상 첫 30개 자산과 Gate pair 문자열을 별도 사전등록했다. 30 pair × 24개월, 총 720개 archive URL에 HTTP HEAD만 요청했다. 결과 matrix와 요약은 canonical 데이터 폴더의 `CMC201801_TOP30_MONTH_MATRIX.csv` 및 `CMC201801_TOP30_MATRIX_SUMMARY.json`에 저장했다. 모든 720개 job은 유일하고, 200 객체 531개·404 객체 189개·기타/네트워크 오류 0개였다. 응답 본문은 받지 않았다.

| 기간 | HTTP 200 월 객체 | 404 월 객체 | 연중 12/12 객체 pair | 일부 월만 존재 | 전월 부재 |
|---|---:|---:|---:|---:|---:|
| 2018 | 255/360 | 105/360 | 19/30 | 3/30 | 8/30 |
| 2022 | 276/360 | 84/360 | 23/30 | 0/30 | 7/30 |

이는 고정한 Gate pair 문자열의 월별 객체 결과다. 2018년에 30개 모두의 자료가 필요하다는 기준에 미달하며, 해당 pair 매핑만으로는 Gate Spot 30자산 G를 입증하지 못한다. 다만 404는 그 심볼 자산이 Gate에서 거래되지 않았다는 최종 증거가 아니다. 다른 정식 pair 표기·quote, 거래소 상장시점 또는 상폐 후 처리 여부를 확인해야 한다. 예를 들어 매핑한 `USDT_BTC`는 0/12인데 `BTC_USDT`는 존재하므로 해당 항목은 역산 가능한 별도 환율쌍인지 확인 전까지 미확정으로 둔다. 매핑·시장 ID를 결과에 맞춰 교체하지 않는다.

따라서 다음 단계는 2018년 당시 Gate의 공식 pair 이름·상장/폐지 이력과 CMC canonical asset identity를 독립적으로 대조해 매핑 오류와 실제 미상장을 구분하는 것이다. 비성과 metadata에 근거한 새 crosswalk 사전등록만 허용한다. 이 단계에서도 고정된 30자산과 분모를 바꾸지 않으며, 완전한 PIT·2022 보유·상폐 closeout이 증명되지 않으면 해당 CMC 코호트는 Gate G에 실패한 것으로 유지한다.

## 공식 공지 기반 pair 교차검증 및 후속 HEAD 실패 — 2026-11-26

기존 2018 CMC snapshot 코호트 중 일부 ticker의 단일 `*_BTC` 매핑이 틀렸거나 불완전할 수 있어, Gate 공식 공지의 당시 거래 pair 표기를 검색했다. Gate 공지는 2018-02 XLM을 `XLM_USDT`, `XLM_BTC`, `XLM_ETH`로 거래 개시한다고 밝히고, TRX는 2018-05 메인넷 전환 공지에 `TRX_USDT`, `TRX_ETH`를 적었다. Gate의 NANO/XVG 상장 공지는 두 자산의 `_USDT`와 `_BTC` pair를 열거한다. 이는 ticker가 Gate에서 거래됐다는 출처 증거지만 2018년 모든 달의 존속, 캔들 archive 완전성, 데이터 권리를 입증하지 않는다.

이에 별도 사전등록 `PREREG_GATE_SPOT_OFFICIAL_ALT_PAIR_COVERAGE_20261126.md`를 만들고, 가격 본문 없이 공식 공지로 고정한 대체 pair 6개(`TRX_USDT`, `TRX_ETH`, `XLM_USDT`, `XLM_ETH`, `NANO_USDT`, `XVG_USDT`)의 2018/2022 월 객체 HEAD 144건을 시도했다. 응답 metadata 파일은 `trading_data/external/crypto/gate/official_alt_pair_coverage_20261126/OFFICIAL_ALT_PAIR_MONTH_OBJECTS.csv`에 보존했다. 144/144 요청 모두 DNS 이름해석 오류(`nodename nor servname provided, or not known`)였고 HTTP 상태를 얻은 요청은 0건이다. 그러므로 결과는 객체 부재나 404가 아니라 **미확인/네트워크 실패**다. 이 배치에서는 응답 본문을 받은 바 없다.

코드·설정 파일 범위에서 폐기 데이터 경로 문자열의 정적 검색 결과는 0건이었다. 이는 해당 실행 실패의 작성자나 외부 도구의 동작 주체를 특정하지 못한다. 금지 경로 자체를 조회하지 않았고, 따라서 그 위치의 파일·폴더 유무나 생성 시각도 확인하지 않았다. 경로 강제 규칙은 `AGENTS.md`와 `CODEX.md`의 실행 전 fail-closed 항목으로 강화했다. `CLAUDE.md`에는 이미 동등한 금지 및 사전 점검 규칙이 있다.

**현재 판정:** 공식 자료는 기존 pair 누락 가능성을 확인했지만, 144개 archive 객체 결과는 DNS 차단 때문에 알 수 없다. 30개 자산 코호트, PIT·상폐 처리, 데이터 권리, 전략 성과, 비용·OOS·forward 검증은 여전히 미입증이며 G 통과 후보는 아니다.

## 후속 identity 감사에 따른 crosswalk 정정 — 2026-11-26

별도 사전등록 공식 pair identity 감사에서 Gate의 당시 `BCC`는 Bitcoin Cash(BCH)의 ticker였음이 확인됐다. CMC 2018-01-01 고정 코호트의 20위 BCC 자산은 BitConnect이므로 기존 `BCC_BTC` 행은 자산 오매핑이다. 기존 720 HEAD 수치(2018: 19/30 pair-string 12/12, 2022: 23/30)는 그 사전 고정된 문자열 목록에 대한 archive-object 결과로만 남기며, 자산 단위 30자산 coverage로 해석하지 않는다. 올바른 CMC BitConnect pair가 Gate에 없었다고 이 404만으로 단정할 수 없다.

Gate 공식 공지는 2017-10의 BTC_USDT 등 여러 USDT quote pair를 적었고, 기존 crosswalk의 `USDT_BTC`는 해당 공지의 방향과 반대다. 별도 crosswalk 사전등록에서는 이를 방향 미입증으로 분리했다. 공식 공지로 보강한 30자산 상태는 기준일 전 9, 기준일 후 9, BCC identity 충돌 1, USDT pair 방향 미입증 1, 현 검색 범위 미확인 10이다. 이는 공지 검색 범위의 근거 개수이며 시장의 실제 상장·부재 전체를 판정하지 않는다. 자산별 출처와 미확인 정의는 `REPORT_GATE_OFFICIAL_PAIR_IDENTITY_AUDIT_20261126.md`에 있다.

또한 이 matrix는 Gate **spot** archive다. Gate 2018-12 perpetual FAQ는 EOS_BTC 계약을 당시 미개설로 표시하고, XMR/XLM perpetual 개시 공지는 2019-01-17이다. 따라서 spot 캔들·체결 객체를 funding이 있는 perpetual 전략 자료로 대체하지 않는다. [2018 Gate perpetual FAQ](https://www.gate.com/pt/help/futures/futures/16695), [XMR/XLM perpetual listing](https://www.gate.com/es/announcements/article/16746). 기존 다운로드 ADA_BTC 단일 pair의 QA도 이 코호트·perpetual·G 조건을 채우지 않는다.

## 추가 권리 재대사 — 백테스트 안내와 User Agreement 적용범위 (2026-11-26)

Gate 공식 Historical Quotation 페이지는 최근 연도 데이터를 “전략을 정확히 백테스트”하는 용도로 제공한다고 설명하고, archive 형식에 futures 거래·캔들·mark price·funding 업데이트·실제 funding 반영 자료가 있음을 보여준다. 하지만 같은 페이지의 선물/현물 자료 이용에 적용될 계약상 보관·가공 범위를 이 설명만으로 확정하지 않는다. [Gate Historical Quotation](https://www.gate.com/developer/historical_quotes)

현재 Gate 일반 User Agreement는 2026-07-22 갱신본으로, 서비스 IP를 사이트·서비스에 필요한 비상업/개인 사용으로 제한한다고 적고, 거주지에 따라 서비스가 제한될 수 있다고 한다. 이 일반 약관의 데이터 분석 결과·파생 백테스트 산출물에 대한 구체 범위는 확인되지 않는다. [Gate User Agreement](https://www.gate.com/legal/user-agreement)

별도의 Gate EU User Agreement는 2026-09-23 갱신본이며 제20조에서 Gate 콘텐츠의 개인/내부 서비스 이용 라이선스를 주되, 수정 또는 파생 이용을 허용하지 않는다고 적는다. 이 EU 약관이 본 연구자와 공개 historical archive에 적용된다고 단정할 수 없고, 백테스트용 자료 안내와의 계약 우선순위도 불명확하다. [Gate EU User Agreement](https://www.gate.com/en-eu/legal/user-agreement)

Gate 일반 이용약관은 South Korea를 서비스 제한 지역 목록에 명시한다. 공개 historical download 경로에 대한 지역별 접근·이용 약관이 같은 제한에 어떻게 적용되는지, 사용자의 위치·계약 주체·실제 동의 약관을 확인하지 않았으므로 이를 본 데이터 권리의 최종 판정으로 확대하지 않는다. [Gate User Agreement, restricted locations](https://www.gate.com/legal/user-agreement)

**재판정:** historical page가 퀀트 백테스트 목적을 명시하는 점은 긍정 근거지만, 적용 약관·대한민국 거주자 적용성·원자료 장기 보관과 파생 결과 이용은 여전히 모호하거나 상충한다. Gate 데이터는 후보 경로(lead)로 유지하되, 이 권리 문제 해소 전에는 새 Gate 자료를 내려받거나 전략 검증 입력으로 확장하지 않는다. 기존 ADA_BTC 단일 pair 파일 QA는 30개 코호트 G를 입증하지 않는다. Gate 관련 후보는 0/2다.

## 공식 현물 캔들 API 기술경로 확인 — 2026-11-26

Gate API v4의 공개 `GET /spot/candlesticks` 설명은 인증 없는 요청으로 시장 캔들을 조회할 수 있고, `currency_pair`, `from`, `to`, `interval`을 받으며 요청당 최대 1,000개 시점을 반환한다고 명시한다. 지원 구간에는 1h와 4h가 포함된다. 따라서 기술적으로 과거 봉을 시간 구간별로 나눠 요청할 API는 존재한다. [Gate API v4 문서](https://www.gate.com/docs/apiv4/index.html)

문서는 상장폐지 pair의 역사 응답 보장, 최초 보존 시점, 수정·누락 이력, 개인 로컬 장기 보관 및 파생 백테스트 결과 권리를 명시하지 않는다. Gate 약관의 대한민국 거주자 적용 제한도 해소되지 않았다. 이 문서 조사만으로 해당 공개 endpoint를 호출해도 된다고 판단하지 않았다.

2026-11-26 현재 Gate 일반 User Agreement 페이지를 직접 다시 확인했다. 제2.5조는 South Korea를 Restricted Location에 열거하고, 제2.6조는 해당 지역에 있는 사용자가 사이트·서비스 접근을 즉시 중단하도록 적는다. 제1.3(h)조는 활동 목적에 지정된 접근 수단만 허용한다. 공개 API 문서의 존재만으로 지역 제한을 해소하지 않는다. 사용자의 실제 접속 위치·계약 적용범위는 이 조사에서 확인하지 않았다. [Gate 현행 User Agreement](https://www.gate.com/legal/user-agreement)

**판정:** API 기술 범위는 추가로 확인했지만 데이터 권리와 상폐 코호트는 여전히 차단이다. 조회 요청, 다운로드, 인증·계정 생성은 하지 않았다. 이 경로는 현재 G 데이터 경로로 승인하지 않는다. spot 봉을 기존 funding 포함 perpetual 연구에 합치지 않는다.
