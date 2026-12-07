# BA1 ↔ BA2 배치 백테스트 인터페이스 규약 (`BA_INTERFACE.md`)

- **버전:** `ba_interface/v1` (2026-12-07)
- **작성:** 레인 BA2 (AGY — 전략 패밀리 플러그인 · 유니버스 로더 · 검증 스위트)
- **대상 소비자:** 레인 BA1 (Codex — `ba1_` 그리드 확장 · 샤드 러너 · 집계기 · AWS 실행 가이드)
- **범위 및 절대 규칙:**
  - 데이터 루트는 `TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data` 하나뿐이며, 모든 경로는 `research_paths.require_trading_data_dir` 및 `require_within_trading_data`로 fail-closed 검증한다.
  - 홀드아웃 및 봉인 구간 열람 금지:
    - 코인 TRAIN 상한: `<= 2023-11-06` (상폐 통합 D1+C1 패널은 마지막 거래일 `2023-10-31` 종가 / `2023-11-01 00:00 UTC` 청산 행까지, 즉 `<= 2023-11-06` 엄격 준수)
    - 미국 ETF TRAIN 상한: `<= 2018-10-26`
    - 한국 주식 TRAIN 상한(참조 규약): `<= 2018-10-26` (`REPORT_KR1_20261206.md`, `PREREG_KR_BATCH3_20261202.md` 확인)
    - 봉인 구간: `>= 2026-06-01` (열람 0바이트)
  - 동결 하네스(`hx_coin.py`, `hx_us.py`, `plugins_*.py`, `lane_t_us_etf.py`, `i_crypto_lane_s.py`, `i_crypto_lane_p_r2.py`)는 **import 전용**이며 원본을 수정하지 않는다.
  - BA2는 `ba1_*` 파일을 수정하지 않고, BA1은 `ba2_*` 파일을 수정하지 않는다.

---

## 1. 플러그인 인터페이스 (`BatchPluginSpec`)

BA2의 `ba2_registry.py`가 모든 플러그인을 단일 레지스트리로 노출하며, BA1은 아래 함수를 import해 플러그인과 선언형 파라미터 축을 읽는다.

```python
from ba2_registry import (
    INTERFACE_VERSION,        # "ba_interface/v1"
    BatchPluginSpec,
    list_plugins,             # (market: str | None = None) -> tuple[BatchPluginSpec, ...]
    get_plugin,               # (name: str) -> BatchPluginSpec
    expand_plugin_grid,       # (plugin_or_name, *, universe_modes=None, cost_mults=(1.0, 2.0), lags=(1, 2), ...) -> list[CellSpec]
    compute_cell_id,          # (cell_payload: dict) -> str  (16-hex SHA-256)
    export_catalog_dict,      # () -> dict  (YAML/JSON 선언형 스키마 직렬화)
)
```

### 1-1. `BatchPluginSpec` 필드 규약

| 필드 | 타입 | 설명 |
|---|---|---|
| `name` | `str` | 전역 유일 플러그인 이름 (예: `ba2_coin_funding_carry`, `ba2_us_trend_regime`) |
| `family_id` | `str` | 짧은 패밀리 코드 (예: `BA2C01`..`BA2C08`, `BA2U01`..`BA2U04`) |
| `category` | `str` | 전략 카테고리 (`funding_carry`, `momentum`, `short_reversal`, `volatility`, `volume`, `basis`, `xs_rank`, `time_seasonality`, `us_trend_regime`, `us_vol_scaling`, `us_cross_asset_mom`, `us_credit_corr_macro`) |
| `market` | `Literal["coin", "us_etf"]` | 대상 시장 |
| `supported_universe_modes` | `tuple[str, ...]` | 코인: `("survivor_only", "with_delisted")`, 미국 ETF: `("survivor_only",)` |
| `axes` | `dict[str, tuple[Any, ...]]` | **선언형 파라미터 축** (키 정렬 순서 보존, JSON/YAML 직렬화 가능 원시값 `int|float|str|bool`) |
| `default_params` | `dict[str, Any]` | 스모크/단위/인과성/돌연변이 테스트용 중앙 대표 파라미터 1세트 |
| `warmup` | `int` | 최소 워밍업 일수(세션 수) |
| `step_fn` | `Callable[[dict[str, Any]], int]` | 파라미터 -> 리밸런싱 간격(일/세션, `>= 1`) |
| `long_only` | `bool` | `True`이면 `w >= 0` 및 `sum(w) <= 1`; `False`이면 `sum(|w|) <= 1` |
| `required_fields` | `tuple[str, ...]` | 패널에서 필수로 요구하는 배열 이름 (예: `("closes", "funding", "qvol_eff")` 또는 `("closes", "spot_closes")`) |
| `weights_fn` | `Callable[[PanelView, np.ndarray, dict[str, Any]], np.ndarray]` | 순수·결정적·인과적 비중 계산 함수. 반환 shape `(len(days), N)`, `float64`, finite. |
| `description` | `str` | 전략 메커니즘 요약 |

### 1-2. `weights_fn` 호출 규약 (인과성 · 결정성 · 제약)

1. **엄격한 인과성:** `days`의 각 인덱스 `d`에 대한 출력 행 `weights[k]`는 **오직 `0..d` 행(완성 일봉/세션 종가 및 `dates[d]`까지 관측된 값)만** 사용할 수 있다.
   - `d+1` 이후 행을 변조하거나(`perturbation`), 패널을 `0..d`로 절단해 재계산(`prefix truncation`)해도 `weights[k]`가 `atol=1e-12, rtol=1e-12` 이내로 완전히 일치해야 한다.
2. **유효성/PIT 마스크 준수:**
   - 코인 `CoinUniversePanel`에는 `eligible: np.ndarray` `(T, N) bool`이 포함된다 (`tradable[:-1] & pit_liquidity_mask & ~delisted_or_retired`). 플러그인은 `eligible[d]`가 `False`인 종목에 **0.0 비중**을 부여해야 한다.
3. **비중 한도:**
   - 모든 값은 유한(`np.isfinite`), `NaN`/`Inf` 금지.
   - `long_only=True`: `w >= -1e-12` 및 `sum(w) <= 1.0 + 1e-9` (US ETF는 현금 대체 `IEF` 또는 무위험 0 비중 포함 `sum(w) == 1.0`).
   - `long_only=False`: `sum(|w|) <= 1.0 + 1e-9`.
4. **결정성:** 동점(tie) 정렬은 반드시 심볼 인덱스 오름차순 `(score, col_idx)` 또는 안정 정렬(`kind="stable"`)을 사용한다. 전역 난수나 프로세스 상태에 의존하지 않는다.

---

## 2. 결정적 셀 명세 및 셀 ID (`CellSpec`)

BA1의 YAML/JSON 그리드 생성기와 BA2의 테스트가 **동일한 `cell_id`**를 산출하도록 정규 직렬화 규약을 고정한다.

```python
canonical_payload = {
    "interface_version": "ba_interface/v1",
    "market": market,                      # "coin" | "us_etf"
    "plugin": plugin_name,                 # e.g. "ba2_coin_funding_carry"
    "universe_mode": universe_mode,        # "survivor_only" | "with_delisted"
    "params": {k: params[k] for k in sorted(params)},
    "cost_mult": float(cost_mult),         # 1.0 or 2.0
    "lag": int(lag),                       # 1 (next open) or 2 (+1 bar delay)
    "min_qvol_usd": float(min_qvol_usd),   # PIT liquidity filter threshold (0.0 for US ETF)
    "delist_haircut": float(delist_haircut), # forced liquidation haircut (e.g. 0.0 or 0.30)
}
raw = json.dumps(canonical_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
cell_id = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
```

- **짝 대조 키 (`pair_key`):** `canonical_payload`에서 `universe_mode`만 제외한 동일 해시 앞 16자. BA1 집계기는 같은 `pair_key`를 가진 `survivor_only`와 `with_delisted` 결과를 짝지어 생존편향 격차를 계산한다.

---

## 3. 유니버스 로더 인터페이스 (`ba2_loaders.py`)

```python
from ba2_loaders import (
    COIN_TRAIN_CUTOFF,          # "2023-11-06"
    COIN_PANEL_LAST_CLOSE,      # "2023-10-31"
    US_TRAIN_CUTOFF,            # "2018-10-26"
    KR_TRAIN_CUTOFF,            # "2018-10-26"
    SEALED_START,               # "2026-06-01"
    CoinUniversePanel,
    UsEtfUniversePanel,
    compute_pit_liquidity_mask, # (qvol_eff, tradable, min_qvol_usd, window=21, min_obs_7d=6) -> np.ndarray[bool]
    load_coin_universe,         # (mode="with_delisted", *, min_qvol_usd=1_000_000.0, ...) -> CoinUniversePanel
    load_us_etf_universe,       # (mode="survivor_only") -> UsEtfUniversePanel
    slice_panel_prefix,         # (panel, end_day_inclusive: int) -> panel  (인과성 절단 테스트용)
)
```

### 3-1. 코인 유니버스 모드 규약

| `universe_mode` | 포함 종목 | 기간 | 출처 / 무결성 | G 후보 적격성 |
|---|---|---|---|---|
| `survivor_only` | 로컬 Binance UM 생존 35종 | `2020-11-01 ~ 2023-10-31` 완성일봉 + `2023-11-01` 청산 행 (`T=1095`) | `d1_daily_panels_20261206.npz` 생존 15종 + `c1_oos` 생존 20종 (`CR2_panel` 동일 정렬) | **절대 불가 (`TRAIN_ONLY_NOT_G`, 탐색 전용)** |
| `with_delisted` | 로컬 UM 생존 35종 + 상폐 코호트 19종(구간 활성 18종) = 54종 | `2020-11-01 ~ 2023-10-31` 완성일봉 + `2023-11-01` 청산 행 (`T=1095`) | 위 35종 + `trading_data/external/crypto/binance_delisted/MANIFEST.csv` 검증 완료 D1 상폐 패널 | **대조 패널** (전체 거래소 전수 미입증이므로 여전히 `TRAIN_ONLY_NOT_G`) |

- **동일 캘린더 보장:** 두 모드는 **정확히 동일한 날짜 축(`2020-11-01 .. 2023-11-01`, `T=1095`)**과 동일한 PIT 유동성 필터·체결 엔진을 쓰므로 `survivor_only` vs `with_delisted` 짝 비교가 완벽한 동일 조건 대조가 된다.
- **현물(Spot) 베이시스 정렬:** `d1_daily_panels_20261206.npz` 현물 64종 + `c1_oos` 현물 25종(모두 `<= 2023-10-31`)을 UM 심볼 축에 정렬한 `spot_closes (T, N)`를 제공한다(54종 중 44종 커버, 미보유 시 `NaN`).
- **PIT 유동성 필터 (`compute_pit_liquidity_mask`):**
  - 일 `d`의 적격 여부는 오직 `0..d`의 거래대금(`qvol_eff`)만 사용한다:
    1. `tradable[d, i] == True` AND `closes[d, i] > 0` AND `qvol_eff[d, i] > 0`
    2. `rolling_median(qvol_eff[max(0, d-window+1):d+1], min_periods=min_obs_7d) >= min_qvol_usd` (단, `min_qvol_usd == 0`이면 양수 거래대금 조건만)
    3. 최근 7일 중 유효 거래일 수 `>= min_obs_7d` (기본 6일)
    4. 과거 상폐 완료 종목(`delist_day is not None and d >= delist_day`)은 `False`

### 3-2. 미국 ETF 유니버스 모드 규약

- `hx_us.load_panel()`(동결 `lane_t_us_etf.py` 기반, 승인 11종 ETF `DIA, EEM, EFA, GLD, IEF, IWM, LQD, MDY, QQQ, SPY, TLT`, `2004-11-18 ~ 2018-10-26`, 3,510세션)을 읽기 전용으로 래핑한다.
- 미국 ETF에는 로컬 상폐 ETF 패널이 없으므로 `universe_mode="survivor_only"`만 지원하며, `delisted_panel_available=False`, `scope_label="TRAIN_ONLY_NOT_G"`, `g_eligible=False`를 메타데이터에 명시한다.

---

## 4. 평가 결과 · 짝 대조 · `SURVIVORSHIP_FLAG` 규약 (`ba2_eval.py`)

### 4-1. 단일 셀 결과 레코드 (JSONL / Parquet 행 스키마)

BA1 샤드 러너가 JSONL/Parquet에 저장하고 BA1/BA2 집계기가 읽는 공통 행 스키마:

```json
{
  "interface_version": "ba_interface/v1",
  "cell_id": "a1b2c3d4e5f60718",
  "pair_key": "9988776655443322",
  "market": "coin",
  "plugin": "ba2_coin_funding_carry",
  "family_id": "BA2C01",
  "category": "funding_carry",
  "universe_mode": "with_delisted",
  "scope_label": "TRAIN_ONLY_NOT_G",
  "g_eligible": false,
  "params": {"lb": 7, "k": 4},
  "cost_mult": 1.0,
  "fee_bps": 6.0,
  "lag": 1,
  "min_qvol_usd": 1000000.0,
  "delist_haircut": 0.0,
  "status": "OK",
  "metrics": {
    "net_return": 0.1234,
    "cagr": 0.0412,
    "sharpe": 0.85,
    "mdd": 0.182,
    "calmar": 0.226,
    "trades": 120,
    "profit_factor": 1.25,
    "ev_bp": 45.2,
    "annual_turnover": 8.4,
    "active_frac": 0.92,
    "forced_delist_exits": 3,
    "max_year_log_share": 0.54,
    "bear_2018_rel": null,
    "bear_2022_rel": 0.41
  },
  "benchmarks": {
    "static_ew_net": 0.35,
    "static_ew_sharpe": 0.62,
    "btc_or_spy_net": 0.88,
    "beats_static_benchmark": false
  },
  "oos_checks": {
    "time_first_half_sharpe": 0.70,
    "time_second_half_sharpe": 0.95,
    "time_oos_pass": true,
    "symbol_half_a_sharpe": 0.80,
    "symbol_half_b_sharpe": 0.75,
    "symbol_oos_pass": true
  },
  "null_stats": {
    "n_shifts": 1000,
    "emp_p_net": 0.12,
    "emp_p_sharpe": 0.09,
    "null_sharpe_mean": 0.15,
    "null_sharpe_p95": 0.98,
    "z_sharpe": 1.42
  },
  "counts_in_denominator": true
}
```

### 4-2. 짝 대조 및 `SURVIVORSHIP_FLAG` 판정 기준

동일 `pair_key`의 `survivor_only` 결과 `S`와 `with_delisted` 결과 `D`를 비교한다:

- `delta_net_return = S.net_return - D.net_return`
- `delta_sharpe = S.sharpe - D.sharpe`
- `delta_mdd = D.mdd - S.mdd` (상폐 포함 시 낙폭 악화량)
- `SURVIVORSHIP_FLAG = True` 조건 (하나라도 충족 시 플래그 부여):
  1. `abs(delta_net_return) >= 0.05` (누적 순수익 5%p 이상 괴리)
  2. `abs(delta_sharpe) >= 0.15` (연율 샤프 0.15 이상 괴리)
  3. `abs(delta_mdd) >= 0.05` (최대낙폭 5%p 이상 괴리)
  4. `D.forced_delist_exits > 0` 이면서 `D.net_return < S.net_return - 0.02`
- **강제 표기 규칙:**
  - `survivor_only` 셀은 성과와 무관하게 항상 `g_eligible = False`, `scope_label = "TRAIN_ONLY_NOT_G"`, `survivorship_warning = "SURVIVOR_ONLY_EXPLORATORY_ONLY"`를 부여한다.
  - 배치 산출물 루트 JSON은 항상 `cells_counted_in_denominator`에 **실행한 모든 셀(생존 전용 + 상폐 포함 + 스트레스/실패 포함)의 합계**를 계상한다.

### 4-3. 후처리 통계 인터페이스 (Bonferroni · Holm · DSR · Circular-Shift Null)

```python
from ba2_eval import (
    circular_shift_null_coin,   # (panel, days, weights, *, fee, lag, n_shifts=1000, seed=20261207, haircut=0.0) -> dict
    circular_shift_null_us,     # (panel, days, weights, *, fee, lag, n_shifts=1000, seed=20261207) -> dict
    bonferroni_adjust,          # (p_values: Sequence[float], n_total: int) -> list[float]
    holm_adjust,                # (p_values: Sequence[float], n_total: int) -> list[float]
    deflated_sharpe_ratio,      # (sharpe_ann, n_obs, skew, ex_kurt, n_trials, ann_factor) -> dict
    compare_survivorship_pair,  # (surv_res: dict, delist_res: dict, thresholds=...) -> dict
)
```

---

## 5. BA1 ↔ BA2 협업 체크리스트

1. BA1은 `ba2_registry.export_catalog_dict()` 또는 `ba2_registry.list_plugins()`로 플러그인 목록·선언형 파라미터 축을 읽어 YAML/JSON 그리드를 확장한다.
2. BA1은 각 샤드(`shard i/N`)에서 `ba2_loaders.load_coin_universe(mode, min_qvol_usd=...)` / `load_us_etf_universe()`를 1회 로드한 뒤, 할당된 셀만 `ba2_eval.evaluate_cell(...)`로 실행하고 JSONL/Parquet 부분 파일로 멱등 기록한다.
3. BA1 집계기는 모든 부분 파일을 병합해 `cells_counted_in_denominator`를 합산하고, `pair_key`별 `compare_survivorship_pair`로 `SURVIVORSHIP_FLAG`를 산출하며, 전체 분모 `N`에 대해 `bonferroni_adjust`, `holm_adjust`, `deflated_sharpe_ratio`를 계산한다.
4. 모든 플러그인과 로더는 배치 실행 전에 BA2 검증 스위트(`ba2_test_causality.py`, `ba2_test_survivorship_pit.py`, `ba2_test_mutation_determinism.py`) 100% 통과를 전제로 한다.
