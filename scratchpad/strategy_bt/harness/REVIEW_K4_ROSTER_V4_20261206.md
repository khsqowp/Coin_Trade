# RV4 독립 적대 검토 · K4 코인 로스터 v4 (funding-2d 단독) · 2026-12-06

**최종 판정: `REJECT`. BLOCKER 4건 · MAJOR 4건 · MINOR 4건.**
검토 기준본은 K4 커밋 `189f17c`(`DRAFT_UNFROZEN · TRAIN_ONLY_NOT_G`, 확정 G `0`건)이다.

- **핵심 결론:** K4의 접근 통제·Ed25519 서명·1회 소비·달력 분할(`K4_access.py`)은 RV2(v3)의 보안 지적을 크게 개선했고, 합성 변조 11종과 4프로세스 동시 소비 경쟁을 모두 막았으며, TRAIN(`<=2023-10-31`) 독립 재계산도 `K4_train_20261206.json`과 `6.35e-14` 이내로 일치했다. 그러나 **(1) 실제 홀드아웃 엔진(`K3_eval.simulate`·`K4_eval.evaluate`)의 3일 무거래 상폐 규칙이 실제 바이낸스 UM 영구 상폐 및 단기 결손에서 `K4-01`과 `equal_weight` 기준선 자체를 구조적으로 붕괴시키고**, **(2) `K4_test.py`의 5종 돌연변이 검증이 실제 홀드아웃 엔진을 전혀 타격하지 못해 홀드아웃 결함 10건 중 8건을 놓치며**, **(3) 후보 `funding-2d` 자체가 이미 TRAIN에서 시간/종목 시장 반분(`0/18`)·초기 UM 순환이동(`p=0.518`)·2021년 집중(`75.61% > 70%`)·누적 다중검정 보정(`0/18`)·위상 민감도(`−86.65%p`)·거래 PF(`1.16 < 1.30`)에 실패**했으므로 현재 상태로 동결·1회성 홀드아웃 소비를 **기각(`REJECT`)**한다.
- **비-G 탐색용 예외 시에도 선결 조건:** 사용자가 G 승격 요건과 TRAIN 반분을 명시적으로 면제하고 비-G 확인용으로만 홀드아웃을 소비하려 하더라도, 코드·사전등록 차단 사유(`B1`, `B3`, `B4`, `M1`~`M4`)를 수정·재검토하기 전에는 동결 불가다.

## 실행 산출물 · 셀 수 · 6개 항목 요약

| 항목 | 결과 | 근거 / 비고 |
|---|---|---|
| 실행 감사 JSON | `trading_data/RV4_audit_20261206.json` | SHA-256 `37d9c99605a0fb7e5f17911f716102337031f7b758a12b13e82ee9c9f2a64f46` |
| 감사 스크립트 | [RV4_audit.py](RV4_audit.py) | K4/K3/CR2/CR3 수정 `0`파일(읽기 전용) |
| 신규 전략 셀(분모) | **`cells_counted_in_denominator = 0`** | 감사 전용, 전략 탐색·튜닝 `0`건 |
| 데이터 경계 준수 | **홀드아웃·봉인 열람 `0`바이트 / 지출 `0`원** | 코인 TRAIN `<=2023-11-06`(실측 `<=2023-10-31`), 미국·한국 TRAIN 규약 `<=2018-10-26`([운영 매뉴얼](../../../docs/OPERATING_MANUAL.md), [PREREG_KR_BATCH2](../orderblock_loop/PREREG_KR_BATCH2_20261130.md), 주식 미사용) |
| (1) 원시 읽기 전 홀드아웃 경계 | **대체로 양호 · `M2` 잔존** | 환경변수 5종·`read_flat` 13종(글롭·`..`·심볼릭/하드링크·FIFO)·매니페스트 6종(`2026-06`, 미분할 `2023-11`)·`decode` 날짜 밀수입/피클 전부 차단. 단 `run_holdout()` 직접 호출 시 `-IB` 미검사 및 `import K4_eval` TOCTOU 잔존 |
| (2) Ed25519·1회 소비·동결 해시 변조 | **실측 통과 (11/11 + 4프로세스 경쟁)** | 합성 샌드박스 실서명 End-to-End 통과, 승인·서명·키·동결공백·코드·프리레그·매니페스트·파티션·만료·재사용·4프로세스 동시 소비(1성공/3차단) 전부 차단 |
| (3) 상폐 PIT 규칙·선행편향 | **순수 인과성 통과 · `B1` 치명 결함** | `cutoff=300` 이후 전 필드 교란 시 신호·베타·NAV·체제 접두부 오차 `0.0`. 그러나 3일 무거래 영구 제외 규칙이 실제 영구 상폐 시 `K4-01` 및 `equal_weight`를 영구 미체결(`unresolved`)로 오염시키고 3일 데이터 결손을 상폐로 오인 |
| (4) 펀딩·수수료·1봉 지연 독립 재계산 | **TRAIN `6.35e-14` 일치 · 엔진 이원화(`M3`)** | 완전 별도 코드(이분법 사이징)로 `K4_train_20261206.json` 7시나리오 최대오차 `6.35e-14`, 손익분해 최대오차 `1.11e-15`. 그러나 실제 홀드아웃 엔진(`K3_eval.simulate`)은 TRAIN 패널에서 `−49.16%p` 괴리 및 `unresolved=True` 발생 |
| (5) 돌연변이 테스트 결함 검출 | **실패 (`B3`: 실제 홀드아웃 2/10만 검출)** | `K4_test.py` 14/14 통과이나, 5종 돌연변이가 `CR3_account.trace`(TRAIN 전용)만 변조. 실제 홀드아웃(`K4_eval`/`K3_eval`)에 10종 결함 주입 시 **8종 미검출** |
| (6) 프리레그 사후 선택 자유도 | **실패 (`B2`, `M1`)** | 체제 예측 `weak`와 `PASS` 분리, `PASS`의 G 승격 의미 미정의, 벤치마크 `unresolved`→`FAIL` 비대칭, `−86.65%p` 위상 민감도 누락, TRAIN 반분·집중·다중검정 실패 미해소 |

검토 대상 파일 SHA-256 앞 12자: `PREREG_COIN_ROSTER_V4_20261206.md` `fffeb4a320dd`, `K4_runner.py` `f41f01fcc93e`, `K4_eval.py` `bd3a6af4b090`, `K4_access.py` `049f9bde515f`, `K4_test.py` `57c1fd938da7`, `K3_eval.py` `e6563e39c6a5`, `K3_access.py` `2d9b1012c6eb`, `coin_roster_v4_runner.py` `de0f6aeacc4f`, `trading_data/K4_train_20261206.json` `ce52a116a092`.

---

## BLOCKER (동결 불가 사유 4건)

1. **B1 · 3일 무거래 PIT 상폐 규칙이 실제 바이낸스 UM 영구 상폐 및 단기 결손에서 `K4-01`과 `equal_weight`를 구조적으로 붕괴시킨다.**
   - **영구 상폐 교착 및 기준선 오염:** 실제 바이낸스 UM 계약은 상폐 시 거래가 영구 종료되므로, 3일 연속 무거래 뒤(`retired[day-1]=True`)에는 이후 어떤 날짜에도 `open_ok[day]=True`가 돌아오지 않는다([K3_eval.py](K3_eval.py#L70-L81), [K3_eval.py](K3_eval.py#L107-L112)). 그 결과 상폐 직전 보유분은 최대 2.5년간 `qty != 0` 상태로 동결되다가 종료일 `2026-05-31`에 `unavailable`로 일괄 −30%/+30% 처리되고 `unresolved=True`가 된다([K3_eval.py](K3_eval.py#L146-L153)).
   - **실측 반증 1 (합성 `POISON_CHECK`):** `ALT00USDT`가 `2024-06-16`에 영구 상폐되고 `K4-01`이 **해당 코인을 단 한 번도 보유하지 않았으며**(`k4_any_unresolved=False`), `K4-01`이 `equal_weight`를 압도(`+124.18% / Sh 85.88` 대 `+3.55% / Sh 1.04`)하는 합성 패널에서도, 모든 적격 알트를 보유하는 `equal_weight`가 `ALT00USDT`를 안고 상폐되면서 `benchmark.bad[0]=True`가 발생해 **`market_base`, `market_cost2x`, `market_delay`, `time_market`, `symbol_market` 5개 관문이 전부 `False`가 되고 `K4-01` 판정이 `NOT_EVALUABLE`조차 아닌 `FAIL`로 떨어진다**([K4_eval.py](K4_eval.py#L136-L150)).
   - **실측 반증 2 (연도 손익 왜곡):** `2024-06-16` 영구 상폐된 50% 롱 포지션의 손실이 `2024년 0.00%`, `2025년 0.00%`로 숨겨진 뒤 `2026-05-31` 하루에 `−15.00%`로 몰려 기록됐다(`RV4_audit_20261206.json:item3.delist_loss_dumped_on_2026_05_31`). 또한 동결된 포지션이 `equity`에 남은 채 `good` 종목에 총비중 100%를 새로 배정해 총노출이 100%를 초과하고 달러·베타 중립이 깨진다([K3_eval.py](K3_eval.py#L114-L124)).
   - **실측 반증 3 (실제 TRAIN 54종 패널 대입):** 실제 TRAIN 54종 패널(`2020-11-01~2023-10-31`)에 K4의 실제 홀드아웃 엔진(`K3_eval.retirement`+`K4_eval.signals`+`K3_eval.simulate`)을 적용한 결과, **(가) 실제 상폐 14종(`1000BTTC, AKRO, ANC, BTS, BTT, BZRX, COCOS, DODO, DOTECO, FTT, HNT, KEEP, SC, SRM`)이 끝까지 미청산으로 남아 `K4-01`과 `equal_weight` 모두 `unresolved=True`(`bad=True`)**가 됐고, **(나) 2022년 2월 26~28일 3일간 로컬 1분봉 결손이 있던 정상 상장 대형 코인 7종(`SOL, XRP, LTC, NEAR, FIL, HBAR, TRX`)이 영구 상폐 처리**되면서 `K4-01` 기본 수익이 `+246.36% (Sh 1.71)`에서 `+197.20% (Sh 1.43)`으로 **`−49.16%p` 급락**했다(`RV4_audit_20261206.json:item4.k3_holdout_engine_on_real_train_panel`).
   - **수정 조건:** 거래소 공식 상폐 공지·거래중지 시각·공식 정산가(또는 공지 기반 PIT 청산 + 미확인 시 상폐 시점 즉시 스트레스 처리)를 데이터 결손(3일 공백)과 분리하고, 벤치마크와 전략의 상폐·결손 미채점 처리를 일관되게 재설계해야 한다.

2. **B2 · `funding-2d` 후보 자체가 R7 필수 기준과 K4 자신의 TRAIN 사전 자격 관문을 통과하지 못했다.**
   - 선행 감사([REPORT_CR4](REPORT_CR4_20261206.md), [REPORT_IR1](REPORT_IR1_20261206.md), [REPORT_K4](REPORT_K4_20261206.md))가 이미 확인한 TRAIN 결격 사유가 해소되지 않았다:
     - **시간·종목 반분 동시 시장 초과 실패:** CR4에서 시간 양반분 시장 초과 **`0/18`**(전반 시장 `+873.98%` 대 전략 `+150.32%`), 종목 양반분 시장 초과 **`0/18`**(전반 시장 `+368.42%` 대 `+195.20%`).
     - **초기 실제 UM 표본외 실패:** 2020년 1~10월 CR4 `+8.76% / Sh 0.53`, **순환이동 `p=0.5180`**, 무작위 `p=0.1493`으로 무작위 잡음과 구분 불가.
     - **단일 연도 집중 초과:** 2021년이 전체 로그수익의 **`75.61%`**(양의 연도 합 기준 약 `74%`)로, K4가 스스로 정한 **`70%` 상한을 TRAIN에서 이미 위반**.
     - **누적 다중검정 보정 전면 탈락:** CR2·CR3·CR4 최소 누적 `243`셀 기준 보정 통과 **`0/18`**(블록 `p=0.0135` > `0.05/243=0.000206`; 프로젝트 전체 `N>6,800` 기준 더 미달).
     - **격일 위상 민감도:** 시작일을 하루만 밀어도 TRAIN 순수익이 `+249.48% (Sh 1.75)`에서 `+162.83% (Sh 1.10)`으로 **`−86.65%p` 급락**.
     - **G 기준 미충족:** 공유 계열 거래 PF **`1.16`**(G 기준 `1.30` 미달), 2018년 UM 실측 부재, CR4 슬리피지 `10bp`에서 `+184.93%`로 동일가중(`+186.21%`) 하회.
   - 코드 결함을 고치더라도 위 TRAIN 반증은 사라지지 않는다. 1회성 홀드아웃 자원을 TRAIN에서 이미 다수 핵심 관문을 탈락한 후보에 소비할 정당성이 없다.

3. **B3 · 돌연변이 테스트(5/5)가 실제 홀드아웃 엔진을 전혀 검증하지 못하며, 실제 홀드아웃 결함 10종 중 8종을 놓친다.**
   - `K4_runner.train_replay()`는 `CR3_account.trace()`와 `CR2_run.observed()`만 호출하며, 실제 홀드아웃에 실행되는 `K4_eval.py`·`K3_eval.py`는 단 한 줄도 호출하지 않는다([K4_runner.py](K4_runner.py#L21-L68)).
   - 따라서 `K4_test.py`의 `test_five_accounting_mutations`는 `CR3_account.trace`만 변조할 뿐([K4_test.py](K4_test.py#L272-L298)), 실제 홀드아웃 엔진(`K4_eval`/`K3_eval`)의 회계·게이트 결함을 검증하지 않는다.
   - 메모리 주입으로 **실제 홀드아웃 코드에 결함 10종을 하나씩 넣고 `K4_test.py` 전체(14개)를 재실행한 결과, 8종에서 `14/14 PASS`로 완전 미검출**됐다(아래 §독립 돌연변이 감사 표 참조): 포지션 방향 반전, 펀딩 부호 반전, 수수료·숏추가비 0, `evaluate()` 상폐 30% 할인 제거, 연도 70% 집중 관문 무력화, 순환/무작위 귀무 `p=0.001` 조작, 블록 부트스트랩 `p=0.0001` 조작, 그리고 K4의 핵심 변경점인 "순위 계산 전 상폐 제외"를 K3 방식으로 되돌린 변조까지 전부 통과했다.
   - 또한 `K4_test.py:146-173`은 `OWNER_PUBLIC_KEY_PEM`, `verify_signature`, `read_flat`, `frozen_document`, `create_record` 5개를 동시에 모킹해 실제 서명·실파일 기반 통합 홀드아웃 테스트를 한 번도 수행하지 않았다.

4. **B4 · 신뢰 앵커 미등록, 미동결 초안, 거래소 전수 PIT 패널 및 공식 정산 계보 부재.**
   - `K4_access.OWNER_PUBLIC_KEY_PEM = b""`([K4_access.py](K4_access.py#L21))이며 `PREREG_COIN_ROSTER_V4_20261206.md`는 `DRAFT_UNFROZEN` 상태다([PREREG](PREREG_COIN_ROSTER_V4_20261206.md#L3)).
   - 실제 홀드아웃 디렉터리 `trading_data/K4_coin_roster_v4/`와 34개 물리 분리 파티션·`K4_panel_pit_evidence.json`은 미생성 상태이며, 2023-11~2026-05 전수 상장/상폐 계약 목록·공식 정산가·체결 가능 호가 근거의 생성·검증 계보가 아직 없다.

---

## MAJOR (중대 결함 4건)

1. **M1 · 사전등록 판정 기준에 사후 해석 자유도와 코드 불일치가 남는다.**
   - **체제 예측과 `PASS`의 분리:** [PREREG](PREREG_COIN_ROSTER_V4_20261206.md#L35)는 예측 불일치·표본 부족 시 "증거를 약함으로 기록"이라 적고, [K4_eval.py](K4_eval.py#L149-L150)는 `regimes["strength"]`를 `gates`에 넣지 않는다. 결국 `status="PASS"`이면서 `strength="weak"`인 결과를 통과로 볼지 보류로 볼지 사후 해석 여지가 남는다.
   - **`PASS`의 승격 효력과 분모 해석 모호성:** [PREREG](PREREG_COIN_ROSTER_V4_20261206.md#L20)는 블록 검정에 `p<=0.05/1`을 쓰고 [PREREG](PREREG_COIN_ROSTER_V4_20261206.md#L41)는 "과거 탐색의 보정 결과를 소급 변경하지 않는다", "관문 실패는 승격 보류 또는 폐기한다"고만 적는다. `PASS` 시 G 통과인지, 비-G 포워드 관찰 후보인지, 누적 `N>=243` 보정 및 G 요건(`PF>=1.3`, Wilson 하한, 2018 약세장, 용량)을 어떻게 처리할지 사전 고정돼 있지 않다.
   - **벤치마크·반분 `unresolved`의 `NOT_EVALUABLE` 누락:** [K4_eval.py](K4_eval.py#L149)는 `runs.values()`의 `unresolved`만 검사하고 `market`·`halves`의 `unresolved`는 무시하며 JSON에도 기록하지 않는다(B1과 결합해 데이터 결손을 `FAIL`로 오분류).
   - **위상 민감도·종목 반분 리밸런싱·슬리피지 관문 미비:** TRAIN에서 1일 위상 이동으로 `−86.65%p` 급변했으나 홀드아웃은 단일 위상(`2023-11-06`)만 평가한다. 종목 반분 `rebalance_count >= 24`는 전 구간 937일(~468회) 중 약 5%만 요구하며 실제 체결(`open_ok`)이 아닌 목표 비중 비영 여부만 센다([K4_eval.py](K4_eval.py#L118)). `cost3x`·`short`는 현금 대비만 보고 `equal_weight` 대비 비교가 없다.

2. **M2 · `K4_runner.py`·`K4_access.py`의 실행 격리 및 검증 순서에 잔여 TOCTOU 틈이 있다.**
   - `-IB`(격리 모드·바이트코드 금지·지정 `.venv/bin/python`) 검사가 `main()`에만 있고 `run_holdout()`에는 없어([K4_runner.py](K4_runner.py#L77-L108)), 파이썬 내부에서 `run_holdout()`를 직접 호출하면 `PYTHONPATH`·사전 `sys.modules` 주입을 막지 못한다.
   - `from K4_eval import evaluate, load_panel`이 `authorize_and_reserve(fd)`의 디스크 해시 검증 **뒤**에 실행돼([K4_runner.py](K4_runner.py#L82-L84)) 디스크 파일 교체 TOCTOU 창이 남고, 이미 로드된 모듈 메모리 변조를 감지하지 못한다.
   - `frozen_document()`가 `PREREG`와 `CODE` 파일을 `O_NOFOLLOW`·`require_within_repository` 없이 일반 `Path.read_bytes()`로 읽는다([K4_access.py](K4_access.py#L121-L128)).
   - `authorize_and_reserve()`가 `manifest_raw`의 동결 해시 일치 검증(183행) **전**에 `K4_panel_pit_evidence.json`(최대 4 MiB)을 먼저 읽는다([K4_access.py](K4_access.py#L178-L184); `RV4_audit`의 `tamper_manifest`에서 5파일 열람 후 거부 확인).
   - 소비 이후 예외 발생 시 이미 `K4_holdout_failed.json`이 존재하면 `create_record`가 `FileExistsError`를 내 원래 예외를 가린다([K4_runner.py](K4_runner.py#L90-L94)).

3. **M3 · `decode()`의 열 간 일관성 검증 누락 및 TRAIN–홀드아웃 시뮬레이터 회계 차이.**
   - `K3_eval.decode()`는 `qvol_eff == 0`인데 `open_ok == True`인 행과, `funding != 0`인데 `at_open == 0, intraday == 0`으로 정산이 통째로 0 채움된 패널을 그대로 통과시킨다([K3_eval.py](K3_eval.py#L40-L52); `RV4_audit` 실측 확인, RV2 M3 미해소).
   - 종료일(`2026-05-31`)이 3일째 무거래일인 경우(`retired[-2]=False, retired[-1]=True`) `close_ok[-1]=True`이면 `unavailable = ~close_ok[day] | retired[day-1]`이 `False`로 빠져 미채점 탐지를 놓친다([K3_eval.py](K3_eval.py#L147); `RV4_audit` 실측 확인).
   - 상폐·은퇴를 모두 끈 상태(`delist_day=None`, `retired=False`)에서 TRAIN 패널에 `K3_eval.simulate()`와 `CR3_account.trace()`를 직접 대조한 결과, 정상 거래 구간(`0~110`일)은 `8.88e-16`으로 일치했으나 첫 거래불가일(`day=111`, `2021-02-20`)부터 비거래 시가 평가 기준(`ffill(closes)[t-1]` 대 `mark_opens[t]`), `good` 전용 고정점 스케일링, `short_extra`의 `after_fees` 반영 여부 차이로 종료 전 최대 `0.009668`(숏 스트레스 `0.005824`)의 NAV 괴리가 발생했다. 종료 청산 시점도 TRAIN은 가상 추가일(`day=1095`), 홀드아웃은 `2026-05-31` 당일 종가 합산으로 다르다.

4. **M4 · `K4_eval`의 `K3_access` 날짜 상수 결합과 `nulls()` 경계 처리.**
   - `K4_eval.py`는 `K3_eval.load_panel`·`K3_eval.simulate`를 가져다 쓰며, 두 함수는 `K4_access`가 아닌 `K3_access`의 `WARMUP`, `START`, `END`를 참조한다([K3_eval.py](K3_eval.py#L11), [K4_eval.py](K4_eval.py#L10-L12)). 현재 값이 같고 `K3_access.py`가 `CODE`에 묶여 있으나 취약한 교차 의존이다.
   - `K4_eval.nulls()`에서 `width = len(score[0]) - first = 938`이므로 실제 전략이 절대 거래하지 않는 마지막 종가일(`2026-05-31`, index 1003)의 점수가 귀무 이동 경로에 유입된다([K4_eval.py](K4_eval.py#L64-L76)). 또한 고유 오프셋 937개에 복원 추출 63개를 덧붙여 1,000경로를 시뮬레이션한 뒤, PREREG가 "진단용"이라 부른 63개 복원 결과를 기록하지 않고 버린다([K4_eval.py](K4_eval.py#L67-L86)). 귀무 경로의 `bad`/`unresolved` 플래그도 무시돼 미체결·파산 경로가 자동으로 전략에 유리(`nav=0 < actual`)하게 처리된다.

---

## MINOR (경미 사항 4건)

1. **m1 · `OWNER_PUBLIC_KEY_PEM` 값 바인딩 및 비문자열 시각 예외 타입.** `K4_runner.py`가 `from K4_access import OWNER_PUBLIC_KEY_PEM`으로 불변 바이트를 별도 바인딩해 중복 검사하며([K4_runner.py](K4_runner.py#L11), [K4_runner.py](K4_runner.py#L79)), `K4_access.validate_approval`은 `issued_at`/`expires_at`이 문자열이 아니면 `PermissionError` 대신 `TypeError`를 낸다([K4_access.py](K4_access.py#L163)).
2. **m2 · `regime_evidence`의 초기 ~5일 미분류.** 워밍업이 `2023-09-01`부터 67일이나, 7일 중 6일 적격(`09-06`) + 7일 펀딩 평균(`09-12`) + 60일 확장 중앙값·이중 `shift` 때문에 홀드아웃 첫 5일(`2023-11-07~11`)이 구조적으로 `unclassified_days`로 빠진다([K4_eval.py](K4_eval.py#L34-L41)).
3. **m3 · 비리밸런싱일 시가 파산 미탐지.** `K3_eval.simulate`는 종가 `value <= 0`만 검사해 비리밸런싱일 시가 갭/00시 펀딩으로 시가 순자산이 0 이하로 내려갔다 종가에 반등하면 파산으로 잡지 않는다([K3_eval.py](K3_eval.py#L153-L155)).
4. **m4 · `K4_test.py` 임시 픽스처의 `trading_data/` 루트 누적.** `K4_test.py:121`이 실행마다 `trading_data/K4_synthetic_access_*` 폴더를 `cache/` 밖 루트에 영구 생성해 이미 2개(K3 포함 5개)가 누적돼 있다.

---

## 독립 검증 상세 결과

### 1. 원시 파일 경계 및 Ed25519·동결·동시 소비 변조 실측 (항목 1·2)

임시 샌드박스(`trading_data/cache/rv4_sandbox_*`, 실행 후 삭제)에서 `/usr/bin/openssl`로 실제 Ed25519 키쌍 2개와 34개 합성 파티션(`.npz`)을 생성해 `K4_runner.run_holdout()` 전체 경로를 직접 공격했다.

| 공격 / 경계 시험 | 결과 | 소비 파일 생성 | 비고 |
|---|---|---:|---|
| 정상 서명 End-to-End `run_holdout()` | **통과 (`HOLDOUT_EVALUATED`)** | 생성됨 | `cells=1`, `K4_holdout_result.json` 생성 |
| `TRADING_DATA_DIR` 변조 5종 (`""`, 하위, 상위, `/`, 상대) | **5/5 차단** | 미생성 | `scoped_dir()` 전 `RuntimeError` |
| 심볼릭 링크 `DATA` 디렉터리 | **차단** | 미생성 | `require_within_trading_data` / `O_NOFOLLOW` |
| `read_flat` 우회 13종 (글롭 `*`/`?`, `..`, 하위경로, 심볼릭/하드링크, FIFO, 디렉터리, 빈파일, 크기초과/불일치) | **13/13 차단** | 해당없음 | `ValueError` / `OSError` / `IsADirectoryError` |
| 매니페스트 변조 6종 (`2026-06` 봉인월, 미분할 `2023-11`, 글롭 파일명, BTC 누락, 비정렬, 여분 필드) | **6/6 차단** | 미생성 | `periods()` 34파티션 (`2023-11-01~06` / `11-07~30` 분할, `2026-05-31` 종료) |
| `decode` 봉인 날짜(`2026-06-01`) 밀수입 및 object 피클 | **2/2 차단** | 해당없음 | `allow_pickle=False`·정확 날짜 배열 대조 |
| 승인 JSON 1바이트 변조 / 서명 1비트 플립 / 다른 Ed25519 키 | **3/3 차단** | 미생성 | `PermissionError` (`memfd_create` + OpenSSL) |
| `K4_freeze.json` 공백 1바이트 추가 / 코드 해시 변조 / PREREG 변조 | **3/3 차단** | 미생성 | `freeze_id` 또는 `frozen_document` 불일치 |
| 매니페스트 변조 (`pit_evidence_sha256` 변경) | **차단** | 미생성 | 단 `pit_evidence.json`을 먼저 읽은 뒤 거부(`M2`) |
| `.npz` 파티션 1바이트 변조(동일 크기 유지) | **차단** | **소비+실패 기록** | `K4_holdout_consumed.json` + `K4_holdout_failed.json` 생성, 재실행 불가 |
| 승인 기간 위반 3종 (만료, 미도래, 유효기간 8일>7일) | **3/3 차단** | 미생성 | `PermissionError` |
| 이미 소비된 토큰 재사용 | **차단 (`FileExistsError`)** | 기존 유지 | `.npz` 열람 `0`건 확인 |
| **4 OS 프로세스 동시 `authorize_and_reserve()` 경쟁** | **1 성공 / 3 차단** | 정확히 1건 | `O_CREAT | O_EXCL` 원자적 배타 소비 확인 |

### 2. TRAIN 펀딩·수수료·1봉 지연 독립 재계산 대조 (항목 4)

SHA-256 검증을 통과한 고정 TRAIN 입력(`d1_daily_panels_20261206.npz`, `c1_panel_um_e9f138698db9a4b5.npz`, `2020-11-01~2023-10-31`, 54종)만 읽고, `CR2_*`/`CR3_*`/`K3_*`/`K4_*`/`h10_*`/`hx_*` 시뮬레이터·신호 함수를 전혀 호출하지 않은 완전 별도 구현(이분법 고정점 사이징)으로 `trading_data/K4_train_20261206.json`과 대조했다.

| 시나리오 / 손익 항목 | RV4 독립 재계산 | `K4_train_20261206.json` | 최대 절대오차 |
|---|---:|---:|---:|
| `base` 순수익 / 샤프 | `+246.3592%` / `1.705313` | `+246.3592%` / `1.705313` | `5.86e-14` / `4.00e-15` |
| `2x` (편도 12bp) 순수익 / 샤프 | `+196.9678%` / `1.508896` | `+196.9678%` / `1.508896` | `6.35e-14` / `6.22e-15` |
| `3x` (편도 18bp) 순수익 / 샤프 | `+154.6188%` / `1.312519` | `+154.6188%` / `1.312519` | `4.44e-16` / `1.33e-15` |
| `delay` (+1봉 지연) 순수익 / 샤프 | `+220.3979%` / `1.504911` | `+220.3979%` / `1.504911` | `2.18e-14` / `3.77e-15` |
| `short_slip` (숏 26bp) 순수익 / 샤프 | `+165.1191%` / `1.363582` | `+165.1191%` / `1.363582` | `1.33e-15` / `1.11e-15` |
| `no_carry` (펀딩 정산 0) 순수익 / 샤프 | `+142.8077%` / `1.256196` | `+142.8077%` / `1.256196` | `1.11e-14` / `0.0` |
| `top3_removed` (`SOL, INJ, RUNE` 제외) | `+98.0214%` / `0.923809` | `+98.0214%` / `0.923809` | `2.22e-16` / `4.88e-15` |
| 손익 분해: 방향 / 캐리 / 비용 (합 = 기본순수익) | `+199.4554%p` / `+86.8687%p` / `−39.9649%p` | `+199.4554%p` / `+86.8687%p` / `−39.9649%p` | `1.11e-15` / `2.22e-16` / `1.11e-16` |
| **대조: 실제 홀드아웃 엔진(`K3_eval.simulate`)으로 동일 TRAIN 실행** | **`+197.1976%` / `1.4255` (`unresolved=True`, 25종 은퇴)** | *(K4 미검증)* | **`−49.16%p` 괴리 · `NOT_EVALUABLE`** |

### 3. 실제 홀드아웃 엔진 대상 돌연변이 테스트 감사 (항목 5)

`K4_test.py` 원본 기준선 `14/14 PASS`를 확인한 뒤, 실제 홀드아웃에 실행되는 `K4_eval.py`·`K3_eval.py`에 10종 결함을 하나씩 주입해 `K4_test.py`의 검출 여부를 실측했다.

| 주입한 실제 홀드아웃 결함 | `K4_test.py` (14개) 검출 여부 | 실패한 테스트 |
|---|---|---|
| `K3_eval.simulate` 기본 1봉 지연 제거 (`lag=0`) | **검출** | `test_pit_retirement_and_adverse_price` |
| `K4_eval.regime_evidence` BTC 추세 1일 미래참조 (`.shift()` 제거) | **검출** | `test_future_mutation_keeps_signal_prefix` |
| `K4_eval.targets` 포지션 방향 반전 (`-w`) | **미검출 (14/14 PASS)** | 없음 |
| `K3_eval.simulate` 펀딩 부호 반전 (`-at_open, -intraday`) | **미검출 (14/14 PASS)** | 없음 |
| `K3_eval.simulate` 모든 거래비용·숏추가비 0 (`fee=0, extra=0`) | **미검출 (14/14 PASS)** | 없음 |
| `K4_eval.evaluate` 상폐 30% 스트레스 할인 제거 (`haircut=0`) | **미검출 (14/14 PASS)** | 없음 |
| `K3_eval.yearly` 연도 70% 집중 관문 항상 통과 조작 | **미검출 (14/14 PASS)** | 없음 |
| `K4_eval.null_p` 순환이동·무작위 귀무 항상 `p=0.001` 조작 | **미검출 (14/14 PASS)** | 없음 |
| `K4_eval.bootstrap` 블록 부트스트랩 항상 `p=0.0001` 조작 | **미검출 (14/14 PASS)** | 없음 |
| `K4_eval.signals` 상폐 제외를 순위 계산 뒤(K3 방식)로 되돌림 | **미검출 (14/14 PASS)** | 없음 |

---

## 재현 명령

```bash
cd /home/noroot/CODE/Coin_Trade
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -B scratchpad/strategy_bt/harness/RV4_audit.py
```

- 홀드아웃 원천(`>2023-11-06`)·봉인 구간(`>=2026-06-01`) 열람 `0`바이트, 외부 다운로드 `0`, 비용 지출 `0`원, 신규 전략 분모 `+0`, 타 레인 파일 수정 `0`건.
