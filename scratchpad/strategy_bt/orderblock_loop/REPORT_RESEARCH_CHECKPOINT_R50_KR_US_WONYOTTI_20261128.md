# 연구 체크포인트 — R50, 국장·미장 자료 게이트, 워뇨띠 해석

확인일: 2026-11-28

## 작업 상태

이번 체크포인트는 R50 실행 준비, 한국·미국 공식 자료 경로 대사, 워뇨띠 공개 기록 해석 한계를 한곳에 정리한다. 전략 성과 후보나 G 통과를 새로 추가하지 않았다.

## R50 단일 탐색 후보

- 사전등록된 질문은 4시간봉 BOS 직전의 정확히 3개 연속 반대색 봉을 하나의 origin zone으로 묶는 것이 기존 마지막 반대봉 zone보다 첫 재방문 성과를 바꾸는지다. 기존 R4 `volume_displacement`와 겹치는 origin candle volume 임계값 제안은 독립 리뷰에 따라 폐기했다.
- Cohort는 23개 고정 종목, 2022-01~2026-05의 월별 메타데이터 53개월이다. 이는 2018 데이터와 25/29 고정자산 기준을 충족하지 않아 G/core 후보가 될 수 없다. 공식 원본 `.CHECKSUM`과 로컬 Parquet 변환 계보도 대사되지 않았다.
- 저장소 내부 가상환경에서 합성 테스트 27/27이 통과했다. 전체 12개 소스 해시가 `R50_SOURCE_HASHES.json`과 일치하며, 독립 코드 리뷰는 fixed-screen pass/fail 계산, 컷오프, 경로, 원샷 출력 가드를 확인했다. 합성 테스트는 실제 3,657개 파일 해시와 53개월 peak-memory 동작을 검증하지 않았다.
- 가격 데이터 행을 읽거나 백테스트하지 않았다. `df -h /Users/user/CODE/Coin_Trade`는 28 GiB 여유를 보였고 AGENTS의 40 GiB 최소 실행 기준보다 낮아 대형 데이터 처리를 중단했다. 디스크 정리나 파일 삭제는 하지 않았다. 기대된 `R50_OOS_RESULT.json`과 원샷 claim 파일은 경로 존재 여부만 확인했고 현재 충돌은 없었다.
- 앞서 잘못 선택된 Xcode Python이 `NSCachesDirectory` fallback 경고를 출력했다. 저장소 밖 쓰기가 실제 발생했는지는 알 수 없으며, 외부 경로를 확인하거나 정리하지 않았다.

## 저장 경로 지침 대사

저장소의 `AGENTS.md`, `CODEX.md`, `CLAUDE.md` 모두 데이터 루트를 `/Users/user/CODE/Coin_Trade/trading_data/` 하나로 고정하고, 시스템 임시·홈 캐시·외부 경로를 금지하며, 폐기 경로를 존재 확인조차 하지 못하게 한다. 세 문서가 이미 일치해 중복 지침을 덧붙이지 않았다. 이 작업에서 deprecated 경로는 열거나 검색하거나 쓰지 않았다. 실행·캐시·임시 환경은 canonical data root 아래로 고정했다.

## 한국 공식 자료 경로

신규 독립 경로는 확인되지 않았다. 금융위원회/KSD 「주식발행정보」는 기존 공식 보고서에서 반복 심사된 동일 API ID 15043423과 같은 자료 경로라 중복으로 종결했다. 공식 카탈로그는 상장·상폐 날짜와 발행·일부 보호예수 정보를 설명하지만 일별 OHLCV, 과거 PIT 전체 종목 구성, 상폐 후 최종 회수대가, 개인 로컬 장기 보관·가공·반복 백테스트 권리를 모두 보장하지 않는다. 데이터 게이트는 닫혀 있다. [KR 경로 대사 보고서](REPORT_KR_OFFICIAL_ROUTE_AUDIT_20261128.md), [금융위 공식 카탈로그](https://www.data.go.kr/data/15043423/openapi.do)

## 미국 공식 자료 경로

신규 독립 경로는 확인되지 않았다. Cboe Equity EOD는 기존 2026-11-28 자료 경로 보고서에서 이미 검토된 상품이다. 공식 설명상 일별 OHLCV와 2010년 이후의 명목 기간은 있으나, 제품은 주문/라이선스 계약 기반이고 기본 계약은 별도 서면 허가 없이 전략 제작을 허용하지 않는다. BZX listing/corporate-action 자료는 전체 미국 PIT 구성이나 상폐 후 회수대가 완전성을 증명하지 않는다. 데이터 게이트는 닫혀 있다. [US Cboe 중복 대사 보고서](REPORT_US_CBOE_ROUTE_DUPLICATE_AUDIT_20261128.md), [Cboe 제품 설명](https://datashop.cboe.com/equity-eod-summary), [Cboe 라이선스](https://datashop.cboe.com/documents/Cboe_LiveVol_DataShop_License_Agreement.pdf)

두 시장 모두 조사 중 가격행·API·키·계정·구매·다운로드·공유 장부를 사용하지 않았다. 이 출처 검토는 전략 수나 수익 성과로 계산하지 않는다.

## 워뇨띠 기록의 해석 범위

- 공개 wallet ledger의 `RealisedPNL` 합계 3,537.32369404 XBT, 양수/음수 이벤트 1,455/717, 이벤트 승률 66.99%, PF 1.7007은 공개 장부 이벤트 단위의 사후 기술통계다. 독립적인 round-trip 거래 승률이나 전략 수익률이 아니다.
- 계정의 실제 opening capital, 연속 미실현 equity, 포지션별 손익 배정이 없어 CAGR·수익률·계정 equity MDD%를 계산할 수 없다. 기록된 실현손익 이벤트 곡선의 금액 MDD는 590.97711858 XBT지만, 자본 대비 낙폭으로 바꾸면 안 된다.
- 체결 수수료와 funding이 wallet `RealisedPNL`에 이미 포함됐는지 확정되지 않아 이를 다시 더하거나 빼지 않았다. 공개 체결의 포지션 상태 재생은 flat-start 가정 아래 일부 대사될 뿐, 실제 최초 포지션을 증명하거나 전략 규칙을 복구하지 않는다.
- 체결별 공개 가용 시각이 없어 지연 copy-trading 백테스트는 불가하다. 따라서 공개 체결의 사후 기록 감사는 실제 워뇨띠 전략 재현이나 실행 가능한 복제 성과로 부르지 않는다. [체결 기록 감사](REPORT_WONYOTTI_FILL_TRACK_RECORD_RECONSTRUCTION_20261128.md), [지연 복제 게이트](REPORT_WONYOTTI_DELAYED_COPY_REPLAY_GATE_20261128.md), [실제 전략 게이트](REPORT_WONYOTTI_ACTUAL_STRATEGY_GATE_RECHECK_20261128.md)

## 재개 조건

대형 실데이터 처리는 저장소 여유 공간이 40 GiB 이상으로 회복된 뒤에만 검토한다. 재개 직전 disk-space, 12개 소스 해시, 기존 원샷 결과/claim 충돌, 입력 manifest와 고정 cutoff를 다시 확인한다. 실행이 가능해져도 R50은 23자산의 탐색 진단 하나로만 기록한다. 2018·25/29·공식 원본 계보 조건을 충족하지 못하므로 G/core 통과로 계산하지 않는다. KR/US는 새 비중복 공식 원천이 발견되지 않은 상태이며 다음 조사도 사용권과 PIT/상폐 요건부터 판정한다.
