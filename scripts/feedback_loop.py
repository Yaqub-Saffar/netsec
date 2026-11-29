# -*- coding: utf-8 -*-
"""feedback_loop.py —— 误报回流重训（20241422 穆弈涵）

模拟商用检测系统的闭环：
  1. 训练 LR，在测试集上评估（测试基线是训练基线之外的 30%，二者不重叠）
  2. 挑出被误判为异常的正常样本（误报），视为「人工确认后打上正常标签」
  3. 把这些样本加入训练集，重新训练（LR-v2）
  4. 在同一测试集上再评估，比较 FPR 与 TPR

用法：python feedback_loop.py --input ..\\results\\features_all.csv --out ..\\results\\feedback_loop.txt
"""
import argparse
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dataset_split import split  # noqa: E402
from train_lr import fit_eval, load  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--thr", type=float, default=0.45)
    ap.add_argument("--max-fp", type=int, default=5)
    args = ap.parse_args()
    random.seed(args.seed)

    rows = load(args.input)
    tags = sorted({r["tag"] for r in rows if str(r["tag"]).upper().startswith("S")})

    lines = ["=== 误报回流重训（留一样本，负样本不重叠） ===", ""]
    before, after = [], []

    for held in tags:
        train_rows, test_rows = split(rows, held, args.seed)
        m1, p1, yte, w1, b1, _ = fit_eval(train_rows, test_rows, args.thr)

        fps = [r for r, pr in zip(test_rows, p1) if str(r["label"]) == "0" and pr >= args.thr][:args.max_fp]
        train_rows2 = train_rows + fps
        m2, p2, _, w2, b2, _ = fit_eval(train_rows2, test_rows, args.thr)

        before.append(m1)
        after.append(m2)
        lines.append("留出 %-8s 回流 %d 条 | 前 TP=%d FP=%d FPR=%.4f | 后 TP=%d FP=%d FPR=%.4f" % (
            held, len(fps), m1[0], m1[1], m1[5], m2[0], m2[1], m2[5]))

    def avg(ms, idx):
        return sum(m[idx] for m in ms) / len(ms)

    lines.append("")
    lines.append("平均（%d 折）:" % len(tags))
    lines.append("  回流前: TPR=%.3f FPR=%.4f P=%.3f F1=%.3f" % (
        avg(before, 4), avg(before, 5), avg(before, 6), avg(before, 7)))
    lines.append("  回流后: TPR=%.3f FPR=%.4f P=%.3f F1=%.3f" % (
        avg(after, 4), avg(after, 5), avg(after, 6), avg(after, 7)))

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    open(args.out, "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
