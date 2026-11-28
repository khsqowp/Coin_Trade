# R50 origin-volume 제안 레드팀 판정 — 2026-11-28

## 판정

`origin opposite-color candle volume > 1.5 × preceding 20-bar mean`은 사용자가 지정한 구조적 차별성 기준을 통과하지 못해 실험 후보에서 기각했다. preregistration, 데이터 행 열람, 합성 테스트, 백테스트는 하지 않았다.

## 이유

- R4 `volume_displacement`도 BOS 신호봉 거래량을 직전 20개 봉의 중앙값과 비교해 1.5배 이상인지 판단한다. 이후 같은 20봉 안의 마지막 반대색 봉을 origin으로 선택한다.
- 제안은 같은 한 봉 상대거래량 필터를 origin 봉에 옮기고 중앙값을 평균으로 바꾸는 형태다. origin 봉과 BOS 봉의 시장 의미가 다를 수 있어 설명 가설은 달라지지만, 실행 규칙 차이는 한 봉을 바꾼 상대 거래량 threshold 변형으로 남는다.
- 독립 red-team 두 검토 모두 이를 독립 core/증거로 세지 말라고 권고했다. 한 검토는 “단일봉 위치·평균/중앙값 변경이면 reject”라는 사용자 기준을 직접 적용해 후보 자체를 명시적으로 기각했고, 다른 검토도 차이는 약하며 비독립 필터 변형이라고 한정했다.
- 거래량만으로 매수·매도 주체나 흡수를 확인할 수 없으므로 해당 안을 `absorption`으로 부르는 것도 허용하지 않는다.

## 검토된 다음 가설

새 대안은 BOS 직전 마지막 한 개 반대색 봉 대신 정확히 세 개의 연속된 반대색 4시간봉 전체 high-low envelope를 zone으로 쓰는 구조 변경이다. 이는 zone 생성 단위를 한 봉에서 세 봉 cluster로 바꾸므로 단순한 volume 필터 위치 변경과 다르다. 독립 검토에서는 R4 `bos_origin` 대비 구조적으로 별도 진단이 가능하다고 보았으나, 더 넓은 zone이 최초 접촉 시각·무효화·risk·target 거리를 기계적으로 바꾸므로 기존 single-origin baseline 및 같은 BOS events에서의 single-candle geometry control을 함께 비교하라고 권고했다. 이 대안은 아직 preregister되거나 실행되지 않았다.

## 보존된 초안

`PREREG_R50_UM_APPROACH_VOLUME_DROUGHT_20261128.md`는 이후 사용자가 바꾼 후보에 따라 superseded draft로 표시했다. 실행·데이터 접근을 허용하지 않는다.

## 확인 경계

- 검토 파일: `crypto.py`의 `r4_zones`와 R4/R11/R18/R30/R38 preregistration·구현의 제한된 정적 대조.
- 데이터 접근: manifest 메타데이터 범위 외 신규 데이터 접근 없음. 가격행·funding 행·공유 ledger 미열람.
- 별도 확인: 23개 고정 심볼의 2022-01~2026-05 manifest 월 파일명은 심볼별 53/53이었다. 본 확인은 파일 내부 연속성, official checksum, 파생 계보를 검증하지 않는다.
- 테스트, 다운로드, API, commit/push 없음.

최종 상태: 상대 거래량 한 봉 제안은 사전등록 전에 기각했다.
