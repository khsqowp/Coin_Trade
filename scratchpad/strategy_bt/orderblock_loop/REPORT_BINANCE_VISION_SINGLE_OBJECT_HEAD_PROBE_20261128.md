# Binance Vision 단일 공식 객체 HEAD probe 결과

실행일: 2026-11-28 (Asia/Seoul)
상태: 단일 기술 probe 완료. 코호트 coverage gate는 미판정.

## 사전등록과 고정 요청

- 기준: [단일 HEAD probe 사전등록](PREREG_BINANCE_VISION_SINGLE_OBJECT_HEAD_PROBE_20261128.md).
- 사전등록 SHA-256(실행 전): `ea1a6ced24eae4ce4d7ef4d0b2726ba2846cc47cd325f915d162e0899277b1d1`.
- 요청 URL: `https://data.binance.vision/data/spot/monthly/klines/XRPBTC/1h/XRPBTC-1h-2018-01.zip`.
- 수행 횟수 1회, HTTP HEAD, 재시도 없음.

## 관측

- 상태 코드 `200`, 응답 `content_type=application/zip`, `size_download=0` bytes로 끝났다. `size_download=0`은 HEAD 요청이 본문을 받지 않았다는 뜻이며, archive의 실제 Content-Length는 이번 출력에서 측정하지 않았다.
- URL은 고정된 공식 HTTPS host를 유지했다. 리다이렉트·다른 host·계정·키·S3 목록 경로를 사용하지 않았다.
- curl 출력은 콘솔로만 보냈다. ZIP, checksum, 가격 행을 저장하거나 열지 않았다.

## 판정

공식 단일 파일 URL은 이 환경에서 HEAD metadata를 반환했고, 2018-01 XRPBTC `1h` 경로는 HTTP 200을 응답했다. 이는 이 단일 경로의 응답일 뿐, 사전등록 코호트의 2018·2022 12개월 커버리지, checksum 키, 연속성, 25/29 기준 또는 가격 데이터 무결성을 입증하지 않는다. 후보 전략 성과도 산출하지 않았다.

## 다음 단계

다음 조회 전 별도 고정 문서에서 전체 HEAD 대상·순서·중단 조건·속도를 사전등록한다. 단일 200을 근거로 임의 URL을 추가 조회하지 않는다.
