# 레인 H · AWS S3 적재 결과 · 2026-12-05

서울 리전의 `s3://coin-sprint-302263081555-apne2/raw/`에 원본 **14,479개, 31,408,890,128바이트(29.25 GiB)**를 적재했다. `HeadObject`의 객체 크기와 SHA-256 메타데이터는 **14,479개 일치, 0개 불일치, 0개 조회 오류**였다. 최종 재확인 시각은 2026-12-05T12:07:37+09:00다.

## 적재 범위

| S3 접두사 | 원본 | 파일 수 | 바이트 |
|---|---|---:|---:|
| `raw/crypto/` | Binance 현물·무기한 선물 1분봉, metrics, funding, 마크·프리미엄, Kraken 등 | 13,796 | 28,958,325,024 |
| `raw/equities/` | 미국 ETF·주식 일봉 및 레인 E의 주식 관련 원본 | 403 | 1,048,408,317 |
| `raw/tick/parquet/` | 무기한 선물·현물·펀딩 파티션 | 270 | 1,366,084,066 |
| `raw/bars/data_long/` | 연구용 장기 봉 Parquet | 10 | 36,072,721 |
| **합계** | | **14,479** | **31,408,890,128** |

[레인 E 계획](PLAN_AWS_SPRINT_20261205.md)의 29.45 GiB는 디렉터리 전체 겉보기 크기였다. 레인 H는 내장 가상환경, 수집 스크립트·로그, 숨김 운영 표식과 설정, 설명 텍스트를 적재 목록에서 제외했다. 심볼릭 링크는 따라가지 않았다. `scratchpad/bb_stoch_stc/data`는 경로 부재로 적재하지 못했다. `raw/crypto/wonyotti_bitmex/aoa_public_2021-12-31_with_letter.zip.part`는 원본 파일명과 바이트 그대로 보존했으며 ZIP 완본 여부는 확인 안 됐다.

## TEST 및 홀드아웃 위치

- **코인 TEST 및 홀드아웃**. 코인 TRAIN 컷오프는 2023-11-06이다. 2026-06-01 이후 홀드아웃은 `raw/crypto/binance/`의 `spot_klines_1m/`, `um_klines_1m/`, `um_metrics/`, `um_fundingRate/`, `um_markPriceKlines_1m/`, `um_premiumIndexKlines_1m/` 등 날짜가 포함된 키와 `raw/crypto/kraken/ohlcvt_full_2026-09-30/`의 원본에 포함된다. 기존 기간이 섞인 장기 봉은 `raw/bars/data_long/`에 보존했다.
- **미국 ETF·주식 TEST**. 주식 TRAIN 컷오프는 2018-10-26이다. 이후 기간과 홀드아웃이 섞일 수 있는 일봉 원본은 `raw/equities/us/yahoo_daily_us_etf.parquet` 및 `raw/equities/us/yahoo_daily_us_stocks.parquet`에 있다.
- **홀드아웃 기간 틱 및 펀딩**. `raw/tick/parquet/crypto_perp/`, `raw/tick/parquet/crypto_spot/`, `raw/tick/parquet/crypto_funding/`의 `symbol=…/date=2026-…/` 파티션에 있다.
- 적재 목록에서 2026년 6월 이후 날짜가 키에 표시된 원본은 **1,494개**다. 원본 키를 유지해 적재했고 구간을 판별하기 위한 가격 행 분석과 백테스트는 실행하지 않았다. 날짜가 파일명에 없는 혼합 파일의 행별 경계는 확인 안 됐다.

## 전송 및 검증 근거

- 소형 파일 14,469개부터 크기 오름차순으로 전송 작업을 제출하고 최대 8개를 동시에 처리했다. 64 MiB 이상 파일 10개는 객체 하나씩 처리하며 boto3 `upload_file`의 64 MiB 파트를 최대 8개 동시에 전송했다.
- 5 GB를 넘었던 `raw/crypto/kraken/ohlcvt_full_2026-09-30/Kraken_OHLCVT_Full.zip`는 **9,546,553,626바이트**로 일치했다. 재조회한 멀티파트 ETag의 파트 수는 **143개**다.
- CSV는 원본 객체 검증 뒤 `s3://coin-sprint-302263081555-apne2/manifest/MANIFEST.csv`에 발행했다. `HeadObject` 검증 **1개 일치, 0개 불일치**다. `GetObject`로 받은 **1,939,380바이트**에서 14,479개 키·바이트 수·SHA-256이 로컬 목록과 일치했다. CSV SHA-256은 `1e1050ca0d54fd9966d0cd7bbe3793605571f2f7fc9329a62faa5179d415a2cd`다.
- 원본 검증은 로컬 SHA-256과 S3 메타데이터 및 객체 크기를 대조했다. AWS 호출은 지정 버킷의 객체 API로 제한했다. AWS 청구액은 확인 안 됐다.
- [업로더](upload.py)와 [합성 검증](test_sprint.py)을 수정했다. 합성 테스트 **18/18 통과, 0 실패**다. 서버 `.venv`의 boto3 1.44.19 설치 과정에서 의존성 `python-dateutil`이 4.0.0에서 2.9.0.post0으로 교체됐으며 `pip check`에서 깨진 의존성이 발견되지 않았다. 실행 근거는 Git 제외 경로 `.runtime/lane_h_upload.log`에 있다.
