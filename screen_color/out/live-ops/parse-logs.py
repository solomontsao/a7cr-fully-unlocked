#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
V4 live-ops 状态摘要器（只读；不写相机、不改任何 out JSON）。

读取 CP/AP 真机 out 目录里的 *-result.json 与各 step JSON，打印每一步的
PASS/FAIL、关键 sha 与「下一步该做什么」。可作为每个脚本结尾的摘要，也可独立运行：

    /usr/local/bin/python3 parse-logs.py
"""
import json
import os

WS = "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"
SCP = os.path.join(WS, "work", "screencolor-port", "round7")
CP_OUT = os.path.join(SCP, "v3", "cp-driver", "out", "v3-cponly-v4-run1")
AP_OUT = os.path.join(SCP, "v4", "stage2", "out", "v4-ap-install-1")
LIVE = os.path.join(SCP, "v4", "out", "live-ops")

# 关键 sha（来自 RUNBOOK / manifest，用于「期望」列）
SHA = {
    "cp_cand": "7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7",
    "cp_stock": "7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306",
    "apfw_cand": "26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2",
    "apfw_stock": "10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a",
    "en_cand": "818879236d9388a51640ac121fc4a88320f42ea9c949a7e7772306486215e2f7",
    "en_stock": "1474d39e6190b2c1117fc38ada8516ce47794e41f4f9d123e61a03cc422852cd",
    "zh_cand": "37e982c881ae0550776750c57ee7073846c404bb2af6b9f30f1321233c175cb4",
    "zh_stock": "64530df894a14221e37ec8bb5917c2241801b492a703a976a16144789621e482",
}

CP_STEPS = [
    ("write", "cponly-write.json"),
    ("wbi_drop", "cponly-wbi-drop.json"),
    ("verify", "cponly-verify.json"),
    ("rollback", "cponly-rollback.json"),
    ("rollback_wbi_drop", "cponly-rollback-wbi-drop.json"),
    ("rollback_verify", "cponly-rollback-verify.json"),
]

AP_STEPS = [
    ("write", "s2-write.json"),
    ("wbi_drop", "s2-wbi-drop.json"),
    ("verify", "s2-verify.json"),
    ("rollback", "s2-rollback.json"),
    ("rollback_wbi_drop", "s2-rollback-wbi-drop.json"),
    ("rollback_verify", "s2-rollback-verify.json"),
]


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def short(s):
    if not s or not isinstance(s, str):
        return "-"
    return s[:16] + "…"


def step_row(out, name, fname):
    d = load(os.path.join(out, fname))
    if d is None:
        return name, "-", "-", "-"
    status = d.get("status", "?")
    reason = d.get("stop_reason", "-")
    if status == "PASS":
        reason = "-"
    rb = d.get("readback") or {}
    sha = rb.get("sha256") or "-"
    return name, status, reason, sha


def cp_readback_sha():
    # 从最新一个带 readback.sha256 的 step JSON 取当前 /cp 读回
    for _name, fname in reversed(CP_STEPS):
        d = load(os.path.join(CP_OUT, fname))
        if d and (d.get("readback") or {}).get("sha256"):
            return d["readback"]["sha256"]
    return None


def ap_readback_shas():
    # 从最新一个带 readback.targets 的 step JSON 取三件读回 sha
    targets = None
    for _name, fname in reversed(AP_STEPS):
        d = load(os.path.join(AP_OUT, fname))
        if d and (d.get("readback") or {}).get("targets"):
            targets = d["readback"]["targets"]
            break
    if not targets:
        return {}
    out = {}
    for t in ("appfw", "uxc_en", "uxc_zh"):
        td = targets.get(t) or {}
        out[t] = td.get("sha256")
    return out


def verdict_of(out, result_name):
    d = load(os.path.join(out, result_name))
    if not d:
        return None, None, None
    return d.get("verdict"), d.get("final_state"), d.get("step_status")


def next_step():
    cpw = load(os.path.join(CP_OUT, "cponly-write.json"))
    cpv = load(os.path.join(CP_OUT, "cponly-verify.json"))
    cpr = load(os.path.join(CP_OUT, "cponly-rollback.json"))
    cprv = load(os.path.join(CP_OUT, "cponly-rollback-verify.json"))
    s2w = load(os.path.join(AP_OUT, "s2-write.json"))
    s2v = load(os.path.join(AP_OUT, "s2-verify.json"))
    s2r = load(os.path.join(AP_OUT, "s2-rollback.json"))
    s2rv = load(os.path.join(AP_OUT, "s2-rollback-verify.json"))

    def st(d):
        return d.get("status") if d else None

    if cpw is None:
        return "1) run 01-cp-write.sh"
    if st(cpw) != "PASS":
        return f"CP write NOT PASS ({cpw.get('stop_reason')}) — STOP; inspect cponly-write.json"
    if cpv is None:
        return "cold boot #1, then run 02-cp-verify.sh"
    if st(cpv) != "PASS":
        return f"CP verify NOT PASS ({cpv.get('stop_reason')}) — STOP; do NOT enter AP install"
    if s2w is None:
        return "run 03-ap-write.sh"
    if st(s2w) != "PASS":
        return f"AP write NOT PASS ({s2w.get('stop_reason')}) — STOP; inspect s2-write.json (WBI timeout -> wbi-drop-write.sh ap)"
    if s2v is None:
        return "cold boot #2, then run 04-ap-verify.sh"
    if st(s2v) != "PASS":
        return f"AP verify NOT PASS ({s2v.get('stop_reason')}) — STOP; rollback AP (05-ap-rollback.sh)"
    if s2r is None:
        return "menu test (manual; see LIVE-OPS.md §menu), then run 05-ap-rollback.sh"
    if st(s2r) != "PASS":
        return f"AP rollback NOT PASS ({s2r.get('stop_reason')}) — STOP (WBI timeout -> wbi-drop-rollback.sh ap)"
    if s2rv is None:
        return "cold boot #3, then run 06-ap-rollback-verify.sh"
    if st(s2rv) != "PASS":
        return f"AP rollback-verify NOT PASS ({s2rv.get('stop_reason')}) — STOP (read-only evidence)"
    if cpr is None:
        return "run 07-cp-rollback.sh"
    if st(cpr) != "PASS":
        return f"CP rollback NOT PASS ({cpr.get('stop_reason')}) — STOP (WBI timeout -> wbi-drop-rollback.sh cp)"
    if cprv is None:
        return "cold boot #4, then run 08-cp-rollback-verify.sh"
    if st(cprv) != "PASS":
        return f"CP rollback-verify NOT PASS ({cprv.get('stop_reason')}) — STOP (read-only evidence)"
    return "DONE: CP+AP stock confirmed — re-run precheck.sh (read-only) to double-check"


def print_section(title, out, steps, result_name):
    print("=" * 78)
    print(title)
    print("=" * 78)
    for name, fname in steps:
        nm, status, reason, sha = step_row(out, name, fname)
        flag = {"PASS": "PASS", "FAIL": "FAIL", "-": "  -", "?": "  ?"}.get(status, status)
        line = f"  {nm:<20} {flag:<6}"
        if reason != "-":
            line += f" reason={reason}"
        if sha != "-":
            line += f" sha={short(sha)}"
        print(line)
    verdict, final_state, step_status = verdict_of(out, result_name)
    if verdict:
        print(f"  >>> result.json verdict={verdict} final_state={final_state}")
        if step_status:
            print(f"      step_status={json.dumps(step_status, ensure_ascii=False)}")


def main():
    print("V4 live-ops status —", __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S %Z"))
    print(f"CP out: {CP_OUT}")
    print(f"AP out: {AP_OUT}")

    print_section("CP V3 (cpapp 7e6b3763… -> 7ae3e710…)", CP_OUT, CP_STEPS, "cponly-result.json")
    cp_rb = cp_readback_sha()
    if cp_rb:
        exp = "candidate" if cp_rb == SHA["cp_cand"] else ("stock" if cp_rb == SHA["cp_stock"] else "UNKNOWN")
        print(f"  current /cp readback: {short(cp_rb)}  ({exp})")

    print_section("AP V4 (appFw 26ca5183… + _f EN/ZH)", AP_OUT, AP_STEPS, "s2-result.json")
    rb = ap_readback_shas()
    if rb:
        rows = [
            ("appFw", rb.get("appfw"), SHA["apfw_stock"], SHA["apfw_cand"]),
            ("_f EN", rb.get("uxc_en"), SHA["en_stock"], SHA["en_cand"]),
            ("_f ZH", rb.get("uxc_zh"), SHA["zh_stock"], SHA["zh_cand"]),
        ]
        for label, cur, stock, cand in rows:
            if cur is None:
                continue
            state = "candidate" if cur == cand else ("stock" if cur == stock else "UNKNOWN")
            print(f"  {label:<7} readback: {short(cur)}  ({state})")

    print("=" * 78)
    print("关键 sha 期望：")
    print(f"  CP   stock {short(SHA['cp_stock'])}  candidate {short(SHA['cp_cand'])}")
    print(f"  appFw stock {short(SHA['apfw_stock'])}  candidate {short(SHA['apfw_cand'])}")
    print(f"  _f EN stock {short(SHA['en_stock'])}  candidate {short(SHA['en_cand'])}")
    print(f"  _f ZH stock {short(SHA['zh_stock'])}  candidate {short(SHA['zh_cand'])}")
    print("-" * 78)
    print("NEXT:", next_step())


if __name__ == "__main__":
    main()
