# -*- coding: utf-8 -*-
"""train_lr.py —— 从零实现的逻辑回归 + 留一样本交叉验证（20241422 穆弈涵）

为什么自己写：老师会问「这行代码在干什么」，自己写 60 行能逐行解释；
最后再用 sklearn 跑一遍对照，证明实现正确。

流程：
  1. 读 features.csv
  2. 特征标准化（均值/标准差）
  3. 按「样本来源」留一：S1 留出 → 用 S2/S3/S4 + 全部正常样本训练 → 在 S1 + 正常样本上测
  4. 输出每折指标、平均指标、最终权重

用法：
  python train_lr.py --input ..\\results\\features_all.csv --out ..\\results\\lr_report.txt
"""
import argparse
import csv
import math
import os
import random
import statistics as st
from collections import defaultdict

FEATURES = ["interval_cv", "dst_whitelisted", "path_in_system32",
            "parent_is_services", "name_matches_path", "conns_per_hour"]


def load(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def vectorize(rows):
    """缺失值用该列中位数填充；返回 X, y, 以及每列的均值/标准差。"""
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
    Xs = [[(X[i][j] - mu[j]) / sd[j] for j in range(d)] for i in range(n)]
    return Xs, mu, sd


def sigmoid(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def train(X, y, lr=0.1, epochs=3000, l2=0.01, class_weight=20.0):
    n, d = len(X), len(X[0])
    w = [0.0] * d
    b = 0.0
    for _ in range(epochs):
        gw = [0.0] * d
        gb = 0.0
        for i in range(n):
            p = sigmoid(sum(w[j] * X[i][j] for j in range(d)) + b)
            cw = class_weight if y[i] == 1 else 1.0   # 正样本少，给更高权重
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


def metrics(y, p, thr=0.5):
    tp = sum(1 for a, b in zip(y, p) if a == 1 and b >= thr)
    fp = sum(1 for a, b in zip(y, p) if a == 0 and b >= thr)
    tn = sum(1 for a, b in zip(y, p) if a == 0 and b < thr)
    fn = sum(1 for a, b in zip(y, p) if a == 1 and b < thr)
    tpr = tp / (tp + fn) if (tp + fn) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    f1 = 2 * prec * tpr / (prec + tpr) if (prec + tpr) else 0.0
    return tp, fp, tn, fn, tpr, fpr, prec, f1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    random.seed(args.seed)
    rows = load(args.input)
    samples = sorted({r["tag"] for r in rows if str(r["tag"]).upper().startswith("S")})

    lines = []
    lines.append("=== 逻辑回归（从零实现） ===")
    lines.append("样本数: %d，其中异常 %d" % (len(rows), sum(1 for r in rows if str(r["label"]) == "1")))
    lines.append("按样本留一：%s" % ", ".join(samples))
    lines.append("")

    fold_results = []
    for held in samples:
        train_rows = [r for r in rows if r["tag"] != held]
        test_rows = [r for r in rows if r["tag"] == held or str(r["label"]) == "0"]
        # 测试集里负样本过多时随机抽样，保持可解释
        neg = [r for r in test_rows if str(r["label"]) == "0"]
        pos = [r for r in test_rows if str(r["label"]) == "1"]
        if len(neg) > 200:
            neg = random.sample(neg, 200)
        test_rows = pos + neg

        Xtr_raw, ytr = vectorize(train_rows)
        Xte_raw, yte = vectorize(test_rows)
        Xtr, mu, sd = standardize(Xtr_raw)
        Xte = [[(Xte_raw[i][j] - mu[j]) / sd[j] for j in range(len(mu))] for i in range(len(Xte_raw))]

        w, b = train(Xtr, ytr)
        p = predict(Xte, w, b)
        tp, fp, tn, fn, tpr, fpr, prec, f1 = metrics(yte, p)
        fold_results.append((held, tp, fp, fn, tpr, fpr, prec, f1))
        lines.append("留出 %s: TP=%d FP=%d FN=%d | TPR=%.3f FPR=%.4f P=%.3f F1=%.3f" % (
            held, tp, fp, fn, tpr, fpr, prec, f1))

    lines.append("")
    avg = [sum(r[i] for r in fold_results) / len(fold_results) for i in (4, 5, 6, 7)]
    lines.append("平均: TPR=%.3f FPR=%.4f P=%.3f F1=%.3f" % tuple(avg))

    # 全量训练一次，输出权重
    Xall, yall = vectorize(rows)
    Xs, mu, sd = standardize(Xall)
    w, b = train(Xs, yall)
    lines.append("")
    lines.append("=== 全量训练后的权重（标准化空间） ===")
    for f, wi in zip(FEATURES, w):
        lines.append("  %-20s %+.4f" % (f, wi))
    lines.append("  %-20s %+.4f" % ("bias", b))
    lines.append("")
    lines.append("原始均值: " + ", ".join("%s=%.3f" % (f, m) for f, m in zip(FEATURES, mu)))
    lines.append("原始标准差: " + ", ".join("%s=%.3f" % (f, s) for f, s in zip(FEATURES, sd)))

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    open(args.out, "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))
    print("\n输出:", args.out)


if __name__ == "__main__":
    main()
