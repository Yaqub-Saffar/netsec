# -*- coding: utf-8 -*-
"""sessions.py —— 把连接快照还原成「连接实例」和「会话」（20241422 穆弈涵）

输入：collect-netstat.ps1 生成的 conn.csv（快照）
处理：
  1. 过滤 LISTEN / 回环 / 无效远端
  2. 按 (本地端口, 远端, 协议) 合并同一连接的多次快照 → 连接实例
  3. 进程归属：组内第一个 PID 非 0 的行（TIME_WAIT 行的 PID 是 0）
  4. 按 (进程, 远端) 与 5 分钟窗口切分 → 会话，并给每个实例打上 session_id

输出：
  <out-dir>/instances.csv
  <out-dir>/sessions.csv

用法：
  python sessions.py --input ..\\data\\raw\\S3\\runr05\\conn.csv --out-dir ..\\data\\derived\\S3-r05
"""
import argparse
import csv
import ipaddress
import os
from collections import defaultdict
from datetime import datetime

FIELDS_INST = ["inst_id", "session_id", "pid", "process", "proto", "local_port",
               "remote_addr", "remote_port", "t_start", "t_end", "seen", "states",
               "path", "parent_pid", "parent_name", "tag", "source"]
FIELDS_SESS = ["session_id", "process", "remote_addr", "remote_port", "n_instances",
               "t_start", "t_end", "duration_s", "path", "parent_name", "tag", "source"]

WINDOW_S = 300  # 5 分钟切窗


def parse_ts(s):
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError("bad timestamp: %s" % s)


def is_loopback(addr):
    try:
        return ipaddress.ip_address(addr).is_loopback
    except ValueError:
        return addr in ("::1", "localhost")


def load(conn_csv):
    rows, skipped = [], {"listen": 0, "loopback": 0, "invalid": 0}
    with open(conn_csv, "r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r.get("State") == "LISTENING":
                skipped["listen"] += 1
                continue
            addr, port = r.get("RemoteAddr", ""), r.get("RemotePort", "")
            if not addr or not port or port == "0" or addr in ("0.0.0.0", "::"):
                skipped["invalid"] += 1
                continue
            if is_loopback(addr):
                skipped["loopback"] += 1
                continue
            rows.append(r)
    return rows, skipped


def build_instances(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[(r["LocalAddr"], r["LocalPort"], r["RemoteAddr"], r["RemotePort"], r.get("Proto", ""))].append(r)

    instances = []
    for key, lst in groups.items():
        lst.sort(key=lambda x: x["Time"])
        known = (next((x for x in lst if x["Pid"] not in ("0", "", None) and x.get("Process") not in ("?", "")), None)
                 or next((x for x in lst if x["Pid"] not in ("0", "", None)), None))
        withpath = next((x for x in lst if x.get("Path")), None)
        instances.append({
            "inst_id": "-".join([key[1], key[2], key[3], key[4]]),
            "session_id": "",
            "pid": known["Pid"] if known else "0",
            "process": known["Process"] if known else "?",
            "proto": key[4],
            "local_port": key[1],
            "remote_addr": key[2],
            "remote_port": key[3],
            "t_start": parse_ts(lst[0]["Time"]),
            "t_end": parse_ts(lst[-1]["Time"]),
            "seen": len(lst),
            "states": ";".join(sorted(set(x["State"] for x in lst if x["State"]))),
            "path": withpath["Path"] if withpath else "",
            "parent_pid": known.get("ParentPid", "") if known else "",
            "parent_name": known.get("ParentName", "") if known else "",
            "tag": lst[0].get("Tag", ""),
            "source": lst[0].get("Tag", ""),
        })
    instances.sort(key=lambda x: x["t_start"])
    return instances


def build_sessions(instances):
    groups = defaultdict(list)
    for i in instances:
        groups[(i["process"], i["remote_addr"], i["remote_port"])].append(i)

    out = []
    for (proc, addr, port), lst in groups.items():
        lst.sort(key=lambda x: x["t_start"])
        cur = [lst[0]]
        for x in lst[1:]:
            if (x["t_start"] - cur[-1]["t_start"]).total_seconds() > WINDOW_S:
                out.append((proc, addr, port, cur))
                cur = [x]
            else:
                cur.append(x)
        out.append((proc, addr, port, cur))

    sessions = []
    for proc, addr, port, lst in out:
        sid = "%s|%s:%s|%s" % (proc, addr, port, lst[0]["t_start"].strftime("%Y%m%d%H%M%S"))
        t0, t1 = lst[0]["t_start"], lst[-1]["t_end"]
        for i in lst:
            i["session_id"] = sid
        withpath = next((i for i in lst if i["path"]), None)
        sessions.append({
            "session_id": sid,
            "process": proc,
            "remote_addr": addr,
            "remote_port": port,
            "n_instances": len(lst),
            "t_start": t0.strftime("%Y-%m-%d %H:%M:%S"),
            "t_end": t1.strftime("%Y-%m-%d %H:%M:%S"),
            "duration_s": round((t1 - t0).total_seconds(), 1),
            "path": withpath["path"] if withpath else "",
            "parent_name": lst[0]["parent_name"],
            "tag": lst[0]["tag"],
            "source": lst[0]["source"],
        })
    sessions.sort(key=lambda x: x["t_start"])
    return sessions


def write_csv(path, fields, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            rr = dict(r)
            for k in ("t_start", "t_end"):
                if isinstance(rr.get(k), datetime):
                    rr[k] = rr[k].strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            w.writerow(rr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    rows, skipped = load(args.input)
    instances = build_instances(rows)
    sessions = build_sessions(instances)

    os.makedirs(args.out_dir, exist_ok=True)
    write_csv(os.path.join(args.out_dir, "instances.csv"), FIELDS_INST, instances)
    write_csv(os.path.join(args.out_dir, "sessions.csv"), FIELDS_SESS, sessions)

    print("读取行数: %d" % (len(rows) + sum(skipped.values())))
    print("  跳过 LISTEN: %d / 回环: %d / 无效: %d" % (skipped["listen"], skipped["loopback"], skipped["invalid"]))
    print("连接实例: %d" % len(instances))
    print("会话:     %d" % len(sessions))
    print("输出:     %s" % args.out_dir)


if __name__ == "__main__":
    main()
