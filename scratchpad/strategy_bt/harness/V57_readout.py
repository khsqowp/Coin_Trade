import json
R = json.load(open("/home/noroot/CODE/Coin_Trade/trading_data/v57_us_volmanaged/V57_results.json"))
print("runner", R["runner_sha256"][:16], "prereg", R["prereg_sha256"][:16])
for k in ["A_N63_tv0.22_L1.5", "A_N20_tv0.22_L1.5", "A_N20_tv0.18_L1.5"]:
    c = R["cells"][k]
    print(k, "h1 cagr", round(c["h1"]["cagr"],4), "spy", round(c["h1_spy"]["cagr"],4),
          "| h2 cagr", round(c["h2"]["cagr"],4), "spy", round(c["h2_spy"]["cagr"],4),
          "| mdd h1", round(c["h1"]["mdd"],3), "h2", round(c["h2"]["mdd"],3), "| holm", round(c["holm_p"],3), "p", round(c["p_full"],3), "gates", c["gates"])
print("cells PASS", sum(1 for c in R["cells"].values() if c["gates"]["PASS"]))
print("cells beating SPY CAGR in both halves:", sum(1 for c in R["cells"].values() if c["h1"]["cagr"]>c["h1_spy"]["cagr"] and c["h2"]["cagr"]>c["h2_spy"]["cagr"]))
print("WF cagr", round(R["wf"]["full"]["cagr"],4), "spy", round(R["wf"]["spy"]["cagr"],4), "| h1", round(R["wf"]["h1"]["cagr"],4), "vs", round(R["wf"]["h1_spy"]["cagr"],4), "| h2", round(R["wf"]["h2"]["cagr"],4), "vs", round(R["wf"]["h2_spy"]["cagr"],4))
print("WF bear", round(R["wf"]["bear"]["cell"],3), round(R["wf"]["bear"]["spy"],3))
print("WF log", R["wf_log"])
