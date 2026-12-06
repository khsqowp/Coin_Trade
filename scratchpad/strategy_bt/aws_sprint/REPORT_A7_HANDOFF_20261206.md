# A7 미국 ETF TRAIN 인계 · 2026-12-06

NEWG-US-01과 NEWG-US-07 총 48셀의 동결·합성 검증·입력 스테이징을 완료했다. 총괄 1회 실행 범위는 `TRAIN_ONLY_NOT_G`다.

## 동결과 비중복

- **NEWG-US-01, 24셀.** 10Y−2Y, 10Y−3M, 곡률, 2Y 변화의 결합으로 주식·국채·방어 배분을 바꾼다. 미승인 SHY를 제외하고 방어 바스켓에 IEF/GLD를 사용한다.
- **NEWG-US-07, 24셀.** 승인 ETF 중 9종을 역분산과 추세로 상시 배분한다. NEWI-09(#279)의 추세 없는 변동성 백분위 배분과 다르며 실측 상관은 확인 안 됨.
- 레지스트리 #280까지 A7 가족 ID 중복 0건. U의 NEWG-US-03/04와 A8의 NEWG-US-10/12는 A7 범위에서 제외했다.
- 사전등록 [PREREG_A7_20261206.md](PREREG_A7_20261206.md), 커밋 `2878830`, SHA-256 `8b9eac7621a06e403e0a5dcc9862cf75c6b257ea834c343fe1816763635ae2bf`. 독립 사전검토 PASS(BLOCKER 0, MINOR 2 반영). **분모 +48 단일 예약(24+24)**. 비용·지연 경로 추가 계상 0, 공유 누적 분모와 실행 장부 대사는 총괄 실행 후 처리한다.

## 검증과 입력

- [a7_us.py](a7_us.py) SHA-256 `784c5a26daf68442d76296e310df5f86b34f899d92e9dbfda8bb2e252ef9eb89`. [a7_test_us.py](a7_test_us.py) SHA-256 `ce48fe74bad86d59f79cceec9d3aeae6c1e9f5133a2617dbc12d820b6cffa448`.
- 합성 7/7 통과, 독립 코드리뷰 PASS(BLOCKER 0, MINOR 2). 독립 리뷰에서 7/7 재현. 48셀 × 3경로, 미래 입력 변조, 비용과 지연, 금리 공동 결측 처리, 분산 0 차단, 매니페스트 정확성 확인. CLI 도움말은 실행했고 합성 검증은 함수 단위로 수행했다. CLI 전체 출력 통합은 확인 안 됨.
- 3,510 공통 XNYS 세션 가격 패널 검증 통과. 국채 공동 결측 28세션, 0 금리 관측 16개. 3세션 제한 공동 전방 채움과 1세션 지연 후 첫 세션만 가용 금리 결측. 전략 점수와 성과 산출 0회.
- 스테이징 `trading_data/aws_sprint/a7/raw`. 물리 TRAIN 원본 2개를 바이트 복사하고 SHA 대조 및 정규 파일 검증을 마쳤다. 하위 심볼릭 링크 0개. 매니페스트 316 B, SHA-256 `a65ac0168dad8c53d1f7fcfe606bdd71f3db536c755626ea2ea2d76080691f40`.

| 매니페스트 키 | 바이트 | SHA-256 |
|---|---:|---|
| `raw/cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` | 1,191,630 | `3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2` |
| `raw/cache/orderblock/train_split/2018-10-26/treasury_par_yield_curve_train.parquet` | 198,819 | `c965879c2c605124a97e1d8d881a54fa377655fc454a5fb46b3e12e333e5e21f` |

## 총괄 서버 1회 실행 명령

```bash
cd /home/noroot/CODE/Coin_Trade && export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 && .venv/bin/python -B scratchpad/strategy_bt/aws_sprint/a7_us.py --data-root="$TRADING_DATA_DIR/aws_sprint/a7/raw" --out="$TRADING_DATA_DIR/a7_us_train_server_20261206.json"
```

출력은 `trading_data/a7_us_train_server_20261206.json` 새 파일 1개다. `lane`, `scope`, `train_cutoff`, `partial_final_year`, `denominator_reserved`, `data_quality`, 입력·코드·사전등록 SHA를 기록한다. `families`에는 NEWG-US-01/07 각각 24셀의 `base`(10bp/t+1), `cost_2x`(20bp/t+1), `delay_1bar`(10bp/t+2), 승자 진단, 기본 승자 일별 NAV가 들어간다. 경로별 수익률·낙폭·연도 수익 집중도·SPY 상대성과·회전·체결을 포함한다. 회전율은 선례 러너의 초기자본 기준 거래금액 누적에 마지막 청산 1단위를 더한 연율 근사다.

실제 TRAIN 0회, TEST·홀드아웃 열람 0건, 장부 추가 0행, AWS 호출 및 지출 0. 귀무·전역 다중검정·워크포워드·2022년·미사용 코호트·기존 가족과의 실측 상관·공식 codex3 재현 및 승격은 확인 안 됨.
