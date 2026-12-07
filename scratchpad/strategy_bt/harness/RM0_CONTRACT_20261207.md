# RMSRE P0 module contract · RM0 · 2026-12-07

## Objective and scope

Maximize **net excess return against the declared benchmarks for each market** on matched dates and under comparable accounting. A positive excess alone is insufficient. Statistical evidence, trading costs, drawdown, data boundaries and point-in-time coverage constrain eligibility. RM0 defines the interface and identity. The RM0 smoke evaluates synthetic values only.

## Common module protocol

Every implementation supplies `name`, `version`, `slot`, `param_axes`, `requires_fields`, `warmup` and deterministic `evaluate(view, params, inputs)`. The registered descriptor adds the automatically derived `code_hash`. A name and version pair is unique in a registry. Keep implementation objects stateless and freeze their behavior after registration. Parameters and child nodes hold all per-cell choices.

| Metadata | Meaning |
|---|---|
| `name`, `version` | Stable module name and explicit implementation revision. |
| `code_hash` | SHA-256 of the Python class qualified name encoded as UTF-8, a NUL separator, and the owning repository Python file's bytes. Same-file helper edits affect the digest. Version changes and the interface version must cover dependency changes beyond that file. |
| `param_axes` | Named finite grids with inclusive `min` and `max`, positive `step`, and exact `dtype` (`int`, `float`, `bool`). Stepping starts at `min`. `constraints` is a tuple of excluded values. `active_if` is a conjunction of typed equality conditions on other axes. Dependencies must be acyclic and inactive keys are omitted. A joint constraint across axes belongs to a declared core eligibility policy and its decision stays in the ledger after admission. |
| `requires_fields` | Declared raw fields visible to this node. The core validates schema, availability and timestamps. A parent receives child outputs through named ports. |
| `warmup` | Nonnegative minimum completed bars in the node's timeframe before evaluation. The core schedules readiness for each node and port, including resampling and stacked indicator warmups. |

A new file can define a conforming module and register an instance through `ModuleRegistry.register`. A consumer enumerating `iter_nodes(slot)` receives its declared grid without edits to existing modules or a static catalog. For a composite, pass its explicitly selected child nodes at registration. Enumerate alternate child configurations in the calling composition plan. Registry enumeration is candidate generation. Admission to a research family belongs to the core. Frozen BA runners continue to use their own APIs.

## Slots and explicit dependencies

| Slot | Input and output contract |
|---|---|
| Universe | Point-in-time listing, delisting, liquidity and tradability fields → eligible symbols or mask. The core owns the historical roster and forced-delisting handling. |
| Indicator (zero to many) | Declared causal history and upstream outputs → named features with a decision timestamp. |
| Condition | Explicit predicates or indicators → AND, OR, or weighted condition. The composite names its ports, and its parameters or explicitly versioned code establish weights and threshold. |
| Signal | Conditions, features and eligibility → timestamped intent or target. |
| Entry | Intent, eligibility and explicit position state → entry proposal. The accounting clock determines execution. |
| Stop | Explicit position state and price features → protective stop proposal. |
| TakeProfit | Explicit position state and price features → profit-taking proposal. |
| Exit | Named stop, profit-taking, signal and holding-period inputs → exit proposal. Core accounting resolves collisions using its versioned policy. |
| Sizing | Target, eligibility and accounting snapshot → proposed size. Core accounting applies limits and settles trades. |
| HoldingPeriod | Entry timestamp and completed bars on the declared clock → holding or expiry decision. |
| Timeframe | Market clock and completed source bars → resampled view with availability timestamps. An unfinished bar is unavailable. |
| MarketAdapter | Canonical market fields and calendar → market conventions, including session mapping, lot rules and funding event semantics. Data access stays with DataGate. |

An atomic module is a leaf. A composite has the same protocol and owns an ordered set of named input edges. Its children are modules or composites. The evaluator walks children before passing their outputs in a read-only mapping. A child cannot draw fields through an undeclared public port. Modules must avoid ambient globals, random draws, mutable shared state and direct I/O. Cash, positions, fills, funding, clocks, and upstream decisions cross boundaries as explicit inputs. The Python view enforces declared field names on its public method and relies on a trusted implementation and an authoritative causal view for time slicing. Slot-specific output schemas and scheduling belong to the consuming core.

## Core ownership

| Owner | Required responsibility |
|---|---|
| DataGate | Validate source, available fields, point-in-time membership, delisting coverage and permitted data dates before payload access. TRAIN upper bounds are coin 2023-11-06 and US/KR 2018-10-26. Dates from 2026-06-01 are sealed. |
| CausalView | Present completed observations available at the decision instant and enforce field/clock access. Check stacked warmup before evaluation. |
| AccountingKernel | Resolve proposal precedence, next-open fills, extra delay stress, fees, slippage, funding, corporate actions, forced exits and NAV. The base fill has `delay_bars=1`. The one-extra-bar stress has `delay_bars=2`. |
| TrialLedger | Admit each new cell once and retain unsuccessful, unscored and interrupted admissions in the raw denominator. Track resource use. |
| StatEngine | Check both chronological subsamples and unseen symbol halves on fixed definitions, use earlier history when available, check event concentration, run at least 1,000 circular shifts, and enforce family-wide adjustment and p-value resolution. |
| BenchmarkSuite | Declare relevant market references and align dates and accounting before comparing net returns. References include BTC and static alternatives for coins, SPY and suitable equal-weight or 60/40 references for US, and KOSPI200 total return for Korea when available. |
| ApprovalGate | Require evidence for the configured benchmark, drawdown, cost 2×, extra bar, statistical and boundary gates before confirmation. Holdout access or promotion requires its own authorization. |

## Canonical identity and BA2 linkage

The tree JSON stores `name`, `version`, `slot`, `code_hash`, active `params`, and a `children` array. Each edge stores `port` and the complete child node. Object keys sort lexicographically, arrays preserve declared order, ASCII escaping is enabled, separators are compact and non-finite JSON numbers are rejected. Float-axis negative zero normalizes to positive zero. Integer, boolean and float axis values preserve their respective JSON types.

Cell ID v2 is the full lowercase SHA-256 of the UTF-8 canonical JSON object with keys `module_tree` (embedded object), `data_hash` (full lowercase SHA-256), `scenario` (`cost_model`, `cost_multiplier`, `delay_bars`) and `interface_version` (default `rmsre/v2`). The caller binds `data_hash` to the approved snapshot and its market, cohort, membership, date boundary and split manifest. Cost model identity must bind the complete versioned accounting and cost policy.

`map_legacy_id` accepts the explicit v2 ID and the original BA2 full-cell payload including `universe_mode`. It calls BA2's existing `compute_cell_id` to retain its 16-hex ID and optionally verifies a stored expected ID. A BA2 pair key lacks `universe_mode`. Mapping preserves provenance. It neither proves numerical equivalence nor admits a new trial.

## Lifecycle, failures and ledger schema

Admission creates `UNTESTED`. Screening moves an eligible cell to `SCREENED`. Only a screened cell can move to `CONFIRMED`. Either nonterminal state can end as `FAILED` or `DATA_INSUFFICIENT`. Terminal records accept exact replay. Nonterminal updates may record cumulative resources without a state change.

Each row holds `cell_id`, `state`, `failure_codes`, `cpu_seconds` and `cost_micros` in a single run currency. Freeze that currency in the ledger manifest. Time and cost accumulate monotonically per cell. Both failure states require reasons. `DATA_INSUFFICIENT` accepts only data reasons.

| Failure class | Codes |
|---|---|
| Data | `DATA_BOUNDARY`, `DATA_FIELDS`, `DATA_SAMPLE`, `DATA_SURVIVORSHIP` |
| Contract and operations | `CAUSALITY`, `CONTRACT`, `EXECUTION`, `APPROVAL` |
| Evidence | `BENCHMARK`, `TIME_OOS`, `SYMBOL_OOS`, `NULL_TEST`, `MULTIPLE_TESTING` |
| Robustness | `COST_STRESS`, `DELAY_STRESS`, `DRAWDOWN`, `CONCENTRATION` |

The schema has one denominator, `cells_counted_in_denominator`, derived from the number of distinct admitted v2 IDs across all states. Aggregate CPU time and cost sum the per-cell cumulative values. The P0 implementation is an in-memory single-writer ledger. Persistent and sharded storage must reconcile unique IDs before computing family totals. Existing-result replay retains original trial provenance and contributes zero new admissions.

## 한글 요약

시장별 기준 자산이나 정적 포트폴리오와 같은 날짜·비용 조건에서 비교한 **비용 후 초과 수익**이 목적함수다. 시간 분할과 종목 반분, 1,000회 이상 순환이동, 다중검정, 비용 2배, 1봉 추가 지연, 낙폭, 상폐 포함 여부를 확인해야 한다.

원자와 복합 모듈은 하나의 인터페이스를 공유한다. 복합 모듈은 자식 출력의 포트 이름과 순서를 명시한다. 등록하면 해당 슬롯의 후보 열거에 자동 포함된다. 데이터·체결·통계·승인 권한은 코어에 있다.

v2 셀 ID에는 전체 모듈 트리, 데이터 해시, 비용·지연 시나리오, 인터페이스 버전이 들어간다. 기존 BA2 셀 ID는 `legacy_id`로 연결한다. 실패·자료 부족·미검증 셀도 이미 등록했다면 분모에 각 1회 포함한다. RM0 스모크는 이 규칙을 합성 자료로 검증했다.
