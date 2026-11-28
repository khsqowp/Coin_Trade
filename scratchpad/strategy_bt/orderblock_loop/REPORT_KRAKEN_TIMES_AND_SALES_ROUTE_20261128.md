# Kraken 공식 Time & Sales 전체 이력 경로 — 데이터 게이트 메모

확인일: 2026-11-28 (Asia/Seoul)
범위: 공식 Kraken 지원 문서와 Global Terms에 기재된 공개 설명만 검토. 이번 단계에서는 파일 다운로드, API 호출, 데이터 행 열람, 장부 열람, 백테스트를 하지 않았다.

## 결론

Kraken은 현물 체결 이력의 기술적 후보 경로지만, 기존 선물 오더블록 연구를 대체하지 못하며 이용권과 고정 코호트가 미확인이라 데이터 게이트를 열지 않는다.

## 공식 자료가 설명하는 범위

- Kraken 지원 문서는 다운로드 가능한 CSV가 각 통화쌍의 첫 체결부터 2026-09-30까지의 공개 체결 이력을 포함한다고 설명한다.
- 문서에 적힌 체결 필드는 타임스탬프, 가격, 수량, 매수·매도 방향, 주문 유형, 기타 플래그, 거래 ID다.
- 전체 자료는 약 2GB 단위의 14개 파일(00–13)로 나뉜다고 안내한다. 이 설명만으로 실제 파일별 크기, 현재 다운로드 가능 여부, 압축 해제 후 저장 용량은 확인되지 않는다.
- 공식 안내는 코드로 자료를 처리할 수 있다고 설명하지만, 이 문장만으로 장기간 로컬 보관이나 반복 백테스트를 위한 이용권을 입증하지는 않는다.
- 별도 OHLCVT 아카이브 안내도 각 거래쌍의 최초 체결부터 2026-09-30까지 1·5·15·60·240·720·1440분봉 이력을 제공한다고 설명한다. 거래가 없었던 봉은 누락된다. 아카이브는 여러 약 2GB 파트로 나뉘며 전체 다운로드 규모와 저장 여유를 산출하기 전 취득하지 않는다.

## 이용권 게이트

- Kraken Global Terms는 서비스 콘텐츠의 소유권을 Kraken 또는 라이선서에게 두고, 사용권을 이용자 자신의 이익을 위한 범위로 제한하며, 다른 목적에는 사전 허가가 필요하다고 설명한다.
- Kraken API guide는 API 이용에 일반 약관이 적용된다고 설명하고, 사전 허가가 필요한 특정 이용 사례의 예로 공개 endpoint 데이터의 비개인 상업 이용을 든다. 이는 개인 비상업 연구를 금지한다는 내용은 아니지만, 다운로드 아카이브의 장기 보관·반복 처리 권리를 명시적으로 보장하는 문장도 아니다.
- 이 문구가 개인용 내부 전략 연구, 반복 백테스트, 내려받은 원본의 장기 보관·가공에 각각 어떻게 적용되는지는 명확하지 않다.
- 이번 확인으로 서면 허가, 별도 데이터 라이선스 또는 대한민국 거주 이용자에게 적용되는 구체적 예외를 확인하지 못했다. 따라서 권리 승인을 추정하지 않는다.

## 전략 연구에 대한 영향

- 이 자료는 현물 체결 기록이다. 기존 오더블록 사전등록의 선물 가격·펀딩·체결 가정과 시장 구조가 다르므로 기존 결과나 후보를 대체할 수 없다.
- 별도 현물 실험으로 전환하려면 실행 전에 새로운 가설·시장 정의·비용·벤치마크·코호트·검정 횟수를 사전등록해야 한다. 이미 결과를 본 선물 연구의 빈 곳을 현물 데이터로 메우지 않는다.
- 2018년과 2022년 동일 PIT 코호트, 거래쌍의 상장·폐지 시점, 연속성, 기준 벤치마크와 최종 표본 수는 확인되지 않았다.
- 파일 14개 전체는 대용량일 수 있다. 권리·범위·정확한 필요 파일·압축 후 용량·디스크 여유·모든 출력 경로를 먼저 확인하지 않고는 다운로드를 시도하지 않는다.

## 판정과 다음 확인

현재 상태는 `LEAD_ONLY / DATA_GATE_CLOSED`다. 이번에는 공식 OHLCVT·Time & Sales 안내, 현행 약관, API 이용 지침과 기존 로컬 아카이브 메타데이터를 확인했다. 기존 고정 코호트 기준에서 Kraken 경로는 18/29 이름 일치에 그쳐 다음 취득 단계로 진행하지 않는다. 남은 연구 우선순위는 Binance 고정 코호트의 이미 보유한 월별 파일명 메타데이터를 대조하는 것이다. 향후 Kraken 자료를 쓰는 별도 현물 연구를 제안하려면 기존 선물·Binance 사전등록을 대체하지 말고 가설·시장·코호트·평가를 새로 사전등록해야 한다.

## 저장소 내 기존 아카이브 메타데이터 확인

- 정규 데이터 루트 아래 `external/crypto/kraken/ohlcvt_full_2026-09-30/Kraken_OHLCVT_Full.zip`이 이미 존재한다. 파일 크기는 9,546,553,626 bytes다. 이번 단계에서 새로 다운로드하지 않았다.
- 아카이브와 함께 저장된 `MANIFEST.json`은 product `ohlcvt`, 전체 범위 2013-09-11–2026-09-30, 1,760개 거래쌍, 12,350개 자료 파일, 598,910,464개 행, 생성일 2026-10-01이라고 보고한다.
- ZIP 중앙 디렉터리에는 12,352개 항목(12,350 CSV와 manifest/readme)이 있으며 절대경로·상위경로 이동 형태의 파일명은 0개였다. CSV 가격행은 읽지 않았다.
- 전역 범위·쌍 수는 고정 CMC 2018 코호트 각 자산의 실제 쌍 존재, 개별 시작일, 2018·2022 연속성, 기준 quote 변환, 상폐·전환 처리를 입증하지 않는다. 따라서 R47/R48의 고정 Binance 코호트를 바꾸거나 게이트를 열 근거가 아니다.
- 고정 Binance 사전등록의 CMC 상위 30 목록에서 BTC benchmark를 제외한 29 ticker를 기준으로, ZIP 내부 CSV 파일명의 마지막 `XBT` quote와 바로 앞 base명을 비교했다. Kraken에 같은 이름의 XBT-quote 파일 stem이 확인된 자산은 18/29였다: ADA, BCH, DASH, EOS, ETC, ETH, ICX, LSK, LTC, NANO, OMG, QTUM, TRX, WAVES, XLM, XMR, XRP, ZEC.
- 이 18/29는 파일명 일치 진단일 뿐, 고정 Binance pair를 Kraken pair로 바꿀 수 있다는 승인이나 2018·2022 자료 존재 증명이 아니다. 기존 객체 조사 기준인 25/29에도 못 미친다. 이 비교는 [BASEBTC 고정 코호트 사전등록](PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md)의 목록을 사용했다.
- 같은 CMC 고정 코호트에 대해 직접 USD quote pair 파일명만 세는 별도 탐색 사전등록에서도 20/29로 25/29 route-lead 기준에 미달했다. 세부 결과는 [Kraken BASEUSD screen 결과](REPORT_KRAKEN_CMC201801_BASEUSD_PAIR_NAME_SCREEN_20261128.md)에 기록했다. 두 filename screen 중 어느 것도 실제 2018·2022 data continuity를 입증하지 않는다.

## 출처

- Kraken, [Downloadable historical market data (time and sales)](https://support.kraken.com/articles/360047543791-downloadable-historical-market-data-time-and-sales-), 문서의 최신 업데이트 표기 2026-10-12.
- Kraken, [Global Terms](https://www.kraken.com/legal/global-terms), 확인 당시 페이지의 최신 업데이트 표기 2026-11-18.
- Kraken, [API global introduction](https://docs-legacy.kraken.com/api/docs/guides/global-intro/), 공개 endpoint의 비개인 상업 이용에 대한 사전 허가 설명.
- Kraken, [Downloadable historical OHLCVT data](https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data), 문서의 최신 업데이트 표기 2026-11-02.

## 실행·검증 기록

- 공식 설명을 바탕으로 경로의 기술적 범위와 미해결 권리를 분리했다.
- 저장소 안 기존 Kraken OHLCVT ZIP의 manifest와 ZIP 파일명 목록만 확인했다. 가격 행은 읽지 않았다.
- 다운로드/API/계정·키 생성/외부 문의/가격행·장부 열람/백테스트: 수행하지 않음.
- 데이터 및 보고서 저장 경로: `/Users/user/CODE/Coin_Trade/` 내부만 사용.
