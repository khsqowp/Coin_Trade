# Z9 갱신 · Z5 개발 점검표 · 2026-12-08

**개발 완료 10/17 (58.8%). AWS 실행 준비 안 됨.**

완료율은 동일 가중 점검 항목의 완료 비율이다. 부분·미완·차단·PENDING 모두 분모에 포함한다.
기존 레인 지시의 P0 계약, P1 회계, P2 통합을 따랐다. P3 탐색·저장소와 P4 확장·운영은 Z5 통합 분류다.
완료 표시는 나열한 산출물과 유효한 로컬 회귀 범위에 적용된다.

완료 10 · 부분 4 · 미완 1 · 차단 2 · PENDING 0

| 단계 | 항목 | 상태 | 근거 파일 | 남은 검증 |
|---|---|---|---|---|
| P0 | 모듈 계약·TrialLedger | 완료 | [rm0_contract.py](rm0_contract.py), [rm0_test.py](rm0_test.py), [RM0_CONTRACT_20261207.md](RM0_CONTRACT_20261207.md), [REPORT_RM0_20261207.md](REPORT_RM0_20261207.md) | — |
| P1 | 공통 회계·원자 모듈 | 완료 | [k1_kernel.py](k1_kernel.py), [k1_parity.py](k1_parity.py), [k2_executor.py](k2_executor.py), [k2_test.py](k2_test.py), [REPORT_K1_20261207.md](REPORT_K1_20261207.md), [REPORT_K2_20261207.md](REPORT_K2_20261207.md) | — |
| P1 | 벤치마크·체제 재채점 | 완료 | [rm1_benchmark.py](rm1_benchmark.py), [rm1b_nav.py](rm1b_nav.py), [rm1b_test.py](rm1b_test.py), [REPORT_RM1B_20261207.md](REPORT_RM1B_20261207.md), [z9_rm1b_test.py](z9_rm1b_test.py) | — |
| P1 | 한국 총수익 기준 | 차단 | [REPORT_RM1B_20261207.md](REPORT_RM1B_20261207.md) | 데이터 · KOSPI200 총수익 TRAIN 경로 부족 |
| P2 | 통계 확증 퍼널 | 부분 | [rm2_funnel.py](rm2_funnel.py), [rm2_null.py](rm2_null.py), [rm2_smoke.py](rm2_smoke.py), [REPORT_RM2_20261207.md](REPORT_RM2_20261207.md), [z9_funnel.py](z9_funnel.py) | RM2 코인 4·미국 3셀 TRAIN 진단, 통계 통과 0 · 실자료 확증 미실행 |
| P2 | K3 통합·미국 및 코인 TRAIN 전수 재검증 | 완료 | [k3_evaluate.py](k3_evaluate.py), [k3_integration_test.py](k3_integration_test.py), [REPORT_K3_20261207.md](REPORT_K3_20261207.md), [z1_run.py](z1_run.py), [z1_test.py](z1_test.py), [REPORT_Z1_20261208.md](REPORT_Z1_20261208.md) | — |
| P3 | 탐색·민감도·레지스트리 | 완료 | [s1_search.py](s1_search.py), [s1_test.py](s1_test.py), [rm3_registry.py](rm3_registry.py), [rm3_test.py](rm3_test.py), [REPORT_S1_20261207.md](REPORT_S1_20261207.md), [REPORT_RM3_20261207.md](REPORT_RM3_20261207.md) | — |
| P3 | 지식 저장소·백필 | 완료 | [y2_store.py](y2_store.py), [y2_test.py](y2_test.py), [REPORT_Y2_20261208.md](REPORT_Y2_20261208.md) | — |
| P3 | 분모·체제·재조합 통합 | 부분 | [z2_backfill_y3.py](z2_backfill_y3.py), [z2_enrich_ingest.py](z2_enrich_ingest.py), [z2_ledger_report.py](z2_ledger_report.py), [z2_test.py](z2_test.py), [REPORT_Z2_20261208.md](REPORT_Z2_20261208.md), [z7_backfill_z1.py](z7_backfill_z1.py), [z7_test.py](z7_test.py), [REPORT_Z7_20261208.md](REPORT_Z7_20261208.md) | Z7 신규 446셀의 체제별 근거 미평가, z2_test 부분 |
| P3 | 샤드·재개·조건부 축 | 완료 | [y3_batch.py](y3_batch.py), [y3_axes.py](y3_axes.py), [y3_test.py](y3_test.py), [REPORT_Y3_20261208.md](REPORT_Y3_20261208.md) | — |
| P3 | 예산 제한 탐색·고원 감사 | 완료 | [z4_search_policy.py](z4_search_policy.py), [z4_test.py](z4_test.py), [REPORT_Z4_20261208.md](REPORT_Z4_20261208.md) | — |
| P4 | 사이징·타임프레임·체제 슬리브 | 부분 | [rm4_position.py](rm4_position.py), [REPORT_RM4_20261207.md](REPORT_RM4_20261207.md), [y5_sizing.py](y5_sizing.py), [y5_timeframe.py](y5_timeframe.py), [y5_test.py](y5_test.py), [REPORT_Y5_20261208.md](REPORT_Y5_20261208.md), [z9_accounting_test.py](z9_accounting_test.py) | Y5 잠긴 보유분 주문 정책 차이 분리, 실자료 완전 일치 미검증 |
| P4 | 레거시 회계 라우팅 | 부분 | [y1_route.py](y1_route.py), [y1_test.py](y1_test.py), [y1_MIGRATION.md](y1_MIGRATION.md), [REPORT_Y1_20261208.md](REPORT_Y1_20261208.md), [z3_cli.py](z3_cli.py), [z3_test.py](z3_test.py), [REPORT_Z3_20261208.md](REPORT_Z3_20261208.md), [z9_walk.py](z9_walk.py), [z9_registered.py](z9_registered.py) | BA3 코인·미국 각 50셀 NAV 검증, 실제 외부 폴드 미선택 · 원본 CLI·샤드 통합 미검증 |
| P4 | 코인 단기 봉 데이터 경로 | 완료 | [z6_archive.py](z6_archive.py), [z6_bars.py](z6_bars.py), [z6_test.py](z6_test.py), [REPORT_Z6_20261208.md](REPORT_Z6_20261208.md) | — |
| P4 | Z5 제안서·자동 점검 | 완료 | [Z5_AWS_PROPOSAL_20261208.md](Z5_AWS_PROPOSAL_20261208.md), [z5_dev_checklist.py](z5_dev_checklist.py), [z5_regression.py](z5_regression.py), [z5_test.py](z5_test.py) | — |
| P4 | AWS 실행 연결 | 미완 | — | K3 운반 + BA1 후보 평가 + Parquet 전용 원장 + 공유 비용 차단의 통합 증거 없음 |
| P4 | AWS 운영 준비·사용자 승인 | 차단 | [y4_signer.py](y4_signer.py), [y4_ami_manifest.py](y4_ami_manifest.py), [y4_setup_aws.py](y4_setup_aws.py), [y4_test.py](y4_test.py), [REPORT_Y4_20261208.md](REPORT_Y4_20261208.md) | 사용자 결정 · 키/AMI/리전/예산/명시 승인 및 인프라 검증 |

## 전체 회귀

54개 모듈, 총 446개 unittest 실행. 통과 38 · 부분 16 · 실패 0 · 차단 0 · PENDING 0 · 미수집 0. 어댑터는 하위 시험 묶음당 unittest 1개로 집계한다.

| 모듈 | 상태 | 실행 | 통과 | 실패·오류 | 건너뜀 | 범위·사유 |
|---|---|---:|---:|---:|---:|---|
| [CR2_test.py](CR2_test.py) | 통과 | 4 | 4 | 0 | 0 | — |
| [CR3_test.py](CR3_test.py) | 통과 | 6 | 6 | 0 | 0 | — |
| [CR4_test.py](CR4_test.py) | 통과 | 4 | 4 | 0 | 0 | — |
| [FX11_test.py](FX11_test.py) | 부분 | 6 | 6 | 0 | 0 | 서명 생성 시험 제외 |
| [FX1_test.py](FX1_test.py) | 통과 | 11 | 11 | 0 | 0 | — |
| [FX3_test.py](FX3_test.py) | 부분 | 1 | 1 | 0 | 0 | TRAIN 승인 기록 생성 시험 제외 |
| [FX5_test.py](FX5_test.py) | 부분 | 11 | 11 | 0 | 0 | TRAIN 승인 기록 생성 시험 제외 |
| [FX8_test.py](FX8_test.py) | 부분 | 9 | 9 | 0 | 0 | Z5 기존 통과분. 실패 2건은 z9_regression_test에서 대체 검증 |
| [K1_test_coin_roster_v2.py](K1_test_coin_roster_v2.py) | 부분 | 6 | 6 | 0 | 0 | 실자료 재생 제외 |
| [K2_test_coin_roster_v3.py](K2_test_coin_roster_v3.py) | 부분 | 3 | 3 | 0 | 0 | 승인 토큰 파일 생성 및 실자료 재생 제외 |
| [K3_test.py](K3_test.py) | 부분 | 12 | 12 | 0 | 0 | 실자료 재생 제외 |
| [K4_test.py](K4_test.py) | 부분 | 12 | 12 | 0 | 0 | 실자료 재생 제외 |
| [K5_test.py](K5_test.py) | 통과 | 8 | 8 | 0 | 0 | — |
| [KR1_test.py](KR1_test.py) | 통과 | 6 | 6 | 0 | 0 | — |
| [KR1b_test.py](KR1b_test.py) | 통과 | 10 | 10 | 0 | 0 | — |
| [M5_test.py](M5_test.py) | 통과 | 1 | 1 | 0 | 0 | — |
| [US2_test.py](US2_test.py) | 통과 | 4 | 4 | 0 | 0 | — |
| [ba3_test.py](ba3_test.py) | 통과 | 10 | 10 | 0 | 0 | — |
| [ba4_test.py](ba4_test.py) | 통과 | 4 | 4 | 0 | 0 | — |
| [ba5_fx9_test.py](ba5_fx9_test.py) | 부분 | 11 | 11 | 0 | 0 | 승인 서명 생성 시험 제외 |
| [ba5_test.py](ba5_test.py) | 통과 | 12 | 12 | 0 | 0 | — |
| [ba6_test.py](ba6_test.py) | 통과 | 13 | 13 | 0 | 0 | — |
| [data1_test.py](data1_test.py) | 통과 | 9 | 9 | 0 | 0 | — |
| [h6_test.py](h6_test.py) | 부분 | 0 | 0 | 0 | 0 | z9_boundary_test에서 안전 범위 재검증. H7 3건 제외 |
| [h7_test.py](h7_test.py) | 부분 | 0 | 0 | 0 | 0 | z9_boundary_test에서 안전 범위 재검증. H7 3건 제외 |
| [ir1_test.py](ir1_test.py) | 통과 | 8 | 8 | 0 | 0 | — |
| [k2_test.py](k2_test.py) | 통과 | 21 | 21 | 0 | 0 | — |
| [k3_integration_test.py](k3_integration_test.py) | 통과 | 8 | 8 | 0 | 0 | — |
| [m4_test.py](m4_test.py) | 통과 | 5 | 5 | 0 | 0 | — |
| [rm0_test.py](rm0_test.py) | 통과 | 10 | 10 | 0 | 0 | — |
| [rm1b_test.py](rm1b_test.py) | 부분 | 1 | 1 | 0 | 0 | 실자료 재생·CSV 직접 읽기 제외 |
| [rm3_test.py](rm3_test.py) | 통과 | 9 | 9 | 0 | 0 | — |
| [s1_test.py](s1_test.py) | 통과 | 32 | 32 | 0 | 0 | — |
| [sp1_test.py](sp1_test.py) | 통과 | 13 | 13 | 0 | 0 | — |
| [u1_test.py](u1_test.py) | 통과 | 6 | 6 | 0 | 0 | — |
| [x1_test.py](x1_test.py) | 부분 | 0 | 0 | 0 | 0 | z9_boundary_test에서 안전 범위 재검증. H7 3건 제외 |
| [x2_test.py](x2_test.py) | 부분 | 0 | 0 | 0 | 0 | z9_boundary_test에서 안전 범위 재검증. H7 3건 제외 |
| [y1_test.py](y1_test.py) | 통과 | 12 | 12 | 0 | 0 | — |
| [y2_test.py](y2_test.py) | 통과 | 18 | 18 | 0 | 0 | — |
| [y3_test.py](y3_test.py) | 통과 | 1 | 1 | 0 | 0 | — |
| [y4_test.py](y4_test.py) | 부분 | 11 | 11 | 0 | 0 | Z5 기존 통과분. 실패 2건은 z9_regression_test에서 대체 검증 |
| [y5_test.py](y5_test.py) | 통과 | 22 | 22 | 0 | 0 | — |
| [z1_test.py](z1_test.py) | 통과 | 6 | 6 | 0 | 0 | — |
| [z2_test.py](z2_test.py) | 부분 | 7 | 7 | 0 | 0 | 실자료 통합 재생 제외 |
| [z3_test.py](z3_test.py) | 통과 | 5 | 5 | 0 | 0 | — |
| [z4_test.py](z4_test.py) | 통과 | 16 | 16 | 0 | 0 | — |
| [z5_test.py](z5_test.py) | 통과 | 6 | 6 | 0 | 0 | — |
| [z6_test.py](z6_test.py) | 통과 | 18 | 18 | 0 | 0 | — |
| [z7_test.py](z7_test.py) | 통과 | 6 | 6 | 0 | 0 | — |
| [z9_regression_test.py](z9_regression_test.py) | 통과 | 4 | 4 | 0 | 0 | Z9 |
| [z9_boundary_test.py](z9_boundary_test.py) | 통과 | 21 | 21 | 0 | 0 | Z9 |
| [z9_rm1b_test.py](z9_rm1b_test.py) | 통과 | 1 | 1 | 0 | 0 | Z9 |
| [z9_accounting_test.py](z9_accounting_test.py) | 통과 | 2 | 2 | 0 | 0 | Z9 |
| [z9_walk_test.py](z9_walk_test.py) | 통과 | 4 | 4 | 0 | 0 | Z9 |

## Z9 추가 확인

- FX8/Y4 대체 시험 및 H6/H7/X1/X2 안전 범위 재실행
- RM1B 보관 점수와 hx_nav 필드 전체 일치
- RM2 코인 4·미국 3셀 TRAIN 진단, 통계 통과 0
- Y5 잠긴 보유분 주문 정책 차이 분리, 실자료 완전 일치 미검증
- BA3 코인·미국 각 50셀 NAV 검증, 실제 외부 폴드 미선택
