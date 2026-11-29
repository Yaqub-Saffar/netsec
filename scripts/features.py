# -*- coding: utf-8 -*-
"""features.py —— 把会话表算成 6 个特征（20241422 穆弈涵）

输入：sessions.py 产出的 sessions.csv 与 instances.csv
输出：results/features.csv（一行一个会话）

6 个特征：
  F1 interval_cv        会话内相邻连接实例起始时间差的变异系数
  F2 dst_whitelisted    远端端口是否在白名单（80/443/53/123）
  F3 path_in_system32   进程路径是否在 C:\\Windows\\System32\\
  F4 parent_is_services 父进程是否为 services.exe
  F5 name_matches_path  系统进程名是否出现在非系统目录（伪装检测）
  F6 conns_per_hour     会话每小时连接数

标签规则：只有「连到指定靶机:端口」且 tag 以 S 开头的会话才算异常（label=1），
          同一轮里的其它后台流量算正常（label=0）。这样正负样本来自同一次采集，
          避免「不同时间段的流量差异」被误学成攻击特征。

用法：
  python features.py --dir ..\\data\\derived\\S3-r05 --pos-target 192.168.72.129 --pos-port 443 --out ..\\results\\features.csv
  python features.py --dir ..\\data\\derived\\baseline --pos-target 192.168.72.129 --pos-port 443 --out ..\\results\\features.csv --append
"""
import argparse
import csv
import os
import statistics as st
from collections import defaultdict
from datetime import datetime

WHITELIST = {"80", "443", "53", "123"}
SYSTEM_NAMES = {"svchost", "lsass", "services", "csrss", "winlogon", "smss", "explorer"}
FIELDS = ["session_id", "label", "interval_cv", "dst_whitelisted", "path_in_system32",
          "parent_is_services", "name_matches_path", "conns_per_hour",
          "path_known", "parent_known", "n_instances", "duration_s", "process",
          "remote_port", "tag", "source"]


def load_csv(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def is_system32(path):
    p = (path or "").lower().replace("/", "\\")
    return p.startswith("c:\\windows\\system32\\")


def compute(sessions, instances, label_override, pos_target, pos_port):
    by_sid = defaultdict(list)
    for i in instances:
        by_sid[i["session_id"]].append(i)

    rows = []
    for s in sessions:
        inst = sorted(by_sid.get(s["session_id"], []), key=lambda x: x["t_start"])
        times = [i["t_start"] for i in inst]

        cv = ""
        if len(times) >= 3:
            ts = [datetime.strptime(t, "%Y-%m-%d %H:%M:%S.%f") for t in times]
            diffs = [(ts[k + 1] - ts[k]).total_seconds() for k in range(len(ts) - 1)]
            diffs = [d for d in diffs if d > 0]
            if len(diffs) >= 2 and st.mean(diffs) > 0:
                cv = round(st.pstdev(diffs) / st.mean(diffs), 4)

        dur = float(s["duration_s"] or 0)
        n = int(s["n_instances"])
        per_hour = round(n / (max(dur, 60) / 3600.0), 1)

        port = str(s["remote_port"])
        path = s.get("path") or ""
        parent = (s.get("parent_name") or "").lower().replace(".exe", "")
        base = os.path.basename(path).lower().replace(".exe", "") if path else ""

        in_sys32 = 1 if is_system32(path) else 0
        path_known = 1 if path else 0
        parent_known = 1 if parent else 0
        parent_services = 1 if parent == "services" else 0
        # 路径取不到时无法判断是否伪装，按「不怀疑」处理（记 1），避免误伤系统进程
        if not path_known:
            name_ok = 1
        elif base in SYSTEM_NAMES:
            name_ok = 1 if in_sys32 else 0
        else:
            name_ok = 1

        is_attack = bool(pos_target) and s["remote_addr"] == pos_target and port == str(pos_port)
        if label_override is not None:
            label = label_override
        else:
            label = 1 if (is_attack and str(s["tag"]).upper().startswith("S")) else 0

        rows.append({
            "session_id": s["session_id"],
            "label": label,
            "interval_cv": cv,
            "dst_whitelisted": 1 if port in WHITELIST else 0,
            "path_in_system32": in_sys32,
            "parent_is_services": parent_services,
            "name_matches_path": name_ok,
            "conns_per_hour": per_hour,
            "path_known": path_known,
            "parent_known": parent_known,
            "n_instances": n,
            "duration_s": dur,
            "process": s["process"],
            "remote_port": port,
            "tag": s["tag"],
            "source": s["source"],
        })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="sessions.py 的输出目录")
    ap.add_argument("--out", required=True)
    ap.add_argument("--pos-target", default=None)
    ap.add_argument("--pos-port", default=None)
    ap.add_argument("--label", type=int, default=None)
    ap.add_argument("--append", action="store_true")
    args = ap.parse_args()

    sessions = load_csv(os.path.join(args.dir, "sessions.csv"))
    instances = load_csv(os.path.join(args.dir, "instances.csv"))
    rows = compute(sessions, instances, args.label, args.pos_target, args.pos_port)

    exists = os.path.exists(args.out)
    with open(args.out, "a" if args.append else "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        if not (args.append and exists):
            w.writeheader()
        w.writerows(rows)

    print("会话数: %d" % len(rows))
    print("  异常(label=1): %d" % sum(1 for r in rows if r["label"] == 1))
    print("  有 CV:        %d" % sum(1 for r in rows if r["interval_cv"] != ""))
    print("  有路径:       %d" % sum(1 for r in rows if r["path_known"]))
    print("输出: %s" % args.out)


if __name__ == "__main__":
    main()
