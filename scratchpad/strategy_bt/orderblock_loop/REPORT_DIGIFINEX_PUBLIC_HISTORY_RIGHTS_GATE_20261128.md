# DigiFinex 공식 역사자료 사용권 게이트

조사일: 2026-11-28 (Asia/Seoul)
판정: **공식 문서에서 월별 정적 archive를 확인하지 못했고, market-data 사용권도 개인 로컬 반복 연구를 명확히 허가하지 않는다. 월별 key 조회 전에 중단한다.**

## 공식 자료 확인

- DigiFinex 공식 Spot API 문서는 candles endpoint가 호출 한 번에 최대 500개 봉을 반환한다고 설명한다. 이것은 public API 인터페이스이지, 2018·2022년 고정 코호트의 월별 정적 archive나 checksum 목록이 아니다. API 호출은 하지 않았다.
- DigiFinex 공식 이용조건은 시장정보·분석 서비스 제공에 별도 약정이 있을 수 있음을 밝히며, 이용자가 받을 수 있는 정보의 정확성·연속성을 보장하지 않는다. 확인한 조건에서 공개 시장자료의 개인용 장기 보관·가공·반복 백테스트 허용 문구를 찾지 못했다.
- 따라서 권리 게이트를 열지 않고 파일/object listing도 하지 않았다. 제3자 Tardis나 다른 공급자의 데이터는 DigiFinex 공식 archive 증거로 대체하지 않는다.

## fixed-29 판정

29개 고정 코호트, 단일 venue 25/29, 2018·2022 각 12개월 기준을 유지한다. 월별 key·checksum coverage는 **미측정**이며 통과로 계산하지 않는다. 계정·API key·API 호출·가격/체결행·다운로드·공유 장부는 접근하지 않았다.

## 공식 출처

- [DigiFinex Spot API documentation](https://docs.digifinex.com/en-ww/spot/v3/rest.html)
- [DigiFinex Terms and Conditions](https://support.digifinex.com/hc/en-us/articles/4408437730329--Contract-List-Terms-and-Conditions)
