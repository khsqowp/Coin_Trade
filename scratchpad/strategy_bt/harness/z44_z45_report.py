"""Render frozen local records without executing signals."""
import json
from pathlib import Path

from ba5_common import data, digest


def pct(x):
    return f"{100*x:+.2f}"


def excess(window):
    return "/".join(pct(window["excess"][k]) for k in ("btc", "btc_cash", "equal"))


def main():
    root = data("cache/z45_20261214")

    def read(name):
        return json.loads(data(root / (name + ".json")).read_bytes())

    ledger = read("trial_ledger")
    decisions = read("decisions")
    frozen = read("train_frozen")
    assert len(decisions) == len(frozen) == 12
    assert all(all(d[k] == v for k, v in f.items()) for d, f in zip(decisions, frozen))
    assert digest(Path(__file__).with_name("z45_prereg.md").read_bytes()) == ledger["prereg_sha256"]
    rows = {(a, b, tuple(c), d): row["metrics"] for row in ledger["rows"]
            for a, b, c, d in [row["key"]]}
    assert len(rows) == 64 and not any("error" in v for v in rows.values())
    n = sum(d["train_pass"] for d in decisions)
    confirmed = sum(d["confirmed"] for d in decisions)
    valid = sum(d["early_p"] is not None for d in decisions)
    print(f"**Z45 · TRAIN {n}/12 통과, 독립 확증 {confirmed}건(산출 가능 {valid}/12), 장부 64셀, G 0건.**")
    print("""
## 비교 결과
단위는 %. 초과는 전략 최종 자산을 기준 최종 자산으로 나눈 뒤 1을 뺀 값이다. 세 숫자의 순서는 BTC 현물 / BTC·현금 반반 / 동일가중 선물이다. 순수익은 편도 6bp와 해당 선물 펀딩을 차감했다. BTC 타이밍은 현물이다. 날짜는 첫 유효 판단 뒤 체결일이다. 주 수는 유효 판단 횟수다.

|신호·일수·운용|TRAIN 시작·주|순수익|초과 3종|원시 p|Holm 가족/누적1/누적2|독립 시작·주|독립 순수익|독립 초과 3종|독립 p|
|---|---|---:|---|---:|---|---|---:|---|---:|""")
    checks = []
    for d in decisions:
        cell = tuple(d["cell"])
        name = ("체결" if cell[0] == "flow" else "프리미엄") + str(cell[1]) + (
            " 횡단면" if cell[2] == "xs" else " BTC")

        def get(phase="train", group="full", scenario="base"):
            return rows[phase, group, cell, scenario]

        t, e = get(), get("early")
        assert t["p"] == d["raw"]
        adjusted = "/".join(f"{v:.4g}" for v in d["holm"])
        ep = (f'{e["first"]}·{e["weeks"]}|{pct(e["full"]["net"])}|{excess(e["full"])}|{e["p"]:.4g}'
              if e["weeks"] else "자료 부족|—|—|—")
        print(f'|{name}|{t["first"]}·{t["weeks"]}|{pct(t["full"]["net"])}|{excess(t["full"])}|'
              f'{t["p"]:.4g}|{adjusted}|{ep}|')
        halves = [excess(w) for w in t["time"]]
        symbols = [excess(get(group=g)["full"]) for g in ("symbol_0", "symbol_1")] if cell[2] == "xs" else ["해당 없음"]*2
        years = [pct(t["years"][y]["net"]) if y in t["years"] else "—" for y in ("2020","2021","2022","2023")]
        stress = [pct(get(scenario=s)["full"]["net"]) for s in ("cost2","delay")]
        checks.append("|" + "|".join([name,*halves,*symbols,"/".join(years),*stress])+"|")
    print("""
## 일관성과 집중도
반분은 각 기준 대비 상대복리 3종이다. 연도와 스트레스는 순수익이다. 시작·종료 연도는 부분 기간이며 종목 반분의 첫 유효일은 다를 수 있다.

|가설|전반|후반|종목 A|종목 B|2020/21/22/23|비용 2배|하루 지연|
|---|---|---|---|---|---|---:|---:|""")
    print("\n".join(checks))
    print("""
## 자료 재고와 선택
[Binance 공개 덤프](https://data.binance.vision/)의 BTCUSDT 월별 1분 일반봉·프리미엄(2020-01)과 일별 metrics(2020-10-01)는 HEAD 200, 청산 스냅샷(2021-06-01)은 404였다. data_sources/CRYPTO_SOURCES.md에도 청산 자료 부재가 기록돼 있다. 전체 원격 기간의 부재까지 입증하지는 않는다. 신규 파일 다운로드 0바이트, 지출 0. 서버 external/crypto/binance의 각 35개 디렉터리 중 허용 월 파일은 각각 32종이다. 일반봉과 프리미엄의 월 범위는 일치했다. 아래는 실제 패널과 교집합인 유효 일자와 일수다.

|기간·필드|종목 수|종목별 첫날~끝날(일수)|
|---|---:|---|""")
    for phase in ("train","early"):
        for kind in ("premium","flow"):
            audit = ledger["audit"][phase][kind]
            print(f"|{phase} {kind}|{len(audit)}|" + ", ".join(
                f"{s} {a}~{b}({n})" for s,(a,b,n) in audit.items())+"|")


if __name__ == "__main__":
    main()
