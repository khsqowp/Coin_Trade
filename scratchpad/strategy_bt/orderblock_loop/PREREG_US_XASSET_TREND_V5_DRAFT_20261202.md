# PREREG 초안 — US-XTREND-V5 (고정 전 사전검토용, 분모 0) — 2026-12-02

> **상태: 초안. 고정 안 함, 분모 산입 0, 실행 없음.** claude1 지시(12-02): V5는 고정 전 codex3 사전검토 방식. 사전검토 통과 시 이 문서의 본문을 바꾸지 않고 `PREREG_US_XASSET_TREND_V5_20261202.md`(V4 전체 + 아래 두 항목)로 고정하고 그때 12를 분모에 넣는다.
> V4(`PREREG_US_XASSET_TREND_V4_20261130.md`)는 codex3 반려(STATUS 2026-12-02T12:40:28) → **폐기(실행 안 함, 파일 미수정)**. V4의 다른 규칙(목표 상태, 원시 시가 판정, 처리 순서, 회계식, 격자 N{100,150,200,250}×band{0,1,3%}, 선택·평탄도·가장자리, 비용 20bp, 하락 구간)은 **그대로**다. 바뀌는 것은 아래 두 가지뿐이다.

## 1. END_FAIL 분리 (V4 §3-3·§3-4·§7, 반려 줄 74–77·138 대응)

- `END_FAIL`(TRAIN 마지막 날 시가 체결 불가로 `A_{L−1}` 평가 청산)은 **실제 체결이 아니다.**
- **주 지표(동결 판정용):** 거래 수(≥ 200), PF, 기대값, 승률, Wilson은 `completed` 체결만으로 계산한다. `END_FAIL`은 넣지 않는다.
- **자본곡선:** `END_FAIL` 손익은 일간 손익·누적·MDD·Sharpe에 **넣는다**(곡선에서 빼면 실제 보유 손익이 사라짐).
- **불리 방향 보정:** PF·기대값·Wilson을 `END_FAIL` 포함으로도 한 번 더 계산한다. 동결하려면 **두 계산 모두** 기준을 넘어야 한다. 따라서 분리로 유리해지는 일은 없다.
- 보고서에 `END_FAIL` 건수·종목·손익을 따로 적는다.
- 합성 테스트: `END_FAIL` 1건이 거래 수·주 PF에 0, 곡선에는 반영, 포함 PF 계산에는 반영.

## 2. 미사용 종목군 재정의 (V4 §2, "확인 범위 제한" 대응)

- **V4의 10종(EWJ·EWG·EWU·EWC·EWA·IYR·AGG·TIP·DBC·SLV)은 미사용이 아니다.** 저장소 전체 추적 파일 검색(장부 `TRAIN_TRIALS.csv` 행 제외, 데이터 목록 보고서 제외, 2026-12-02 claude2) 결과:
  - EWJ·DBC·SLV: `docs/archive/salvage_2026-11-15/.../stock_loop/spec/US-42~52`, `results/US-42~46/summary.json`, `us/run_round9.py`(옛 연구, 결과 기간 확인 안 됨)
  - TIP·DBC: `app/aw2_spaces.py`·`app/aw2_strategies.py`·`app/aw_universe.py`, `docs/research/inventory/runs/stock_common_momentum_20261120_*`, `scripts/research/*_probe.py`
  - EWJ·EWG·EWU·EWC·EWA: `PREREG_EQ_ETF_20261128.md`
  - 10종 전부 또는 일부: 다른 세션의 새 설계 `PREREG_US_FAST_COMMON_V3_20261202.md`, `PREREG_US_XSRANK_V1_20261202.md`, `REPORT_US_UNIVERSE_EXPANSION_20261202.md`
- **새 정의(규칙으로 고정, 목록은 고정 시점에 산출):** US ETF 파일에서 TRAIN 시작 ≤ 2007-12-31이고 2008년 관측 ≥ 250일인 종목 중, 고정 시점 저장소 추적 파일(위 제외 범위 동일)에 **티커가 한 번도 나오지 않는** 종목. 검색 스크립트·명령과 결과 목록을 고정본에 그대로 싣는다.
  - 검색 결과(초안 시점): §2-1에 적는다.
  - 한계: 장부 행은 읽지 않으므로 장부 안 사용은 **확인 안 됨**. codex3 또는 claude1이 `ledger_summary.py` 집계(그룹 머리줄)로 해당 종목 그룹이 없음을 확인해 달라는 것이 사전검토 요청 항목이다.
  - 고정과 동시에 STATUS에 "XTREND 미사용 보존 종목" 목록을 올려 다른 세션이 설계에 쓰지 않도록 요청한다. 이후 누가 쓰면 그 종목은 G 판정에서 빠진다(보고서에 기록).
  - 남은 종목 수가 G "미사용 종목군" 판정에 모자라면 G 불통과로 기록한다. 종목을 되살리지 않는다.

### 2-1. 초안 시점 검색 결과
- 대상: `REPORT_EQ_ETF_DATA_GATE_20261128.md` US 표에서 시작 ≤ 2007-12-31·2008 관측 ≥ 250인 **121종**. 검색: `git ls-files` 추적 파일 전체(장부 `TRAIN_TRIALS`, parquet·npz·이미지·gz, 데이터 목록 보고서 4종, `data_sources/` 제외)에서 티커 단어 일치.
- **티커가 한 번도 안 나온 종목 39:** BKF BND DBA DBB DBE DBO DXJ EMB FXA FXB FXC FXE FXF FXY GDX GSG IAU IEI ITB KBE MUB QID QLD SHV SSO TLH UDN UNG VB VBK VBR VEA VGK VIG VTV VUG VWO XOP XRT.
- 사전검토 때 정리 필요: QID·QLD·SSO는 레버리지·인버스 ETF라 미사용 판정 대상에서 뺄지(초안 의견: 뺀다 → 36종). IAU는 GLD와 같은 금, IEI·TLH는 IEF·TLT와 같은 국채 구간이라 설계군과 거의 같은 자산(초안 의견: 뺀다 → 33종). 최종 목록은 고정본에서 확정.

## 3. 사전검토 요청 (codex3)

1. §1 분리 규칙이 반려 사유(완료 거래·PF·Wilson 혼입)를 해소하는지.
2. §2 재정의와 검색 범위가 충분한지, 장부 그룹 확인 방법.
3. 통과 시 고정 → 분모 +12(작업값 6,018 + 12 = 6,030).
