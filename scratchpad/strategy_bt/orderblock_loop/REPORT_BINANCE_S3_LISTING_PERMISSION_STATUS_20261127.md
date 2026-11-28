# Binance 공개 Spot 객체 목록 경로 권한 상태 — 2026-11-27

## 결론

고정 BASEBTC 코호트 목록 조회에는 S3 직접 `ListObjects` 경로를 사용하지 않는다. Binance 공식 `binance-public-data` 저장소에서 GitHub의 `Contributor` 배지가 표시된 계정이 해당 S3 hostname은 지원 endpoint가 아니라고 답하고, `data.binance.vision` 및 그곳에서 안내하는 endpoint만 사용하라고 했다. 이 계정이 Binance 직원 또는 법적 권한을 가진 담당자인지는 확인되지 않았으므로 이를 정식 법률 승인으로 확대 해석하지 않는다. 보수적으로 S3 경로는 연구에서 제외한다.

## 확인한 공식 자료

- Binance 공식 데이터 저장소는 `data.binance.vision`을 공개 아카이브 다운로드 웹사이트로 설명하고, 월별/일별 파일 형태의 배포를 설명한다. 그 안내는 익명 S3 bucket listing을 공식 지원 접근으로 명시하지 않는다.
- 같은 공식 저장소의 이슈 #511에 2026-11-05 `Contributor` badge가 표시된 계정이 답했다. `s3-ap-northeast-1.amazonaws.com/data.binance.vision`은 지원 endpoint가 아니며, `data.binance.vision`과 그곳이 안내하는 endpoint만 쓰라고 했다. 목록 조회는 사이트 및 저장소 helper scripts를 사용하라고 안내했고, 직접 underlying storage 접근은 지원·안내하지 않는다고 답했다. 답변자의 Binance 고용·위임 권한은 페이지에서 확인되지 않았다.
- 답변자는 자동 접근 시 Vision Dataset Terms 제7조를 따라야 하며, 게시된 속도 제한/다운로드 절차 준수와 호스팅 성능 저해·제한 우회 목적의 자동 질의를 금지한다고 언급했다. 저장소는 구체적인 숫자 제한을 게시하지 않았다고 설명했다. 사이트를 통한 접근은 무료라고 했으나, 이 말은 direct S3 목록 경로를 승인하지 않는다.
- AWS 공식 문서는 `ListObjectsV2`의 API 형태와 S3 엔드포인트 방식만 설명한다. AWS 문서는 특정 Binance bucket에 대한 공개 권한이나 Binance의 자동화 허용을 보증하지 않는다.

## 연구 판정

- 기존 BASEBTC 고정 코호트, 29개 후보 분모, 2018/2022 각 12개월 기준은 변경하지 않는다.
- 공식 아카이브 host 조회는 앞서 DNS 단계에서 실패해 `unverified`다. 이번 확인은 해당 실패를 데이터 부재로 바꾸지 않는다.
- 공식 저장소의 contributor 답변상 S3 direct listing은 지원 경로가 아니다. 답변자의 권한은 확인되지 않았지만, 별도 권한 확인 없이 이 경로를 시도하지 않는다는 보수적 판정을 적용한다. 기존 BASEBTC 사전등록의 S3 대체 경로는 사용하지 않는다.
- 공개 바이너리 객체의 링크가 알려져 있더라도 객체 GET, 다운로드, 가격 행 열람은 하지 않았다.
- 이 자료는 데이터 경로의 권한/접근 방식 조사만 다룬다. 고정 코호트 coverage, 가격데이터 무결성·완전성, PIT 생존편향, 거래비용, 전략 성과, 귀무 비교, 다중검정 또는 포워드 검증을 통과시키지 않는다.

## 다음에 허용되는 단계

1. 공식 사이트가 브라우저에서 제공하는 파일 인덱스나 공식 helper scripts가 고정 파일명을 열람하도록 명확히 안내하는지, 별도 사전등록된 제한 범위에서 확인한다.
2. 사이트가 목록을 제공하지 않거나 제공 방식/자동화 허용이 불명확하면 임의 S3 host, 추측한 endpoint, 인증서 우회, 제3자 mirror, 비공식 목록으로 대체하지 않는다.
3. 승인된 공개 파일명이 확인되더라도 고정 29개 코호트 coverage 문턱을 먼저 판정하고, 통과 전에는 ZIP/checksum 객체 본문이나 가격 행을 열지 않는다.

## 저장 및 실행 경계

이 보고서는 저장소 안의 문서 산출물이다. 데이터 다운로드, 네트워크/API 요청, 장부 접근·수정, 백테스트, 추가 실험은 수행하지 않았다. 거래 연구 산출물의 허용 위치는 `/Users/user/CODE/Coin_Trade/`뿐이며 데이터 전용 루트는 `/Users/user/CODE/Coin_Trade/trading_data/`다. 경로 위반 작성자를 찾기 위해 금지 경로를 조회하지 않는다.

## 출처

- Binance 공식 아카이브 설명: https://github.com/binance/binance-public-data
- Binance 공식 저장소 이슈 #511 및 댓글: https://github.com/binance/binance-public-data/issues/511
- AWS 공식 `ListObjectsV2` 문서: https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectsV2.html
