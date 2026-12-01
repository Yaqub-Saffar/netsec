# -*- coding: utf-8 -*-
"""detect_rules.py —— 三版规则检测器（20241422 穆弈涵）

D1：实验四那套人工判据的脚本化版本
    高频（conns_per_hour >= 30）且目标端口不在白名单
D2：D1 + 间隔规律（interval_cv < 0.1）
D3：D2 + 身份校验（系统进程名却不在 System32 / 父进程不是 services）

输入：features.csv（features.py 产出）
输出：results/rule_hits.csv（每个会话一行，含三版规则命中情况）

用法：
  python detect_rules.py --input ..\\results\\features_all.csv --out ..\\results\\rule_hits.csv
"""
import argparse
import csv
import os
import statistics as st

SYSTEM_NAMES = {"svchost", "lsass", "services", "csrss", "winlogon", "smss", "explorer"}
WHITELIST = {"80", "443", "53", "123"}


def num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def load(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def rule_d1(r):
    """高频 + 非白名单端口（实验四判据的量化版）。"""
    return num(r["conns_per_hour"]) >= 30 and str(r["remote_port"]) not in WHITELIST


def rule_d2(r):
    """D1 之外，再加「间隔极其规律」。CV 缺失时视为不满足。"""
    if r["interval_cv"] == "":
        return False
    return rule_d1(r) or (num(r["interval_cv"]) < 0.1 and str(r["remote_port"]) not in WHITELIST)


def rule_d3(r):
    """D2 之外，再加身份校验：系统进程名不在 System32，或父进程不是 services。"""
    if rule_d2(r):
        return True
    base = os.path.basename(str(r.get("process", "")).lower())
    if base in SYSTEM_NAMES:
        if str(r["name_matches_path"]) == "0":
            return True
        if str(r["parent_is_services"]) == "0" and str(r["path_known"]) == "1":
            return True
    return False


def metrics(rows, pred):
    tp = sum(1 for r, p in zip(rows, pred) if p == 1 and str(r["label"]) == "1")
    fp = sum(1 for r, p in zip(rows, pred) if p == 1 and str(r["label"]) == "0")
    tn = sum(1 for r, p in zip(rows, pred) if p == 0 and str(r["label"]) == "0")
    fn = sum(1 for r, p in zip(rows, pred) if p == 0 and str(r["label"]) == "1")
    tpr = tp / (tp + fn) if (tp + fn) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    f1 = 2 * prec * tpr / (prec + tpr) if (prec + tpr) else 0.0
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn,
            "tpr": round(tpr, 4), "fpr": round(fpr, 4),
            "precision": round(prec, 4), "f1": round(f1, 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    rows = load(args.input)
    d1 = [1 if rule_d1(r) else 0 for r in rows]
    d2 = [1 if rule_d2(r) else 0 for r in rows]
    d3 = [1 if rule_d3(r) else 0 for r in rows]

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["session_id", "label", "process", "remote_port", "interval_cv",
                    "conns_per_hour", "path_in_system32", "parent_is_services",
                    "name_matches_path", "D1", "D2", "D3"])
        for r, a, b, c in zip(rows, d1, d2, d3):
            w.writerow([r["session_id"], r["label"], r["process"], r["remote_port"],
                        r["interval_cv"], r["conns_per_hour"], r["path_in_system32"],
                        r["parent_is_services"], r["name_matches_path"], a, b, c])

    print("会话数: %d（异常 %d / 正常 %d）" % (
        len(rows), sum(1 for r in rows if str(r["label"]) == "1"),
        sum(1 for r in rows if str(r["label"]) == "0")))
    for name, pred in (("D1", d1), ("D2", d2), ("D3", d3)):
        m = metrics(rows, pred)
        print("%s: TP=%d FP=%d FN=%d | TPR=%.3f FPR=%.4f P=%.3f F1=%.3f" % (
            name, m["tp"], m["fp"], m["fn"], m["tpr"], m["fpr"], m["precision"], m["f1"]))
    print("输出: %s" % args.out)


if __name__ == "__main__":
    main()
