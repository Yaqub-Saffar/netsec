# -*- coding: utf-8 -*-
"""build_dataset.py —— 把各轮样本与基线拼成训练用特征表（20241422 穆弈涵）

覆盖两类样本：
  - beacon 类：data/raw/S{n}/run{r}/conn.csv（S1..S4）
  - LOLBins：data/raw/lolbins/<name>/run{r}/conn.csv（bitsadmin / powershell / curl）

用法：python build_dataset.py --root ..
"""
import argparse
import csv
import os
import subprocess
import sys

BEACON_RUNS = [
    ("S1", "r02", "443"), ("S1", "x1", "443"), ("S1", "x2", "443"),
    ("S2", "r02", "443"), ("S2", "x1", "443"), ("S2", "x2", "443"),
    ("S3", "r06", "443"), ("S3", "x1", "443"), ("S3", "x2", "443"),
    ("S4", "r02", "4444"), ("S4", "x1", "4444"), ("S4", "x2", "4444"),
]
LOLBIN_RUNS = [
    ("bitsadmin", "k1"), ("bitsadmin", "k2"), ("bitsadmin", "k3"),
    ("powershell", "k1"), ("powershell", "k2"), ("powershell", "k3"),
    ("curl", "k1"), ("curl", "k2"), ("curl", "k3"),
]
TARGET = "192.168.72.129"
PY = sys.executable


def run(cmd):
    print("$", " ".join(cmd))
    subprocess.run(cmd, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="..")
    args = ap.parse_args()
    root = os.path.abspath(args.root)

    out = os.path.join(root, "results", "features_runs.csv")
    if os.path.exists(out):
        os.remove(out)

    for sample, run_name, port in BEACON_RUNS:
        conn = os.path.join(root, "data", "raw", sample, "run" + run_name, "conn.csv")
        if not os.path.exists(conn):
            print("skip missing:", conn)
            continue
        der = os.path.join(root, "data", "derived", "%s-%s" % (sample, run_name))
        run([PY, os.path.join(root, "scripts", "sessions.py"), "--input", conn, "--out-dir", der])
        run([PY, os.path.join(root, "scripts", "features.py"), "--dir", der,
             "--pos-target", TARGET, "--pos-port", port, "--out", out, "--append"])

    for name, run_name in LOLBIN_RUNS:
        conn = os.path.join(root, "data", "raw", "lolbins", name, "run" + run_name, "conn.csv")
        if not os.path.exists(conn):
            print("skip missing:", conn)
            continue
        der = os.path.join(root, "data", "derived", "lolbins-%s-%s" % (name, run_name))
        run([PY, os.path.join(root, "scripts", "sessions.py"), "--input", conn, "--out-dir", der])
        run([PY, os.path.join(root, "scripts", "features.py"), "--dir", der,
             "--pos-target", TARGET, "--pos-port", "8080", "--out", out, "--append"])

    files = [os.path.join(root, "results", "features_baseline.csv"), out]
    all_out = os.path.join(root, "results", "features_all.csv")
    first = True
    with open(all_out, "w", encoding="utf-8-sig", newline="") as fh_out:
        w = None
        for f in files:
            if not os.path.exists(f):
                continue
            with open(f, "r", encoding="utf-8-sig", newline="") as fh:
                rd = csv.DictReader(fh)
                if first:
                    w = csv.DictWriter(fh_out, fieldnames=rd.fieldnames)
                    w.writeheader()
                    first = False
                for row in rd:
                    # 负样本只用基线；样本轮次只保留其攻击会话
                    if row.get("process", "") in ("?", ""):
                        continue
                    if row.get("tag") != "baseline" and str(row.get("label")) != "1":
                        continue
                    w.writerow(row)
    print("合并完成:", all_out)


if __name__ == "__main__":
    main()
