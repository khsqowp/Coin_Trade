# R49 Binance USDⓈ-M bookDepth 출처·무결성 재점검 — 2026-11-28

## 판정

현지 월별 Parquet 82/82개의 SHA-256과 byte count는 저장소 `MANIFEST.csv`와 일치했다. 그러나 manifest의 월별 Parquet는 Binance 공식 월별 object가 아니라 일별 `bookDepth` ZIP을 모아 만든 파생 파일이다. 공식 일별 `.CHECKSUM` 확인은 DNS 실패로 수행하지 못했고, local manifest에는 원본 ZIP별 checksum 대응표가 없다. 따라서 현재 파일이 Binance 원본 archive 내용과 동일하게 변환됐다는 provenance/integrity gate는 **미통과**다. 가격·depth 행을 읽지 않았고 R49 시험·synthetic test도 시작하지 않았다.

## 고정 범위와 확인된 증거

- 연구 경로는 canonical `/Users/user/CODE/Coin_Trade/trading_data/`로 고정했다. 입력은 `trading_data/external/crypto/MANIFEST.csv`와 `trading_data/external/crypto/binance/um_bookDepth/{BTCUSDT,ETHUSDT}/`의 월별 Parquet 파일명/바이트만 대상으로 했다. manifest의 `path`는 `external/crypto/` 기준 상대경로임을 확인했다.
- cutoff 전 구간은 2023-01~2026-05, BTCUSDT 41개월 + ETHUSDT 41개월 = **82개 파일**, 총 71,579,318행과 879,897,504 bytes로 manifest에 기록돼 있다. 파일의 데이터 행/Parquet 페이지는 열지 않았다. 2026-06 이후 파일은 해시 계산과 콘텐츠 검사에서 제외했다.
- canonical 루트 내에서 cutoff 전 Parquet 82개를 스트리밍 SHA-256으로 계산했다. 실제 크기와 SHA가 manifest 기대값과 모두 일치해 **82/82 matched, 0 mismatch**였다. 이 대조는 local manifest와 현재 파일 사이의 일치만 입증한다.
- 82개 manifest `source_url`은 모두 `data.binance.vision/data/futures/um/daily/bookDepth/...` 일별 ZIP 경로를 가리키고 `(+N daily)`를 덧붙인다. local 월별 Parquet 각각에 대응하는 공식 monthly bookDepth ZIP URL이나 원본 일별 ZIP별 SHA 목록은 이 manifest에 없다. 해당 데이터 폴더의 파일명 인벤토리에서도 원본 ZIP 또는 `.CHECKSUM` 파일을 찾지 못했다.
- Binance Public Data 공식 저장소 README는 ZIP마다 같은 경로의 `.CHECKSUM`을 제공하는 방식을 안내한다. 저장소의 `bookDepth` 자료 논의는 가격대별 aggregate depth/notional 자료를 다루고, 별도 이슈는 하루 2,880개 timestamp(30초 간격)를 기준으로 결함을 판정한다. 이 형식은 주문별 업데이트/full L2가 아니다. 월별 Parquet 파일명도 1분봉 자료를 뜻하지 않는다. 이 R49 가설의 입력은 기존 draft처럼 **30초 aggregate depth**로 한정해야 한다. [공식 저장소 checksum 안내](https://github.com/binance/binance-public-data), [bookDepth 자료 정의](https://github.com/binance/binance-public-data/issues/447), [30초 archive cadence 기록](https://github.com/binance/binance-public-data/issues/496)
- 저장소 내 Binance Vision 약관 검토는 개인 비생산 역사 백테스트를 허용 범위로 판정한다. 사용권은 이 연구 목적에서 통과로 보되, 원본 취득 증명 또는 파일별 무결성을 대신하지 않는다. [이용권 검토 보고서](REPORT_BINANCE_VISION_PERSONAL_RESEARCH_TERMS_20261128.md)
- 공식 host에 일별 2023-01-01 checksum URL과 월별 checksum 경로를 각각 HEAD로 확인하려 했으나 두 요청 모두 `Could not resolve host: data.binance.vision`으로 실패했다. 응답코드나 object key 존재 여부를 관측하지 못했다. 본문 다운로드, 가격 파일 요청, API key/계정 사용은 없었다.

## 전략 범위와 실행 판정

- 기존 R49 draft는 BTCUSDT·ETHUSDT 두 계약만 대상으로 하며 2023년 이후에만 depth가 있다. 고정 코호트 25/29, 2018년·2022년 depth, untouched universe를 충족하지 않으므로 **G 통과 후보가 될 수 없다**. 이 기준은 바꾸지 않는다.
- 자료 정의는 가격대별 누적 depth/notional이며 개별 호가·queue·주문 취소·재보충을 관측하지 않는다. 가설을 시험하더라도 “실제 주문 흡수/재보충”이 아니라 명시된 가격구간의 aggregate depth 변화와 오더블록 재방문 결과 간 연관성으로만 이름 붙일 수 있다.
- R49 draft의 70%/60초/±1% 수치는 고정 제안값이지만 zone detector 버전/hash와 체결·비용 규칙 의존성이 해시로 고정되지 않았다. 원본 archive와 현지 Parquet의 동등성이 미입증된 상태라 preregistration 완료·합성 테스트·전략 실행을 진행하지 않았다. 기존 draft는 실행 승인으로 승격하지 않는다.

## 다음 해제 조건

1. 공식 공개 경로를 다시 사용할 수 있을 때, cutoff 범위의 일별 ZIP key와 `.CHECKSUM` key/값을 metadata-only로 대조한다. 현재 네트워크 DNS 오류는 source key가 없다는 증거가 아니다.
2. Official archive는 일별 ZIP이며 local file은 월별 Parquet이므로 checksum 하나를 직접 비교할 수 없다. 기존 local provenance manifest에 일별 ZIP checksum-to-Parquet transform lineage가 없으면, 원본 일별 archive와 같은 변환을 결정적으로 재현해 결과 행 전체와 출력 SHA를 대조해야 한다. 이를 허용하는 데이터 접근 범위가 확인되기 전에는 새 다운로드나 행 분석을 시작하지 않는다.
3. 출처/변환 무결성 검증 후에도 cutoff-safe 구간만 고정 preregistration하고 기존 zone detector hash·비용·barrier·OOS·1-bar delay·2x cost·neighbor 조건을 숫자로 확정한다. 그 다음 path-safe synthetic tests를 통과한 경우에만 제한 exploratory pilot을 한 번 실행한다.

## 검증 기록

- `MANIFEST.csv` metadata 필터: BTCUSDT 41/41, ETHUSDT 41/41, 총 82행.
- cutoff 전 local Parquet SHA-256/byte-count 대조: 82/82 일치, 0 불일치.
- 공식 daily/monthly checksum HEAD 메타데이터: DNS 오류로 확인 불가.
- Parquet 데이터 행/페이지, 공식 ZIP, shared ledger, API, 다운로드, 백테스트: 접근하지 않음.
- 새 자동 테스트: 실행하지 않음. 실행 조건인 official source integrity gate가 아직 닫혀 있음.
- 입력·캐시·임시·보고서 경로는 Coin_Trade 내부에 한정했다. 금지 경로 접근, commit/push는 없었다.
