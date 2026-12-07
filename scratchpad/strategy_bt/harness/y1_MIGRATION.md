# Y1 회계 경로 통합 · 이전 지도 · 2026-12-08

이 문서는 레거시 CLI·스크립트마다 대체 호출과 남은 차이를 적는다. 대체 경로는 `y1_route.evaluate_cell_v2`이며, 회계는 모두 K1 `AccountingKernel.run`이 계산한다. 레거시 엔진은 동결 참조로 남는다. 아래 "남은 차이"에 없는 기능은 호출 시 `NotImplementedError`를 내며, 조용히 다른 값을 내지 않는다.

## 라우팅 계약

| 셀 타입 | 경로 | 회계 | 비고 |
|---|---|---|---|
| `ba2_registry.CellSpec` (BA1·BA2 코인/미국 ETF) | `_route_plugin` → `ba1_panel.get_targets` → `AccountingKernel.run` | K1 | 가중치는 동결 플러그인이 만든다 |
| `y1_route.TreeCell` (K2 모듈 트리, 전체 표본) | `_route_tree` → `k3_exec.execute`(폐쇄 루프) → `AccountingKernel.run` 재생 | K1 | 두 NAV가 2e-12 안에서 같아야 반환 |
| BA3 임계값 셀 | 라우팅 안 함 (`NotImplementedError`) | — | 결정이 레거시 루프 안에서 나온다. K1 수준 검증은 `k1_parity` |
| `market="kr"` | `NotImplementedError` | — | KR 비대칭 비용 어댑터가 없다 |

반환 스키마 (`CORE`): `net, sharpe, mdd, forced_delist_exits, closed_episodes, profit_factor, returns, fills, nav`, 그리고 `path`, `not_covered`. 트리 경로는 `loop_max_nav_error`와 `k3`(K3 평가 필드, `Evaluator`를 넘길 때만)를 더한다.

## 레거시 CLI·스크립트별 이전표

| 레거시 | 역할 | 대체 호출 | 남은 차이 |
|---|---|---|---|
| `aws_sprint/ba1_batch.py` `grid`/`run`/`merge` | 격자 열거, 샤드 체크포인트, 배치 게이트 | 격자 ID는 `iter_cells`와 `make_cell_spec`이 같은 ID를 만든다 (144/144 검증). 셀 실행: `evaluate_cell_v2(spec, Context(ba1=panel), features=CORE)` | 샤드·체크포인트·`aggregate`·Holm·순환 이동 게이트는 여전히 `ba1_batch`가 맡는다. `null_*`, `benchmark`, `excess` 요청은 `NotImplementedError` |
| `aws_sprint/ba1_panel.py` `Evaluator.evaluate` | BA1 셀의 전체 평가 dict | 핵심 지표만 `evaluate_cell_v2` | 벤치마크 초과(`Execution.benchmark`, 정적 동일가중 보유), 60/40, 연도별·사건 제외, 시간 분할, 종목 분할, 집중도, 순환 이동 귀무 검정이 없다 |
| `aws_sprint/ba1_panel.py` `Execution` (BA1 회계) | 레거시 회계 엔진 | `AccountingKernel` + `Panel.from_ba1` (이미 사용 중) | 레거시 객체는 준비용 배열을 만들 때만 쓰이며 NAV는 커널이 낸다. 샤프 계산은 `Execution.sharpe`와 같은 수식을 `y1_route`에 복제했다 |
| `harness/ba2_smoke_run.py`, `ba2_test_*.py` | BA2 플러그인 스모크·회귀 시험 | 플러그인 자체 시험으로 유지. 실행 경로 확인은 `y1_parity.plugin_parity` | BA2 시험은 레거시 엔진을 직접 쓰므로 바꾸지 않는다 |
| `harness/ba4_batch.py`, `ba4_*` | BA4 플러그인 배치 | `get_plugin`이 BA4 이름을 해석하므로 `evaluate_cell_v2`로 실행 가능 | BA4 라우팅은 합성 픽스처로 돌리지 못했다. 기준 자산 BTCUSDT 요구 조건을 합성 패널이 충족하지 않는다. 실데이터 검증 전까지 미검증 |
| `harness/ba3_run.py` (`--out`, `--config`, `--smoke`) | BA3 임계값 탐색·지형도 | 없음. K1 수준은 `k1_parity.ba3_parity` (648+128 셀 동등성) | 진입·청산·익절·손절이 레거시 루프 안에서 결정된다. 라우팅하려면 테이프 캡처 어댑터가 필요하다. 이번 레인 밖이다 |
| `harness/ba3_engine.py` `_trade`, `Panel` | BA3 회계 | `k1_kernel._trade`, `AccountingKernel` (`Panel.from_ba3`) | 동결 참조로 남고, 호출 교체는 하지 않았다 |
| `harness/k3_pilot.py` (`--market`) | K2 트리 파일럿 | `evaluate_cell_v2(TreeCell(tree, delay, cost), Context(k1_panel, views, fees, evaluator))` | `TreeCell`은 전체 표본만 받는다. 시간 분할(`time_early`·`time_late`)과 종목 분할은 `k3_evaluate.Evaluator.segment`가 계속 맡는다. K3 평가 필드 경로는 실제 TRAIN 기준치가 필요해 합성 시험에서 돌리지 않았다 |
| `harness/k3_evaluate.py` `Evaluator.run`/`__call__` | K3 평가 callable | 위와 같이 `Evaluator`를 `Context.evaluator`로 넘긴다 | 구간 셀(`sample`)은 `TreeCell`에 없다. 레거시 `execute`를 직접 부른다 |
| `harness/k3_exec.py` `execute` | K2 폐쇄 루프 | 라우터가 내부에서 부른다 | 루프 자체는 레거시 `Book` 회계 원시 함수를 쓴다. 최종 NAV는 커널 재생 결과다 |
| `harness/hx_coin.py`, `hx_us.py` (`plugin.fn`, `plugin.weights`) | 플러그인 가중치 | `ba1_panel.get_targets`가 그대로 호출 | 신호 생성은 레거시 그대로 둔다. 회계만 커널로 옮겼다 |
| `harness/k1_parity.py` `main` | K1 동등성 실행 | `y1_parity.run` (추가 라우팅 동등성) | `k1_parity`는 기준 커밋을 가져오는 참조 로더를 쓴다. 바꾸지 않았다 |
| `harness/rm1_*`, `rm1b_*`, `rm2_*`, `rm3_*`, `rm4_*` 스모크·재채점 | 레짐·퍼널·레지스트리 도구 | 대체 없음. 회계를 호출하지 않는 한 그대로 둔다 | 재채점 경로가 BA1 `Execution`을 직접 쓰면 그 호출 전까지 레거시다 |
| `aws_sprint/ba5_*`, `ba6_*` | AWS 스프린트 배치·게이트 | 대체 없음. 이번 레인은 AWS를 호출하지 않았다 | 실행 전 `evaluate_cell_v2`로 옮기려면 별도 승인과 재검증이 필요하다 |

## 호출 예시

```python
from y1_route import Context, TreeCell, evaluate_cell_v2
from ba2_registry import make_cell_spec
spec = make_cell_spec(market="coin", plugin="ba2_coin_funding_carry",
                      universe_mode="survivor_only", params={...}, cost_mult=1.0, lag=1)
out = evaluate_cell_v2(spec, Context(ba1=prepared_ba1_panel))
```

## 남은 차이 (요약)

1. BA1 벤치마크 초과, 60/40, 연도·사건 제외, 시간·종목 분할, 집중도, 순환 이동 귀무 검정은 커널 경로에 없다. 요청하면 `NotImplementedError`가 난다.
2. BA3 임계값 셀은 라우팅하지 않는다. K1 수준 동등성(648+128)은 `k1_parity`가 확인한다.
3. K2 트리는 전체 표본과 delay·cost 1~2만 지원한다. 구간 셀은 `k3_evaluate.Evaluator`가 맡는다.
4. BA4 라우팅은 실데이터 검증이 없다.
5. KR 시장은 지원하지 않는다.
6. K3 평가 필드(`k3`)는 실제 TRAIN 기준치(RM1B 매니페스트)가 필요하다. 이번 합성 시험에서는 채우지 않았다.
