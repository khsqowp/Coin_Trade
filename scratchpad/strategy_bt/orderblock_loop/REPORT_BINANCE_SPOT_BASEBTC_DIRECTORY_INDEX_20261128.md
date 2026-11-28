# Binance Spot BASEBTC 디렉터리 페이지 preflight — 2026-11-28

## 결과

고정 XRPBTC 1h 디렉터리 페이지 요청은 HTTP **404**를 반환했고, HTML에서 ZIP/`.CHECKSUM` 이름은 **0개** 추출됐다. 이는 폴더 index가 제공되지 않았음을 뜻할 뿐, 월별 객체가 없다는 증거는 아니다. XRPBTC 2018 자료 상태는 `unverified`이며 전체 29자산 matrix는 미실행이다.

## 등록·요청 범위

- 사전등록: `PREREG_BINANCE_SPOT_BASEBTC_DIRECTORY_INDEX_20261128.md`.
- 조회: `https://data.binance.vision/data/spot/monthly/klines/XRPBTC/1h/` 단일 공식 디렉터리 URL.
- 웹 조회 도구에서는 해당 URL이 열리지 않았고, 저장소 내부에서 파일을 만들지 않는 CLI 요청으로 HTTP 상태만 확인했다. 응답 HTML은 메모리에서 링크 이름만 선별했고, 404라 archive 이름은 추출하지 않았다.
- ZIP·checksum 파일 URL, 본문, 가격행, ledger, 거래 API는 조회하지 않았다. redirect·다른 host·endpoint·인증 우회·전체 코호트 반복 호출도 하지 않았다.

## 판정

이 방법은 첫 요청부터 404이므로 해당 사전등록 절차대로 중단한다. 이전 XML 목록 방법과 함께, 두 시도 모두 파일 부재를 증명하지 않는다. Binance Vision 데이터 이용조건 동의나 로컬 데이터의 취득 provenance를 대체하지 않는다. 전략 백테스트, 데이터 다운로드, ledger 시도는 0건이다.

## 공식 접근 경계

Binance Public Data 저장소의 공식 Issue #511은 응답에서 legacy S3 hostname을 지원하지 않는다고 하고, `data.binance.vision` 사이트와 저장소 helper scripts를 쓰라고 안내한다. 따라서 S3 endpoint 변형은 재시도하지 않는다. 공식 README는 다운로드 경로와 checksum sidecar 형식은 공개하지만, 본 점검에서 해당 디렉터리 페이지 목록은 404였다. 이로부터 객체 미존재를 추론하지 않는다.
