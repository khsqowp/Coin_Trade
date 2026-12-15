"""Format the frozen ledger only. No price reads or re-evaluation."""
import json
from z44_z47_run import ROOT, data, plan, PIN, REFS, MODES, FAMILY, encode


def read(name):
    return json.loads(data(ROOT + "/" + name + ".json").read_bytes())


def pct(x):
    return f"{100*x:.2f}" if x is not None else "해당 없음"


def fmt(v):
    return f"{pct(v[0])}/{v[1]:.2f}/{pct(v[2])}"


def main():
    log = read("trial_ledger")
    train, early = read("train_frozen"), read("early")
    assert log["prereg"] == PIN and len(log["rows"]) == 121
    assert [r["key"] for r in log["rows"]] == json.loads(encode(list(plan())))
    assert all([r["cell"] for r in rows] == list(map(list, FAMILY)) for rows in (train, early))
    db = {key: row["metrics"] for key, row in zip(plan(), log["rows"], strict=True)}
    count = sum(r["pass"] for r in train)
    confirmed = sum(a["pass"] and b["pass"] for a, b in zip(train, early))
    best = max(train, key=lambda r: r["gap"])
    cell = tuple(best["cell"])
    print(f'**Z47 | TRAIN {count}/18, 독립 확증 {confirmed}/18, G 0. 2022년 두 기준보다 낙폭이 작은 규칙 {sum(r["defense"] for r in train)}/18.**')
    print(f'\n대표 규칙 {cell}의 목표 BTC 대비 샤프 차이는 {best["gap"]:+.3f}. '
          f'가족 Holm 최솟값 {min(r["18"] for r in train):.5g}. '
          '종목 단독 시험의 BTC 대체는 유지하므로 ETH 단독도 무신호 때 현물을 보유할 수 있다.')
    print('\n사전등록 z47_prereg.md. Z39→Z37→Z34 입력, Z39 체결 회계. '
          '현금 이자 0, 편도 6bp와 실제 무기한 펀딩 반영. '
          '숫자 묶음은 순복리수익(%)/연율 샤프/최대낙폭 크기(%). '
          '차이는 %p. 국면은 전일 BTC 현물 200일선 대비 ±5% 경계로 분류해 해당 일만 연결했다.')
    for phase, rows in (("train", train), ("early", early)):
        days = log["audit"][phase]["days"]
        print(f'\n## {phase} · {log["audit"][phase]["source"]["dates"]} · {days["all"]}일')
        print('\n규칙|순수익/샤프/낙폭|현물·반반·일별균등·목표 초과|샤프 차이|p|Holm18/4327751/5205418|단계 통과')
        print('---|---|---|---|---|---|---')
        for r in rows:
            k = tuple(r["cell"])
            print(k, fmt(db[phase,k,"base"]["all"]), '/'.join(map(pct,r["excess"])),
                  round(r["gap"],3), f'{r["p"]:.4g}',
                  '/'.join(f'{r[str(n)]:.4g}' for n in (18,4327751,5205418)), r["pass"], sep='|')
        keys = [g for g in ("all","up","down","flat","cold","first","second",*sorted(k for k in days if k.isdigit()))
                if days.get(g) and (g.isdigit() or g in ("all","up","down","flat","cold","first","second"))]
        print('\n전체·상승·하락·횡보·미분류·전반·후반·연도별 경로와 일수')
        print('\n대상|'+'|'.join(f'{g}({days[g]})' for g in keys))
        print('---|'*len(keys)+'---')
        for k in (*REFS, *FAMILY, *(("equal",) if phase == "early" else ())):
            metrics = db[phase,k,"ref" if k not in FAMILY else "base"]
            print(k, *(fmt(metrics[g]) for g in keys), sep='|')
    print('\n## TRAIN 민감도와 독립 확증\n\n규칙|6bp|12bp|추가 지연|BTC만|ETH만|양의 연간 로그수익 최대 비중%|2022 방어|사전 순수익/샤프/낙폭|독립 확증')
    print('---|'*9+'---')
    for k,a,b in zip(FAMILY,train,early,strict=True):
        print(k, *(fmt(db["train",k,m]["all"]) for m in MODES), pct(a["concentration"]),
              a["defense"], fmt(db["early",k,"base"]["all"]), a["pass"] and b["pass"], sep='|')


if __name__ == "__main__":
    main()
