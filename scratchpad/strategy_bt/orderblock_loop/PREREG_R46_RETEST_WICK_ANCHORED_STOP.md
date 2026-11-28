# R46 — 첫 재시험 확인봉 꼬리 기준 초기 손절

등록일: 2026-11-27 (Asia/Seoul)
상태: 단일 TRAIN 진단 사전등록; 합성 검증·독립 검토·실행 게이트 전 실데이터 접근 금지

2026-11-28 사전 데이터 구현감사: 첫 독립 검토에서 paired R14 이벤트 조인과 오른쪽 경계의 비중복 창 길이 결함이 지적됐다. 실행 전 이를 고쳐 R14 고정 lifecycle 이벤트를 별도 재생하고 실제 event-ID 교집합만 비교하도록 했으며, 검열된 신호도 24봉 전체 창을 유지한다. 매개변수·유니버스·시장데이터·선별기준은 변경하지 않았고, 실데이터는 아직 열지 않았다.

2026-11-28 후속 독립 코드검토: R14의 next-open zone-gap 거부가 R46에서 누락됐고, R14 capture가 midpoint 확인 전에 우측 경계 신호를 검열로 기록하던 불일치를 지적받았다. R46는 롱 진입 `<= zone.low`, 숏 진입 `>= zone.high`를 동일하게 거부하며 이 확인신호는 M2 miss로 별도 집계한다. R14 capture는 우측 경계에서 R14와 같은 `right_censored_setups` 카운터를 보존하되, midpoint 확인을 통과한 경우만 pre-entry censor 이벤트로 기록한다. 양방향 zone-gap과 후속 zone lifecycle, 미확인 우측 경계 이벤트 미기록 및 frozen R14 audit 동등성 합성 회귀시험을 추가했다. 사전 고정 가격·유니버스·기간·비용·목표·판정선은 변경하지 않았다. 새 구현은 아직 독립 재검토 전이며 실데이터는 열지 않았다.

2026-11-28 추가 검토 대응: 독립 리뷰에서 미확인 우측 경계의 R46 funnel도 R14와 같아야 한다고 지적했다. 후보 lifecycle 역시 경계 검열 카운터를 보존하고, 확인된 이벤트만 M2 분모에 기록하도록 맞췄다. 또한 사전등록의 데이터 경로 containment 우선 조건을 코드에서 강제하기 위해 경로 점검을 저장소 정적 점검 → 모든 입력 데이터 하위경로 containment → ledger 경로 점검 순서로 분리했다. 해당 순서를 검사하는 synthetic test를 추가했다. cutoff·유니버스·비용·가설·판정 기준은 바꾸지 않았다. 현재 수정은 독립 재검토를 다시 받아야 하며 실데이터는 열지 않았다.

2026-11-28 추가 코드검토 대응: 리뷰어는 프로젝트 import 출처와 락 경로 교체 위험을 지적했다. R46는 경로 preflight와 정확한 source hash, 독립 승인 확인 뒤에만 프로젝트 모듈을 지연 import한다. 해시 목록은 직접 호출 코드와 R14/R19/R27/R29/R41의 전이 import 소스·사전등록 문서 및 `ledger_writer_lock.py`를 포함한다. 전이 모듈은 해시된 저장소 원본 바이트를 직접 compile하는 source-only finder로 로드하고, 적재된 모듈 경로와 loader가 승인 대상인지 확인한다. 동시성은 `runs/` 디렉터리 inode의 advisory `flock`, 두 기존 sentinel의 원자적 선점 및 `flock`, 그리고 실제 `TRAIN_TRIALS.csv` inode의 비대기 exclusive `flock`으로 보호한다. ledger flock은 preflight의 행 수 확인 직전부터 단일 TRAIN 계산·결과 append까지 유지한다. R46과 같은 helper를 따르는 writer는 계산 중 append를 시도하면 즉시 실패하며, 기존 writer가 먼저 ledger lock을 보유하면 R46은 시장 데이터 접근 전에 실패한다. 기존 sentinel이 있으면 stale로 간주하거나 삭제하지 않고 fail-closed한다. 두 sentinel은 해당 실행이 직접 생성했고 inode가 그대로일 때만 정리한다. 단, 현재 inventory에 직접 `open("a")`하는 과거 실행기가 남아 있어 이 helper만으로 저장소 전체 상호배제가 완성된 것은 아니다. 모든 잔여 직접 writer와 blocking-flock writer를 같은 fail-fast 계약으로 이행하고 테스트하기 전까지 R46 실데이터 접근은 금지한다. 이후 정확한 최종 code hash에 대해 독립 승인 2건을 다시 받아야 한다. 가격·유니버스·비용·가설·판정 기준은 변경하지 않았다.

## 가설과 기존 결과의 연결

R14의 4h `bos_origin` 오더블록 첫 1h 재방문·중앙값 회복 신호는 7,729 scoreable trades에서 M2 60.86%, 비용 후 EV −20.88bp/trade, PF 0.826이었다. R44는 초기 stop을 바꾸지 않고 보유 중 반대 BOS가 발생하면 조기청산했으며, EV는 덜 음수였지만 M2 48.69%, PF 0.818, Sharpe −2.527로 손익 품질은 개선되지 않았다. R36은 확인봉 wick/body 비율로 setup을 제외한 필터였고 실패했다. R46은 wick 비율을 필터링하지 않고, 확인봉의 실제 저가/고가를 초기 손절 기준으로 쓰는 별개의 고정 체결 가설이다.

가설: 기존 zone distal 경계 대신 첫 재시험 확인봉의 wick 끝 바깥에 stop을 두면, setup이 무효화되는 가격과 위험단위가 더 직접적으로 연결되어 비용 후 결과가 개선될 수 있다. 이 전제는 검증되지 않았고, 더 가까운 목표가와 수수료의 상대 부담 때문에 실패할 수 있다. 본 실험은 R14 파생 단일 진단이며 독립 전략·OOS 후보·G 통과로 세지 않는다.

## 단일 고정 규칙

1. **신호:** R14와 동일. 고정 `CRYPTO_35`의 완료 4h `bos_origin` zone이 활성된 뒤 24개 완료 1h봉 이내 첫 overlap에서 midpoint를 방향대로 회복하고 distal을 건드리지 않은 confirmation bar만 인정한다. 다음 1h봉 시가가 진입가다. 새 zone으로 대체하거나 같은 zone을 재사용하지 않는다.
2. **ATR:** stop buffer는 R14와 동일한 BOS 생성 시점의 4h ATR14, `0.10×ATR14`로 고정한다.
3. **R46 initial stop:** 롱은 `confirmation_bar.low − 0.10×ATR14`; 숏은 `confirmation_bar.high + 0.10×ATR14`. confirmation bar가 완전히 닫힌 뒤 계산하며 entry는 다음 1h open이다. R14 가격조건을 통과한 confirmation은 R46 발행신호로 센다. 다음 open에 risk가 양수가 아니거나 롱 `open <= stop`, 숏 `open >= stop`이면 주문은 취소하고 setup은 한 번 소진한다. 이 취소는 M2 분모에 넣고 목표 미도달 실패로 점수화하며 별도 `entry_stop_or_nonpositive_risk` funnel에 기록한다. fallback stop·재진입은 금지한다.
4. **목표:** R46 stop과 next-open entry 사이 risk를 `R`로 다시 계산하고 롱 target은 `entry + 0.50×R`, 숏 target은 `entry − 0.50×R`이다. 다른 target 배수 탐색은 금지한다.
5. **나머지 체결:** 최대 24개 1h 보유, same-bar stop/target 동시 도달은 stop 우선, 왕복 비용 12bp, 기존 `adverse_only` funding 결제, position size/레버리지/복리 및 종료가격 규칙을 R14와 똑같이 둔다. 다음 1h open의 OHLC는 진입 체결 판단에 사용하지 않는다.
6. 기존 R14 stop이 `zone distal ±0.10×ATR`인 것 외에는 신호·가격 confirmation·lifecycle을 바꾸지 않는다. wick stop은 모든 eligible setup에 한 번 적용하며 결과를 본 뒤 손절 위치나 target을 수정하지 않는다.

## 데이터·분할·저장 경계

- Binance UM 고정 1h·4h TRAIN만 사용한다. 유니버스 파일 `universe/CRYPTO_35.csv`; cutoff `2023-11-06T16:00:00Z`; candle split manifest SHA-256 `3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45`. cutoff 이후 자료·OOS/TEST·다운로드·네트워크는 금지한다. 최소 30개 cutoff-safe symbols가 아니면 데이터 접근 전 차단한다.
- 데이터 사용권/2018 약세장/완전 PIT 게이트는 기존 기록대로 미해결이다. 따라서 TRAIN이 어떤 결과를 내도 final G/전략 인증으로 계산할 수 없다.
- 연구 소스·사전등록·테스트·보고서는 `/Users/user/CODE/Coin_Trade/`에만 저장한다. 모든 데이터·cache·log·temp 파일은 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data` 하위만 사용한다. 폐기 경로를 존재 확인·검색·읽기·쓰기·생성하지 않는다. 모든 자식 프로세스에 정확한 환경변수를 상속하고, 도구·라이브러리의 기본 임시/캐시 위치도 실행 전에 저장소 내부임을 증명한다.
- 실행 전 전체 입력경로 symlink containment, 고정 cutoff/split, `CRYPTO_35` cohort, source/code/prereg hashes, ledger schema·행수·중복, writer 및 lock 부재, 40GiB 이상 `trading_data` volume 여유를 확인한다. 데이터 입력경로 containment가 ledger/split/metadata/Parquet 열기보다 먼저다. 경계 불일치 시 market OHLCV를 읽지 않고 중단한다. 기존 lock을 stale로 추정·삭제하지 않는다. append 결과가 불확실하면 재시도하지 않는다.

## 사전 고정 분모·선별 기준

- R44 종료 보고서의 기준 ledger는 4,272 data rows다. R46 중복 0일 때 ledger expected rows `4,272`, 계획된 다중검정 분모 `N=4,273`, Bonferroni 참고값 `0.05/4,273`. 실행 직전 실제 writer 부재·행수·중복·schema를 다시 검증하고 다른 값이면 데이터 접근 전 중단한다.
- 비교표에는 전체 R14 baseline과 R46 결과를 각각 제시하고, 별도 R14 고정 lifecycle replay에서 실제 발생한 확인 신호와 R46 확인 신호의 **동일 event ID 교집합**만 짝비교한다. R46 진입 취소·사전진입 검열은 R46 M2 분모에 포함한다. 교집합 밖의 신호는 억지로 짝에 넣지 말고 R14만 발생/R46만 발생 수로 공개한다. 전체 baseline과 paired 교집합은 분모가 다르므로 같은 승률처럼 직접 비교하지 않는다.
- M2 분자는 R46 0.50R 목표가 R46 stop/만기보다 먼저 도달한 실행 거래다. 분모는 모든 R14 가격 확인을 통과한 R46 신호이며, stop/비양수 위험으로 next-open entry가 취소된 신호와 entry 후 right-censored 신호를 실패로 포함한다. 확인봉 다음의 첫 1h bar가 없거나 불완전해 entry를 확정할 수 없는 확인신호도 M2 miss로 포함하고 `pre-entry censored`로 별도 보고한다. 가격 확인 자체가 실패/무효화되어 신호가 발행되지 않은 setup은 M2에서 제외하되 개수는 공개한다. scoreable trade N 및 funding-unscorable 수를 M2 분모와 섞지 않는다.
- 전체 R14, R46 전체 신호, 실제 R14·R46 lifecycle replay에서 동일 confirmation ID로 확인된 paired 결과를 함께 기록한다. R46·R14 비중복 M2는 신호 다음 1h 시각을 창 시작으로 한 **완전한 24개 1h봉 시간창**이 종목별로 겹치지 않도록 가장 이른 신호를 포함한다. 데이터 끝에서 결과가 검열되어도 창을 짧게 자르지 않는다. 취소·검열도 실패 신호로 포함하고 평가창 길이는 실제 보유기간이 아니라 사전 고정 24봉을 사용한다.
- 단일 TRAIN 선별선: scoreable trade N≥200, 전체 발행 신호 M2≥75%, 비용/funding 차감 EV≥+15bp/거래, PF≥1.30을 전부 만족해야 한다. 하나라도 미달이면 반려하고 동일 규칙을 재시험하지 않는다. 최종 코인 G의 OOS M2≥80%, 비중복 OOS N≥200 및 나머지 기존 위험·강건성 기준은 유지한다.

## 결과 보고·실패 판정

R14와 R46 각각 trades, M2 hit/denominator/Wilson 95%, 실제 비용 후 win-rate/Wilson, 평균 win/loss·payoff·break-even rate, EV(bp), PF, cumulative return, annualized Sharpe, MDD, funding unscorable, right-censored signals, stop-gap rejects, 연도·방향별 성과, 고정 cohort·기간·fingerprint·거래비용을 보고한다. Stop hit과 target hit의 순서·동일봉 stop-first를 분리한다.

R46가 target-first만 개선해도 EV/PF가 기준 미달이면 탈락이다. EV가 덜 음수여도 양수 선별선(+15bp)을 넘지 못하면 반려다. PnL 개선 여부는 stop 거리와 0.50R target 거리 분포, gross target 폭 대비 고정 12bp 비용 비율, stop-gap cancellation, funding 및 연도/방향 집중으로 설명한다. target 폭이 24bp 이하인 거래의 수도 보고하되 이를 선별/제외하지 않는다. 설명이 가능한 숫자를 확보하지 못하면 원인을 추정으로 표시한다.

## 합성 검증·독립검토 게이트

- 롱/숏 confirmation wick stop 정확한 수치, 0.10 ATR buffer, 0.50R target 재계산, stop 부호·양의 risk, next-open stop gap/equality reject, 불량 OHLC·ATR·비유한값 fail-closed를 테스트한다.
- R14 price confirmation과 zone 소진·superseding·expiry가 그대로 유지되는지, no-fallback/no-reuse, same-bar stop-first, next-open only, funding 경계, right-censored M2 miss denominator를 합성 종단 테스트한다.
- confirmation close 이후 bar를 변조해도 stop/target/신호가 변하지 않는 미래변조 불변성을 테스트한다. 원시 거래행·장부·시장가격은 합성 테스트에 사용하지 않는다. 테스트 임시 산출도 canonical `trading_data` 내부에서만 생성한다.
- 독립 레드팀 2명이 정확한 최종 code hash와 이 사전등록/master hash를 확인해 승인 기록을 남기기 전에는 실데이터 TRAIN을 실행하지 않는다. 승인 뒤 어떤 해시 대상 파일이든 바뀌면 두 reviewer의 재승인을 받는다. 결과 후 동일 가설 재실행·조건 조정은 금지한다.
- 데이터 접근을 시작한 뒤 계산이 실패하면 실패 상태를 같은 사전등록 시도 ID로 장부에 한 번 기록한다. append를 시도한 뒤 성공 여부가 불확실하면 append 재시도 없이 장부를 사후 대사하고 재실행하지 않는다. 정적 프리플라이트/데이터 게이트에서 데이터 접근 전에 멈춘 경우는 trial로 세지 않는다.

## 명시적 한계

R46는 R14와 동일한 OHLC 기반 4h→1h OB setup에 종속된다. stop anchor 변경 자체는 전략 독립성을 증명하지 않는다. 단일 Binance UM TRAIN, 샘플기간, 미해결 2018/PIT·권리 게이트로 실거래 일반화나 OOS 안정성을 주장할 수 없다. 이 진단은 초기 무효화 가격 설정 하나를 반증하는 작업이며, 통과해도 독립 검증·포워드 후보 승인이 아니다.
