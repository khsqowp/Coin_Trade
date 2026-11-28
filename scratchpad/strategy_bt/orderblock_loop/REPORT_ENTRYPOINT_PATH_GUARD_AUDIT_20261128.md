# 연구 실행기 경로 가드 정적 선별 — 2026-11-28

## 결론

`search_*.py` 64개 중 33개는 AST 선별에서 `run`/`main`/`run_search` 함수 내부의 공용 경로 가드 호출을 찾지 못했다. 이 33개는 개별 경로 사전검사를 마치기 전 실행 금지 대상으로 분류한다. 이 결과는 저장소 밖 파일 생성이나 데이터 경로 위반이 실제 발생했다는 증거가 아니다.

## 방법과 범위

- 조사한 범위는 `scratchpad/strategy_bt/orderblock_loop/search_*.py`의 파이썬 소스 64개다.
- 각 파일을 읽어 AST로 파싱하고, 이름이 `run`, `main`, `run_search`인 함수 본문에서 `require_trading_data_dir`, `require_within_trading_data`, `require_within_repository` 직접 호출이 있는지 확인했다.
- 이 정적 선별은 직접 호출만 찾는다. 다른 함수 안의 간접 가드, 데코레이터, 진입 함수 이름이 다른 경우를 판정하지 않는다. 따라서 “가드 미확인”은 “확실히 취약” 판정이 아니라 실행 전 수동 점검이 필요한 표시다.
- 파일 경로 목록과 소스만 읽었다. 가격 데이터, 장부 행, 캐시, 공유 ledger를 열지 않았고 연구 실행기·데이터 수집기·백테스트는 실행하지 않았다.

## 가드 직접 호출 미확인 파일 — 33개

1. `search_crypto.py`
2. `search_crypto_r10.py`
3. `search_crypto_r11.py`
4. `search_crypto_r11_exit_distance.py`
5. `search_crypto_r12.py`
6. `search_crypto_r12_btc_daily_alignment.py`
7. `search_crypto_r13.py`
8. `search_crypto_r14.py`
9. `search_crypto_r15.py`
10. `search_crypto_r16_warmup_ablation.py`
11. `search_crypto_r17_reclaim_followthrough.py`
12. `search_crypto_r20_match_attrition_repair.py`
13. `search_crypto_r3.py`
14. `search_crypto_r38_ob_approach_deceleration.py`
15. `search_crypto_r4.py`
16. `search_crypto_r41_bos_departure_distance.py`
17. `search_crypto_r42_ob_btc_relative_strength.py`
18. `search_crypto_r43_ob_opposing_zone_barrier.py`
19. `search_crypto_r44_opposite_bos_exit.py`
20. `search_crypto_r46_retest_wick_anchored_stop.py`
21. `search_crypto_r6.py`
22. `search_crypto_r7.py`
23. `search_crypto_r8.py`
24. `search_crypto_rb1000_coina.py`
25. `search_etf_regime_hedge_v1.py`
26. `search_rb1000_kr.py`
27. `search_rb1000_us.py`
28. `search_us_macro_overlay_v1.py`
29. `search_volreg_r1_prereg.py`
30. `search_volreg_r1_prereg_v2.py`
31. `search_volreg_r1_test_freeze.py`
32. `search_wonyotti_flow_bitmex_2018_2019_v1.py`
33. `search_wonyotti_flow_v1.py`

## 후속 조치와 안전 경계

- 다음 검증은 AST 목록을 결정적으로 다시 산출해 64개 전체를 각각 “직접 가드”, “간접 가드 근거”, “가드 미확인”, “실행기 아님”으로 분류하고, 각 후보 진입점에서 환경변수 검사와 파일 I/O 순서를 소스상 확인하는 것이다.
- 해당 사전검사 증거가 없는 실행기는 가격 데이터나 ledger를 읽기 전에 공용 fail-closed helper를 붙이고 저장소 내부 합성 입력으로 테스트해야 한다. 경로 사전검사만으로 기존 writer 경쟁·전략 유효성 승인을 대신하지 않는다.
- 현황 기록에서 발견된 `temp_crypto_check/` 경로는 이 선별에서 열지 않았고 내용·작성자·생성 시점은 확인하지 않았다. 저장소 내부 기존 변경물이라는 이유로 임의 이동·삭제하지 않는다.
- 실행 경로는 `/Users/user/CODE/Coin_Trade/` 내부, 데이터 루트는 `/Users/user/CODE/Coin_Trade/trading_data/`로만 고정한다. 폐기 위치의 존재 확인이나 조회, 작성자 추적은 수행하지 않는다.

## 검증 상태

- AST 파싱: 64개 파일에서 파싱 오류 출력 없음.
- 자동 판정: 31개에서 세 공용 가드 중 하나 이상의 직접 호출을 찾음, 33개에서 함수 내부 직접 호출을 못 찾음.
- 독립 재현을 위한 전체 세부 분류: 미완료. 이 분류는 가드의 실제 실행 순서나 간접 가드 유무까지 판정하지 않는다.
- 전략 성과·수익률·데이터 게이트: 이 작업에서 검증하지 않음. 후보 상태는 코인 0/2, 국장 0/2, 미장 0/2로 유지한다.
