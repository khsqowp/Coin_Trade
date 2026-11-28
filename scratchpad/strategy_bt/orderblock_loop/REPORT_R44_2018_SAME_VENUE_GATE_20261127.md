# R44 동일 거래소 2018 게이트 감사 — 2026-11-27

## 결론

R44는 TRAIN 성과 선별선 미달로 반려됐고, 2018년 동일 상품·거래소 자료도 구조적으로 존재할 수 없다. R44 사전등록은 Binance USD-M perpetual OHLCV를 고정했지만 Binance 공식 기록은 Binance Futures의 첫 BTCUSDT perpetual 출시일을 2019-09-09, 공식 라이브 시작을 2019-09-13으로 둔다. 2018년에 없었던 상품의 실제 체결 시계열을 Binance Spot이나 타 거래소 값으로 대체하면 고정된 전략/실행시장 가설이 바뀐다.

## R44 상태 대사

- `REPORT_R44_STATIC_AND_LOCAL_INVENTORY_20261127.md` 파일 수정 시각은 2026-11-27 22:26:45 KST다. 그 보고서는 당시 R44가 실행되지 않았다고 기록한다.
- `TRAIN_TRIALS.csv` 메타데이터 수정 시각은 2026-11-27 22:26:59 KST다. 파일 행이나 내용을 이 대사에서 읽지 않았다.
- `REPORT_R44_OPPOSITE_BOS_EXIT.md` 파일 수정 시각은 2026-11-27 22:43:33 KST다. 이 결과 보고서는 등록 전 4,271행, 실행 후 4,272행으로 기록하고 R44를 1개 TRAIN 시도로 보고한다. 결과는 R14보다 기대값이 덜 음수였지만 EV -17.94 bp/거래, PF 0.818, 목표 선도달률 48.688%였고 사전 선별 기준(목표 선도달률 75%, EV +15 bp, PF 1.30)에 모두 미달해 반려했다고 기록한다.
- 따라서 두 보고서는 같은 시점의 모순이 아니다. 이 증거는 보고서·파일 메타데이터 기반이며 장부 행을 재열람하거나 실행을 재현하지 않았다.
- 실행 중 프로세스 직접 확인은 macOS `ps` 호출이 `Operation not permitted`로 거부되어 실패했다. 같은 시점에 대상 장부 경로를 대상으로 한 read-only `lsof`는 열린 파일 설명자를 출력하지 않았다. 이 한 번의 lsof 관측은 현재 또는 미래 writer가 없다는 포괄 증명이 아니다.

## 2018 동일 상품 게이트

- Binance 공식 발표는 BTCUSDT perpetual의 첫 상품 출시를 2019-09-09로 기록한다. 이후 공식 Futures 런칭 공지는 Binance Futures가 2019-09-13 04:00 UTC부터 live라고 명시한다.
- R44의 고정 입력은 Binance USD-M 1h·4h이고, 사전등록은 다음 봉 시가 체결·funding 등 해당 무기한계약의 실행 조건을 비교한다. 2018 spot 봉은 funding, 숏 실행, perpetual basis/contract mechanics를 재현하지 못한다.
- 다른 거래소의 2018 perpetual 데이터도 동일 거래소 자료가 아니며, R44 사전등록을 사후에 대체할 수 없다. 별도 venue나 현물 전략을 원한다면 새 가설·고정 코호트·비용·체결·벤치마크를 별도로 사전등록해야 한다.
- 기존 USD-M 로컬 coverage 보고서는 2018년 35개 심볼 중 0개, 2022년 12/12 월 파일이 있는 심볼은 23/35로 기록한다. 이 2022 메타데이터와 2019 launch fact 모두 R44의 2018/2022 G 게이트를 통과시키지 않는다.

## 다음 행동

- R44는 반려 기록으로 보존하고 동일 전략을 반복 실행하지 않는다.
- Gate Spot 또는 Binance Spot은 별도 전략 경로 후보일 뿐 R44를 복구하지 않는다. Gate 데이터는 코호트·상폐/PIT·연속성·이용권이 미확인이고, Binance Spot의 고정 BASEBTC 월별 객체도 원격 조회 미해결 상태다.
- 새 venue/spot 가설은 데이터 권리와 고정 코호트가 먼저 입증된 뒤에만 별도 사전등록한다. 현 R44 지표를 다른 실행시장 자료와 섞지 않는다.

## 범위 및 출처

- 사전등록·정적 감사·결과 보고서·파일 메타데이터만 확인했다. 가격 행, `TRAIN_TRIALS.csv` 행, API·시장 데이터 요청, 다운로드, 새 runner 실행은 없었다.
- [Binance 공식 런칭 공지](https://www.binance.com/en/support/announcement/detail/360033314152)
- [Binance Futures 공식 시작 시점 설명](https://www.binance.com/en/blog/all/421499824684900979)
