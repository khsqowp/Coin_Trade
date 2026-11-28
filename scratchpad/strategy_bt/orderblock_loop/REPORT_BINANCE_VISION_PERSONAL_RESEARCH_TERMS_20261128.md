# Binance Vision 개인 비생산 연구 이용권 확인

확인일: 2026-11-28 (Asia/Seoul)
범위: Binance Vision 공식 데이터 이용약관과 Binance 공식 public-data 저장소 문서·이슈의 공개 내용만 read-only 확인했다. 파일 요청, 데이터 다운로드, 계정·API 키 생성, 외부 문의는 하지 않았다.

## 판정

Coin_Trade의 비공개·개인 전략 연구 및 과거 백테스트는 현재 공개된 Vision Dataset Terms의 허용 용도에 명시돼 있다. 이 범위에서 데이터 사용권 선행조건은 통과로 본다. 이 자료를 실거래·생산용 주문 실행이나 제3자 신호 제공에 쓰는 것은 허용 범위 밖이므로 금지 상태로 유지한다.

## 공식 약관에서 확인한 내용

- Vision Dataset Terms v1.0은 2026-08-26 업데이트 문서다. 데이터 이용은 일반 Binance Terms of Use에 추가로 적용되며, 데이터 접근·사용 시 약관 동의로 간주한다고 적는다.
- 제2.3조는 개인 또는 법인에게 데이터셋 무료 접근을 허용한다.
- 제3.1조는 별도 표시가 없는 데이터에 CC BY-NC-SA 4.0을 적용한다고 적는다. 제3.4조는 상업적 이용을 별도 서면 기업 라이선스 대상으로 분리한다.
- 제4.1조는 비상업적 허용 용도에 “순수 개인 비생산 연구를 위한 알고리즘 과거 백테스트”를 명시한다. 사용자의 현재 연구 목적은 이 문구와 일치한다.
- 제4.2조는 데이터셋을 실거래 독점 주문 실행, 자동화된 상업 주문 생성, 보상 목적의 제3자 신호 배포에 쓰지 못하게 한다. 본 연구에서 실거래 실행·상업 서비스·제3자 신호는 수행하지 않는다.
- 제7조는 게시된 속도 제한·스크립트 지침·다운로드 절차를 지키고, 제한 회피나 호스팅 부담을 유발하도록 설계된 지속 자동 조회를 금지한다.
- 공식 저장소 README는 `data.binance.vision`을 공개 자료 다운로드 경로로 안내하고, 매 ZIP과 같은 경로에 `.CHECKSUM` 파일이 있다고 설명한다.

## 계정·지역 관련 한계

- Vision 약관은 개인이나 법인에 무료 접근을 허용하며, 이번에 확인한 해당 문서에는 데이터셋 접근을 위한 Binance 계정 또는 KYC 조건이 명시돼 있지 않다.
- 공식 저장소 이슈 #481은 익명 공개 archive 접근의 계정·신원확인 및 관할지역 적용을 질문한 채 열려 있다. 이는 질문자의 불확실성 기록이며 Binance의 제한 공지가 아니다. 따라서 공개 archive와 데이터셋 약관의 범위에서만 작업하고, Binance 거래 계정이나 제한된 서비스에 접근하지 않는다.
- 약관은 ADGM 제공 법인과 일반 Binance Terms를 함께 언급한다. 국가별 법률 적용에 관한 법률 의견은 이 보고서에서 내리지 않는다. 공개 약관에 명시된 데이터 연구 범위만 사용한다.

## 이번 단계의 실행 경계

- 이 기록은 기존 preregistration의 코호트·평가 기준을 변경하지 않는다.
- 파일 접근은 이후 별도 고정된 메타데이터 검사에서만 허용한다. 우선 공식 README가 안내한 정확한 공개 archive URL 한 개에 대해 요청 본문 없이 `HEAD`를 단 1회 보내 응답 형식만 판별한다.
- 공식 host에서 오류·제한·불명확한 응답이 오면 해당 메타데이터 경로를 `unverified`로 남기고 즉시 멈춘다. 비공식 mirror, 임의 S3 host, 인증·속도 제한 우회는 사용하지 않는다.
- 2018·2022 ZIP/checksum key의 25/29 기준, 실제 데이터 연속성·무결성, 전략 성능 게이트는 아직 확인되지 않았다. 이 보고서만으로 백테스트 실행이나 후보 승격을 하지 않는다.

## 출처

- Binance, [Vision Dataset Terms v1.0 PDF](https://data.binance.vision/Binance_Vision-Terms_of_Use.pdf), 제1.4조, 2.3조, 3.1–3.4조, 4.1–4.5조, 7.1–7.3조.
- Binance, [공식 Public Data 저장소 README](https://github.com/binance/binance-public-data), 공개 archive 및 파일·checksum 배포 안내.
- Binance Public Data repository, [issue #502](https://github.com/binance/binance-public-data/issues/502), 2026-11-05 maintainer 답변이 개인 트레이더의 비공개 개인 용도는 제4.1조의 순수 개인 비생산 연구 범위라고 설명한다. 답변은 공식 저장소의 기여자 답변이며, 약관 원문을 우선 근거로 삼는다.
- Binance Public Data repository, [issue #481](https://github.com/binance/binance-public-data/issues/481), 익명 접근의 계정·지역 관련 질문이 확인일 현재 열린 상태다.

## 검증 기록

- 공식 약관 PDF·공식 저장소 README·공식 저장소 공개 이슈를 브라우저로 확인했다.
- 파일 URL 요청·HTTP HEAD/GET·다운로드·가격행·장부·계정·키·외부 문의: 수행하지 않음.
- 후속 산출물 저장 위치: `/Users/user/CODE/Coin_Trade/` 내부만 허용.
