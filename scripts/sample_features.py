# -*- coding: utf-8 -*-
"""sample_features.py —— 把一轮样本的 conn.csv 算成一行特征（20241422 穆弈涵）

处理链：
  快照行 → 按本地端口分组（去重）→ 每组取最早时刻作为连接实例 → 会话内算特征

用法：
  python sample_features.py --root .. --sample S1 --run r02 --port 443 --target 192.168.72.129
  python sample_features.py --root .. --all        # 批量跑 S1..S4 的 r02

输出：results/samples_features.csv（追加写，含表头）
"""
import argparse
import csv
import os
import statistics as st
from collections import defaultdict
from datetime import datetime

WHITELIST = {"80", "443", "53", "123"}
SAMPLES = [("S1", "443"), ("S2", "443"), ("S3", "443"), ("S4", "4444")]
FIELDS = ["sample", "run", "target", "instances", "first", "last", "mean_interval_s",
          "sd_interval_s", "interval_cv", "duration_s", "conns_per_hour",
          "dst_whitelisted", "processes", "states", "missed"]


def parse_ts(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S.%f")


def analyse(csv_path, target, port, sample, run, expected=6):
    groups = defaultdict(list)
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["RemoteAddr"] != target or r["RemotePort"] != str(port):
                continue
            if r["State"] == "LISTENING":
                continue
            groups[r["LocalPort"]].append(r)

    inst = []
    for lport, lst in groups.items():
        lst.sort(key=lambda x: x["Time"])
        first_pid = next((x for x in lst if x["Pid"] not in ("0", "")), None)
        inst.append({
            "port": lport,
            "t": parse_ts(lst[0]["Time"]),
            "proc": first_pid["Process"] if first_pid else "?",
            "states": sorted(set(x["State"] for x in lst)),
        })
    inst.sort(key=lambda x: x["t"])

    times = [x["t"] for x in inst]
    diffs = [(times[i] - times[i - 1]).total_seconds() for i in range(1, len(times))]
    cv = (st.pstdev(diffs) / st.mean(diffs)) if len(diffs) >= 2 and st.mean(diffs) > 0 else ""
    dur = (times[-1] - times[0]).total_seconds() if len(times) > 1 else 0
    per_hour = round(len(inst) / (dur / 3600), 1) if dur > 0 else ""

    return {
        "sample": sample,
        "run": run,
        "target": "%s:%s" % (target, port),
        "instances": len(inst),
        "first": times[0].strftime("%H:%M:%S") if times else "",
        "last": times[-1].strftime("%H:%M:%S") if times else "",
        "mean_interval_s": round(st.mean(diffs), 2) if diffs else "",
        "sd_interval_s": round(st.pstdev(diffs), 2) if len(diffs) >= 2 else "",
        "interval_cv": round(cv, 4) if cv != "" else "",
        "duration_s": round(dur, 1),
        "conns_per_hour": per_hour,
        "dst_whitelisted": 1 if str(port) in WHITELIST else 0,
        "processes": ";".join(sorted(set(x["proc"] for x in inst))),
        "states": ";".join(sorted(set(s for x in inst for s in x["states"]))),
        "missed": max(0, expected - len(inst)),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="..")
    ap.add_argument("--sample")
    ap.add_argument("--run", default="r02")
    ap.add_argument("--port", default="443")
    ap.add_argument("--target", default="192.168.72.129")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    out = os.path.join(root, "results", "samples_features.csv")
    rows = []

    todo = SAMPLES if args.all else [(args.sample, args.port)]
    for sample, port in todo:
        path = os.path.join(root, "data", "raw", sample, "run" + args.run, "conn.csv")
        if not os.path.exists(path):
            print("skip (missing):", path)
            continue
        rows.append(analyse(path, args.target, port, sample, args.run))

    if not rows:
        print("no data")
        return

    exists = os.path.exists(out)
    with open(out, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if not exists:
            w.writeheader()
        w.writerows(rows)

    head = ["sample", "instances", "mean_interval_s", "interval_cv", "conns_per_hour",
            "dst_whitelisted", "processes", "missed"]
    print(" | ".join(head))
    for r in rows:
        print(" | ".join(str(r[h]) for h in head))
    print("\nsaved:", out)


if __name__ == "__main__":
    main()
