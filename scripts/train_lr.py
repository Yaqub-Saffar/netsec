# -*- coding: utf-8 -*-
"""train_lr.py —— 从零实现的逻辑回归 + 留一样本交叉验证（20241422 穆弈涵）

为什么自己写：老师会问「这行代码在干什么」，自己写 60 行能逐行解释；
最后可以用 sklearn 跑一遍对照，证明实现正确。

流程：
  1. 读 features.csv
  2. 按 dataset_split 划分训练/测试（负样本不重叠）
  3. 每个样本轮次留出一次，训练后在该轮 + 测试基线上评估
  4. 输出每折指标、平均指标、全量权重

用法：
  python train_lr.py --input ..\\results\\features_all.csv --out ..\\results\\lr_report.txt
"""
import argparse
import csv
import math
import os
import random
import statistics as st
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dataset_split import split  # noqa: E402

FEATURES = ["interval_cv", "dst_whitelisted", "path_in_system32",
            "parent_is_services", "name_matches_path", "conns_per_hour"]


def load(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def vectorize(rows):
    """缺失值用该列中位数填充。"""
    cols = defaultdict(list)
    for r in rows:
        for f in FEATURES:
            v = r.get(f, "")
            if v != "":
                try:
                    cols[f].append(float(v))
                except ValueError:
                    pass
    med = {f: (st.median(v) if v else 0.0) for f, v in cols.items()}

    X = []
    for r in rows:
        x = []
        for f in FEATURES:
            v = r.get(f, "")
            try:
                x.append(float(v))
            except (TypeError, ValueError):
                x.append(med[f])
        X.append(x)
    y = [1.0 if str(r["label"]) == "1" else 0.0 for r in rows]
    return X, y


def standardize(X):
    n, d = len(X), len(X[0])
    mu = [sum(X[i][j] for i in range(n)) / n for j in range(d)]
    sd = []
    for j in range(d):
        var = sum((X[i][j] - mu[j]) ** 2 for i in range(n)) / n
        sd.append(math.sqrt(var) if var > 0 else 1.0)
    return [[(X[i][j] - mu[j]) / sd[j] for j in range(d)] for i in range(n)], mu, sd


def sigmoid(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def train(X, y, lr=0.1, epochs=3000, l2=0.01, pos_weight=8.0):
    n, d = len(X), len(X[0])
    w = [0.0] * d
    b = 0.0
    for _ in range(epochs):
        gw = [0.0] * d
        gb = 0.0
        for i in range(n):
            p = sigmoid(sum(w[j] * X[i][j] for j in range(d)) + b)
            cw = pos_weight if y[i] == 1 else 1.0
            err = (p - y[i]) * cw
            for j in range(d):
                gw[j] += err * X[i][j]
            gb += err
        for j in range(d):
            w[j] -= lr * (gw[j] / n + l2 * w[j])
        b -= lr * gb / n
    return w, b


def predict(X, w, b):
    return [sigmoid(sum(w[j] * x[j] for j in range(len(w))) + b) for x in X]


def metrics(y, p, thr=0.45):
    tp = sum(1 for a, b in zip(y, p) if a == 1 and b >= thr)
    fp = sum(1 for a, b in zip(y, p) if a == 0 and b >= thr)
    tn = sum(1 for a, b in zip(y, p) if a == 0 and b < thr)
    fn = sum(1 for a, b in zip(y, p) if a == 1 and b < thr)
    tpr = tp / (tp + fn) if (tp + fn) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    f1 = 2 * prec * tpr / (prec + tpr) if (prec + tpr) else 0.0
    return tp, fp, tn, fn, tpr, fpr, prec, f1


def fit_eval(train_rows, test_rows, thr=0.45):
    Xtr, ytr = vectorize(train_rows)
    Xte_raw, yte = vectorize(test_rows)
    Xtr_s, mu, sd = standardize(Xtr)
    Xte = [[(Xte_raw[i][j] - mu[j]) / sd[j] for j in range(len(mu))] for i in range(len(Xte_raw))]
    w, b = train(Xtr_s, ytr)
    p = predict(Xte, w, b)
    return metrics(yte, p, thr), p, yte, w, b, (mu, sd)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--thr", type=float, default=0.45)
    args = ap.parse_args()

    random.seed(args.seed)
    rows = load(args.input)
    tags = sorted({r["tag"] for r in rows if str(r["tag"]).upper().startswith("S")})

    lines = ["=== 逻辑回归（从零实现） ===",
             "样本数: %d，其中异常 %d" % (len(rows), sum(1 for r in rows if str(r["label"]) == "1")),
             "按样本留一：%s" % ", ".join(tags), ""]

    folds = []
    for held in tags:
        train_rows, test_rows = split(rows, held, args.seed)
        m, p, yte, w, b, _ = fit_eval(train_rows, test_rows, args.thr)
        folds.append(m)
        lines.append("留出 %-8s 训练=%d 测试=%d | TP=%d FP=%d FN=%d TPR=%.3f FPR=%.4f P=%.3f F1=%.3f" % (
            held, len(train_rows), len(test_rows), m[0], m[1], m[3], m[4], m[5], m[6], m[7]))

    avg = [sum(f[i] for f in folds) / len(folds) for i in (4, 5, 6, 7)]
    lines.append("")
    lines.append("平均: TPR=%.3f FPR=%.4f P=%.3f F1=%.3f" % tuple(avg))

    Xall, yall = vectorize(rows)
    Xs, mu, sd = standardize(Xall)
    w, b = train(Xs, yall)
    lines.append("")
    lines.append("=== 全量训练后的权重（标准化空间） ===")
    for f, wi in zip(FEATURES, w):
        lines.append("  %-20s %+.4f" % (f, wi))
    lines.append("  %-20s %+.4f" % ("bias", b))

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    open(args.out, "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
