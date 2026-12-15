"""Render only the saved Z44 ledger. No market data or strategy re-execution."""
import json
from pathlib import Path
from ba5_common import data, digest


def pct(value):
    return "—" if value is None else f"{value * 100:.2f}"


def window(w):
    return "/".join(map(pct, [w["net"], *(w["excess"][k] for k in ("btc", "btc_cash", "equal"))]))


def event(m):
    if "events" not in m:
        return "—"
    ci = m["ci95"]
    bounds = "∼".join(map(pct, ci)) if ci else "산출 불가"
    return f'{m["events"]}건 {pct(m["mean_event"])} [{bounds}]'


def main():
    def read(name):
        return json.loads(data("cache/z44_20261214/" + name + ".json").read_bytes())

    ledger, frozen, decisions = map(read, ("trial_ledger", "train_frozen", "decisions"))
    assert ledger["prereg_sha256"] == digest(Path(__file__).with_name("z44_prereg.md").read_bytes())
    assert len(frozen) == len(decisions) == 64
    assert all(all(d[k] == v for k, v in f.items()) for f, d in zip(frozen, decisions, strict=True))
    rows = {}
    for row in ledger["rows"]:
        phase, group, cell, scenario = row["key"]
        assert row["state"] == "SCREENED", row["key"]
        rows[phase, group, tuple(cell), scenario] = row["metrics"]
    assert len(rows) == ledger["cells_counted_in_denominator"] == 268 and len(ledger["rows"]) == 268
    passes = sum(d["train_pass"] for d in decisions)
    confirmed = sum(d["confirmed"] for d in decisions)
    counts = [sum(d["holm"][i] <= .05 for d in decisions) for i in range(3)]
    out = [f"Z44 · TRAIN {passes}/64, 독립 확증 {confirmed}/64, G 0건. 별도 장부 268/268셀 평가.",
           "", "# 급락 반등과 쌍 회귀", "",
           f"가족 Holm 통과 {counts[0]}/64. 누적 분모 4,327,751 및 5,205,418 적용 시 각각 {counts[1]}건, {counts[2]}건. "
           f"안정성 충족 {sum(d['stable'] for d in decisions)}건. 사전 표본 순수익과 세 초과수익이 모두 양수인 가설은 {sum(d['early_positive'] for d in decisions)}건이다.",
           "", "TRAIN에서 세 기준을 모두 이긴 가설은 0개다. 쌍 4개의 BTC 대비 상대복리는 −68.81%∼−53.91%였다. 중복 제거 후 −8% 급락은 TRAIN 14건과 독립 표본 3건, −12%는 각각 4건과 1건이었다. −12% 후 전체 1일 보유는 TRAIN 평균 +10.28%였지만 4건뿐이라 검정할 수 없다. 2020년 3월 12일 신호의 +20.03%도 단일 관측이다. 독립 표본의 이벤트 가설 60개 모두 검정 최소 건수에 못 미쳤다.", "",
           "", "기존 코인 사전 표본은 0/58, 0/20,000, 저회전 0/64, 펀딩 캐리 0/72였다. 미국 ETF 이식은 0/7이었다. 이번 가족은 급락 후 반등 60개와 상관 상위 쌍의 잔차 회귀 4개다.",
           "", "사전등록은 z44_prereg.md에 고정했다. TRAIN 2020-11-02∼2023-10-31 판정을 먼저 저장하고 2020-01-02∼10-31을 한 번 계산했다. 전 기간 수익은 편도 6bp와 펀딩 차감 후 복리다. 네 숫자는 순수익/BTC 현물 대비/BTC·현금 반반 대비/동일가중 대비 상대복리(%) 순서다.",
           "", "급락은 같은 ISO 주 중복을 제거하고 11일 이상 간격을 뒀다. 다음 시가 매수 후 지정 일수 뒤 시가 청산한다. 이벤트 열은 건수, 산술평균과 9,999회 재표집 95% 구간(%)이다. 현금 대기도 포함한다. 8건 미만은 p=1로 막았다. 쌍은 일별 로그 초과수익의 자기상관을 20일까지 반영했다. 세 비교 중 가장 큰 p를 썼다.",
           "", "## 전체 결과", "",
           "|가설|TRAIN|이벤트|원시 p|Holm 가족/누적 두 기준|독립 확증 표본|확증 이벤트|확증 p|확증 통과|",
           "|---|---|---|---|---|---|---|---|---|"]
    halves, march, stress = [], [], []
    for d in decisions:
        cell = tuple(d["cell"])
        name = " ".join(map(str, cell[1:]))
        t, e = [rows[p, "full", cell, "base"] for p in ("train", "early")]
        adj = "/".join(f"{x:.5g}" for x in d["holm"])
        out.append(f'|{name}|{window(t["full"])}|{event(t)}|{d["raw"]:.5g}|{adj}|{window(e["full"])}|{event(e)}|{d["early_p"]:.5g}|{int(d["confirmed"])}|')
        parts = [*t["time"], *(rows["train", g, cell, "base"]["full"] for g in ("symbol_0", "symbol_1")),
                 t["without_2021"], *t["years"].values()]
        halves.append("|" + "|".join([name, *map(window, parts)]) + "|")
        if cell[0] == "pair":
            stress.append("|" + "|".join([name, *(window(rows["train", "full", cell, s]["full"])
                                                   for s in ("cost2", "delay"))]) + "|")
        else:
            for obs in e["event_rows"]:
                if obs["trigger"].startswith("2020-03"):
                    march.append(f'|{name}|{obs["trigger"]}|{obs["exit"]}|{int(obs["allocation"])}|{pct(obs["net"])}|')
    out.extend(["", "## 2020년 3월 독립 표본", "", "같은 급락을 여러 가설이 공유하므로 각 행을 독립 사건으로 셀 수 없다.",
                "", "|가설|급락일|청산일|배분 여부|순수익 %|", "|---|---|---|---|---|", *march,
                "", "## 쌍 스트레스", "", "|가설|비용 2배|추가 1봉 지연|", "|---|---|---|", *stress,
                "", "## TRAIN 반분과 연도 집중", "", "2020년과 2023년은 부분 연도다.",
                "", "|가설|전반|후반|종목 A|종목 B|2021 제외|2020|2021|2022|2023|", "|" + "---|" * 10, *halves,
                "", "## 검증 범위", "", "단위·돌연변이 시험과 실제 진입점 사전 점검을 수행했다. 보유기간별 마지막 청산 가능일, 급락 경계값, 공적분 p값 결측 처리를 수정했다. 이벤트 비용 2배·추가 지연, 2018년, 무작위 진입·순환이동, 홀드아웃 및 실시간 성과는 미검증이다. 소표본 구간은 기술 통계다.",
                "", "근거 파일은 trading_data/cache/z44_20261214/ 아래 trial_ledger.json, train_frozen.json, decisions.json이다. 공유 장부 기록, 승인 발급, 실거래, AWS 호출과 지출은 0건이다.", "", "LANE_DONE Z44"])
    Path(__file__).with_name("REPORT_Z44_20261214.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
