# NEWI-24 · US-CBOE-TECH-EM-IV-SPREAD

동결 2026-12-05. 독립 사전검토 PASS(검토본 SHA-256 c31335c5d58223ac9ad22d4d0b94cdc710e22ff6cd51e504c5dabc4fcd1a9937). 분모 +16 단일 예약. 실제 TRAIN 0회.

- 가설은 Cboe 상대 내재변동성이 최근 분포 대비 낮은 시장에 투자하면 ETF 자기 모멘텀이나 장기 고정 주식 코어와 다른 위험 선택이 나온다는 것이다. NEWI-35와 입력 및 선택 규칙이 다르다. 양쪽에 미국 주식 노출이 있으므로 실측 독립성은 확인되지 않았다.
- XNYS에 맞춘 직전 세션까지의 VXD/VIX, VXEEM/VIX, VXN/VIX를 각각 DIA, EEM, QQQ에 대응한다. 최근 L개 세션의 평균과 표본표준편차를 현재 비율 포함으로 계산하여 각 비율을 표준화한다. SPY의 기준 점수는 0이다. 최저 점수 한 종목을 선택하며 동률은 DIA, EEM, QQQ, SPY 순이다. VIX가 V 이상이면 선택 종목에 60%, IEF에 40%를 둔다. 그 외에는 선택 종목 100%.
- L=21/42/63/84, V=20/25/30/35. L 우선 16셀. Cboe 네 지수는 공동 유효 일자를 유지하고, 최대 3 XNYS 세션 전달 뒤 1세션 늦춘다. 준비 시작 2011-04-01로 고정하고 모든 셀의 최초 신호는 그 뒤 인덱스 84의 종가다. 이후 5번째 XNYS 세션마다 목표를 계산한다. 입력 불충분, 표준편차 0, 비유한 점수는 예정 신호일에 가족 중단으로 처리한다.
- VXEEM 도입 이후로 기간을 제한했다. Cboe 자료의 역사적 공개본 정정 여부는 확인되지 않았다. 공통 실행·게이트 계약은 [레인 N 계약](LANE_N_PROTOCOL_20261205.md)을 적용한다. 2008년은 범위 밖으로 null, 2018년만 SPY 상대성과 게이트에 사용한다. 2022 및 별도 코호트 미검증.

```prereg-json
{"profile":"plan_i_newi24","cutoff":"2018-10-26","symbols":["DIA","EEM","IEF","QQQ","SPY"],"lookbacks":[21,42,63,84],"thresholds":[20,25,30,35],"settings":16,"entry_bp":10,"exit_bp":10,"cost_multiplier":2,"delay_bars":1,"scope":"TRAIN_ONLY_NOT_G"}
```
