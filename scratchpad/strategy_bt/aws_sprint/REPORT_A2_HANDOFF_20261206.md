# A2 인계 — NEWI-08 · NEWI-25

**두 가족 모두 Stage 0 `DATA_BLOCKED`.** 2018-10-26까지 당시에 공개된 DSPX 관측이 0건이다.

| 가족 | 계획 | 데이터 게이트 | 분모 예약 |
|---|---|---|---:|
| NEWI-08 | DSPX 게이트로 SPY 코어와 SPDR 섹터 모멘텀을 결합하는 16셀 | DSPX 소급 산출. 계획의 XLB 등 섹터 ETF는 승인 11종 밖 | 0 |
| NEWI-25 | DSPX와 CNDR/BFLY/VPD의 상대성과로 ETF를 전환하는 16셀 | DSPX 소급 산출. 계획의 RSP는 승인 11종 밖 | 0 |

## 확인 근거

- `.venv/bin/python scripts/research/registry.py list` 280건과 병행 레인 배정을 확인했다. NEWI-08·25의 기존 실행은 확인되지 않았다. A1 지시의 NEWI-08 조건부 대체는 A2 본배정과 겹친다. A2 본배정에서 확인한 데이터 차단은 A1 조건부 대체에도 적용된다. 과거 L/N/Q 프롬프트에 NEWI-08이 검토 후보로 언급되지만 실행 등록은 없다. 계획의 섹터 ETF와 RSP는 레인 T 사전등록에 명시된 승인 목록 밖이며, Yahoo 전체 패널은 연구 사용 보류 상태다. [PLAN_I_RESULT_DRIVEN_20261205.md](PLAN_I_RESULT_DRIVEN_20261205.md), [PREREG_US_LANE_T_20261206.md](PREREG_US_LANE_T_20261206.md), [EQUITY_SOURCES.md](../../../data_sources/EQUITY_SOURCES.md)
- CBOE/S&P DJI 방법론은 2014-06-19부터 2023-09-15까지를 사후 계산 종가로 구분한다. CBOE는 2023-09-27에 출시했다고 발표했다. 방법론 표의 2023-09-15 출시일과 대외 출시일 모두 TRAIN 컷오프 이후다. 사후 계산은 유효한 개별 종목 분산이 없을 때 해당 종목을 제외하고 나머지 종목의 비중을 다시 계산한다. 실시간 방식은 조건에 따라 직전 분산을 이월한다. 다음 시가 체결이나 1봉 지연으로 과거 공개 시점 문제를 해소할 수 없다. [CBOE/S&P DJI 방법론](https://cdn.cboe.com/resources/indices/documents/methodology-the-dispersion-index.pdf), [CBOE 출시 확인](https://www.cboe.com/insights/posts/strong-year-to-date-gains-for-cboes-vpd-vpn-spen-indices/)
- `trading_data/cache/orderblock/train_split/2018-10-26/cboe_index_history_train.parquet`의 Parquet 날짜 통계가 컷오프 이내임을 확인한 뒤 `index/date/close`만 읽었다. SHA-256은 `107b7ff639d362a622fc04f8d4f43453e0625ca26249884b69d19521ec60d0bb`이다. DSPX 1,099행 중 양의 유한 종가는 1,098행(2014-06-19~2018-10-26), 0값은 1행(2018-02-08), 결측·중복 날짜는 각각 0건이다. CNDR 8,155행, BFLY 8,155행, VPD 2,756행의 양의 유한 종가가 존재해도 DSPX 공표 시점은 달라지지 않는다. 공식 산식에서 0이 나올 수 있다. 이 행의 0값은 관측 사실로만 기록했다.

## 독립 데이터 게이트 검토

A2 서브에이전트가 공식 방법론, 출시 문서, 계획과 승인 범위를 독립 대조했다. Stage 0 중단 판정은 **PASS**다. 실행 BLOCKER 2건은 컷오프 내 당시에 공표된 DSPX 부재와 계획 ETF의 승인 범위 초과다. MINOR 1건을 반영해 DSPX 0값을 관측 사실로만 기록했다. 로컬 행 수·해시·레지스트리는 작성 세션이 확인했다. [CBOE 2023-09-29 출시 공지](https://cdn.cboe.com/resources/trader_news/2023/Trader-E-News-9-29-23.pdf#page=1)

## 총괄 실행 인계

- 실행 명령 없음. 예상 결과 파일 없음. `trading_data/aws_sprint/a2/raw/` 및 매니페스트 생성 0건.
- 사전등록 동결·SHA 예약, 러너 구현, 합성 테스트, 코드리뷰는 데이터 게이트에서 중단했다. 계획 32셀 중 예약 0셀, 실제 TRAIN·TEST·홀드아웃 열람 0회, 장부 추가 0행, AWS 호출·지출 0건이다. 전략 성과와 G 자격은 확인 안 됨.
