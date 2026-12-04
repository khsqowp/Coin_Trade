# 미국 ETF 사전등록 템플릿

초안 분모 +0. 고정 또는 고정 전 독립 반려 시 설정 ID마다 1회 산입한다. 고정 후 반려·실패·미판정·장부 편입은 같은 ID를 다시 가산하지 않는다. 공용 작업 N의 근거 시각과 역사 중복 대사 범위를 기록한다.

## 검토에서 반복된 결함

| 유형 | 근거 | 초안에 고정할 사항 |
|---|---|---|
| 정보 시각과 거래일 | 01a2409a, ONID V3, CAL, XSRANK, VOLSTATE 코드 반려 | 종가 신호에서 다음 시가 주문까지 정보 시각을 구분한다. 당일 시가는 주문 선택에 쓰지 않는다. 실제 달력은 체결에만 쓰며 예정일 신호는 당시 공표 근거가 필요하다. |
| 입력 적격성과 회계 | FAST V3, XSRANK, XTREND V4/V5 | 입력 해시·행·날짜·버전·종목별 범위·배당/분할 QA와 실패 결과를 고정한다. 가상 청산과 실제 완료 거래를 분리한다. Wilson과 손익분기 승률은 같은 표본을 쓴다. |
| SIG_SKIP 및 경계 | PAIRMR/ONID V3, VOLSTATE | 결측 시 주문·대기·확정 청산 우선순위, 중복 없는 결측 분자·분모, 워밍업·최종일·스트레스 경계를 명시한다. |
| 귀무의 동일 조건 | PAIRMR V3, VOLSTATE, 01a2409a/9c | PRNG 및 순회 순서, 공동 이동 단위, 겹침·기간·노출, 항등·중복·무효 차감 및 상한을 명시한다. 순환 절단 뒤 실현 거래 수·비용 부과 횟수를 다시 검증한다. |
| 선별과 통계 | 01a2409a/9c, XSRANK, XTREND V4/V5 | 기본 경로 미판정, 개별 지표 미판정, 귀무 미판정과 유효한 관문 탈락을 분리한다. 숫자 격자·순서·동률·평탄도·독립성·비교 기간을 고정한다. |
| 분모와 증거 수준 | 01a2409a, XSRANK, VOLSTATE, XTREND V5 | 설정 수와 반려·고정·장부 편입을 대사한다. 미사용 여부는 검색 결과의 범위에 한정한다. |

## 작성 순서

1. 중복 점검을 상단에 적고 경제 메커니즘·반증 조건·고정 바구니를 적는다. 입력·기간·승인 근거·기업행동·벤치마크를 게시한다.
2. 신호 산식과 첫 유효일, 결측, 주문 우선순위, 원시 체결과 성과 환산, 기간별 회계와 독립된 2배 비용·1봉 지연을 적는다.
3. 귀무 구성, 시도 순서, 동일 결과 정의, 중복·무효 및 실현 보존 검사, 95백분위, 공동 종속성 처리, 실험적 꼬리 순위 해석을 적는다.
4. 모든 설정 ID, 내부/가장자리, 판정 순서, 보고 지표, SPY 비교·80% 노출, 집중도·상관, 2018 부분·2022 미판정 및 TRAIN_ONLY_NOT_G를 적는다.
5. 아래 계약의 빈 문자열·빈 격자를 실제 명세로 교체한다. 정책 값 변경은 검사기 계약 변경이 필요하다. 이 버전은 결측이나 평가 청산 실패 시 경로를 무효화하는 무이연 모형이다. 정적 PASS 뒤 독립 사전검토에서 본문·계약·가정과 구현 가능성을 비교한다. 정적 검사는 자유서술 전체의 의미를 증명할 수 없다.

```prereg-json
{
  "FILL": {
    "signal": "close_t",
    "fill": "open_t+1",
    "open_use": "price_only",
    "accounting_only": true,
    "delay_fill": "open_t+2"
  },
  "SIG_SKIP": {
    "missing": "invalidate_all",
    "pending": "discard_path",
    "mandatory_exit": "discard_path",
    "warmup": "exclude"
  },
  "NULL_VALID": {
    "rng": "random.Random",
    "duplicates": "reject",
    "identity": "reject",
    "invalid": "reject_and_count_attempt",
    "shortfall": "unscored",
    "statistic": "net_total_return",
    "percentile": "linear_p95_strict"
  },
  "NULL_MATCH": {
    "scope": "realized_after_execution",
    "completed": "exact_by_asset",
    "charged_legs": "exact_by_asset",
    "holding_days": "exact_by_asset",
    "max_positions": "exact",
    "boundary": "reject_mismatch"
  },
  "WINNER": {
    "base_unscored": "no_family_winner",
    "metric_unscored": "fail_winner_gate_only",
    "null_unscored": "fail_winner_gate_only",
    "rank": "net_total_return_then_id",
    "order": "rank_then_gate_no_fallback",
    "edge": "reject",
    "neighbor_unscored": "fail_neighbor"
  },
  "SAMPLE": {
    "end_fail": "invalidate_path",
    "trade_sample": "completed_only",
    "wilson_sample": "same_as_break_even",
    "period": "daily_nav_chain"
  },
  "COUNT": {
    "draft": 0,
    "rejected": "all_settings",
    "frozen": "all_settings",
    "runtime_unscored": "all_settings",
    "dedup": "family_setting_id"
  },
  "INPUT": {
    "cutoff": "2018-10-26",
    "calendar": "XNYS 4.13.4",
    "schedule": "none_or_as_published",
    "failure": "invalidate_all",
    "universe_claim": "train_only_not_g"
  },
  "mechanism": "",
  "overlap": "",
  "signal_formula": "",
  "calendar_evidence": "",
  "qa_evidence": "",
  "scoring": "",
  "null_construction": "",
  "cost_accounting": "",
  "grid": [],
  "settings": 0,
  "random_valid": 200,
  "random_cap": 400,
  "circular_valid": 1000,
  "circular_cap": 2000,
  "seed": 20261204,
  "entry_bp": 10,
  "exit_bp": 10,
  "min_exposure": 0.8
}
```

정수 점수에 엄격 부등호 `scale × score > threshold × divisor`를 쓰면, 같은 점수 산식 내에서 `integer_score_grid`에 설정별 `[ID, scale, divisor, threshold]`를 적는다. 이 검사는 같은 scale·divisor 조합에서 실제 최소 통과 정수가 중복되는지 비교한다. 산식의 실제 도달 가능 범위 및 비정수 점수의 구조적 동등성은 독립 검토에서 확인한다. SIG_SKIP은 가족 전체 미판정이고, 각 경로의 산술 실패는 별도 규칙으로 구분한다.
