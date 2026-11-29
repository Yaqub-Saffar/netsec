# -*- coding: utf-8 -*-
"""build_dataset.py —— 把各轮样本与基线拼成训练用特征表（20241422 穆弈涵）

流程：对每轮 -> sessions.py -> features.py（追加）-> 合并基线 -> features_all.csv
用法：python build_dataset.py --root ..
"""
import argparse
import csv
import os
import subprocess
import sys

RUNS = [
    ("S1", "r02", "443"), ("S1", "x1", "443"), ("S1", "x2", "443"),
    ("S2", "r02", "443"), ("S2", "x1", "443"), ("S2", "x2", "443"),
    ("S3", "r06", "443"), ("S3", "x1", "443"), ("S3", "x2", "443"),
    ("S4", "r02", "4444"), ("S4", "x1", "4444"), ("S4", "x2", "4444"),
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

    pos_out = os.path.join(root, "results", "features_runs.csv")
    if os.path.exists(pos_out):
        os.remove(pos_out)

    for sample, run_name, port in RUNS:
        conn = os.path.join(root, "data", "raw", sample, "run" + run_name, "conn.csv")
        if not os.path.exists(conn):
            print("skip missing:", conn)
            continue
        der = os.path.join(root, "data", "derived", "%s-%s" % (sample, run_name))
        run([PY, os.path.join(root, "scripts", "sessions.py"), "--input", conn, "--out-dir", der])
        run([PY, os.path.join(root, "scripts", "features.py"), "--dir", der,
             "--pos-target", TARGET, "--pos-port", port,
             "--out", pos_out, "--append"])

    # 合并：基线 + 各轮样本
    files = [os.path.join(root, "results", "features_baseline.csv"), pos_out]
    all_out = os.path.join(root, "results", "features_all.csv")
    first = True
    with open(all_out, "w", encoding="utf-8-sig", newline="") as out:
        w = None
        for f in files:
            if not os.path.exists(f):
                continue
            with open(f, "r", encoding="utf-8-sig", newline="") as fh:
                rd = csv.DictReader(fh)
                if first:
                    w = csv.DictWriter(out, fieldnames=rd.fieldnames)
                    w.writeheader()
                    first = False
                for row in rd:
                    # 剔除进程未知的会话（TIME_WAIT 抓不到 PID，是采集赝像）
                    if row.get("process", "") in ("?", ""):
                        continue
                    w.writerow(row)
    print("合并完成:", all_out)


if __name__ == "__main__":
    main()
