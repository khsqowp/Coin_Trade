# Binance 공식 파일 URL의 HEAD 메타데이터 경계 — 2026-11-27

## 결론

고정 BASEBTC 파일 매트릭스에는 직접 파일 URL의 metadata-only `HEAD`가 기술적으로 유망하지만, Binance가 이 메서드 또는 자동 HEAD 행렬을 공식 지원한다고 확인되지는 않았다. 본문을 받지 않는다고 해서 요청 자체가 약관 범위 밖이라는 근거도 없다. 따라서 이 보고서에서는 어떤 파일 URL에도 HEAD/GET 요청을 보내지 않았다.

## 확인된 사실

- Binance 공식 `binance-public-data` README는 `data.binance.vision`의 월별 Spot 1h klines 직접 ZIP 다운로드 URL 예시를 제공하고, 각 ZIP 옆 `.CHECKSUM` 파일로 무결성을 검사하는 방식을 안내한다.
- Binance 공식 저장소 이슈 #511의 `Contributor` badge 계정 답변은 익명 S3 direct-list hostname이 지원되지 않는다고 하고, `data.binance.vision` 및 그 사이트가 안내하는 endpoint만 사용하라고 한다. 답변자의 Binance 고용/권한은 확인되지 않았다. 이 답변은 S3 목록을 배제하는 보수적 근거지만 HEAD 허가를 뜻하지 않는다.
- 현재 Vision Dataset Terms는 dataset에 대한 access/querying/use가 조건에 종속된다고 하고, 자동화 스크립트는 게시된 rate limit/protocol을 따라야 하며 제한 우회 또는 hosting impairment 목적의 반복 쿼리를 금지한다. 문서에는 HEAD 전용 파일 존재 행렬의 별도 속도 기준이 없다.
- AWS S3 `HeadObject` 문서는 일반 S3 환경에서 HEAD가 객체 본문 없이 metadata를 반환할 수 있고 객체 읽기 권한이 요구된다고 설명한다. 이는 Binance가 프런트하는 호스트가 이 HTTP 메서드를 지원한다거나 자동화가 승인됐다는 증거는 아니다.
- 공식 저장소 이슈 #523의 제안된 보고서 본문에는 다른 사용자가 13개 archive object에 HEAD와 CHECKSUM 요청을 했다는 기록이 있다. 이는 제3자의 요청 사례일 뿐, Binance 담당자가 method-specific permission을 승인했다는 근거는 아니다.

## 미해결 사항

1. Binance 공식 문서가 direct monthly URL에 HTTP HEAD를 허용하는지.
2. 하나의 고정 객체에 대한 단일 HEAD probe 및 이후 2018/2022 전체 matrix의 요청 한도/간격이 무엇인지.
3. 한 요청으로 ZIP 및 checksum key 각각의 상태·크기·최종수정 시각을 어떤 HTTP header로 반환하는지.
4. URL 존재 확인 응답이 checksum 내용과 데이터 완전성, PIT universe, 상폐 최종가 또는 전략 연구의 최종 G 통과를 대체하지 않는다는 점.

## 저장 및 접근 경계

이 보고서는 공개 문서만 열람해 작성했다. Binance 데이터 host에 추가 HEAD/GET을 보내지 않았고, 인증·계정·API key, ZIP/checksum 본문, 가격 데이터, `TRAIN_TRIALS.csv` 행에 접근하지 않았다. 다운로드/로그/캐시/임시 파일도 만들지 않았다. 데이터 경로는 정규 저장소 내부 경로만 허용한다.

## 다음 단계

- Binance가 공식 문서로 HEAD 또는 metadata listing method와 요청 간격/한도를 명확히 안내하면, 그 범위만 담은 새 사전등록 후 고정 1개 파일의 단일 metadata probe를 검토한다.
- 공식 허용/요청범위가 불명확한 상태에서는 시험 요청을 하지 않는다. HEAD가 성공해도 29개 고정 자산의 2018/2022 월별 ZIP+checksum 이름/메타데이터를 확인하고, coverage 기준을 통과하기 전에는 데이터를 내려받지 않는다.
- 이 메타데이터 경로 하나로는 현물 전략과 perpetual 오더블록 전략의 상품 차이가 해소되지 않는다. Spot 후보를 별도 등록하지 않는 한 기존 USD-M 결과를 대체하지 않는다.

## 출처

- [Binance 공식 Public Data README](https://github.com/binance/binance-public-data)
- [Binance 공식 저장소 이슈 #511](https://github.com/binance/binance-public-data/issues/511)
- [Binance 공식 저장소 이슈 #523](https://github.com/binance/binance-public-data/issues/523)
- [Binance Vision Dataset Terms, §§2–3, 7](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md)
- [AWS S3 HeadObject API](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html)
