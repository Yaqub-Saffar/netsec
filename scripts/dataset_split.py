# -*- coding: utf-8 -*-
"""dataset_split.py —— 训练/测试划分（20241422 穆弈涵）

原则：**负样本不能同时出现在训练集和测试集**，且**按样本类型留一**（不是按单轮留一，
      否则每折只有 1 个正样本，指标没有意义）。

分组：
  S1-r02 / S1-x1 / S1-x2        → S1
  lolbins-bitsadmin-k1/k2/k3    → lolbins-bitsadmin
  baseline                      → 负样本池
"""
import random


def group_of(tag):
    t = str(tag)
    if t == "baseline":
        return "baseline"
    if t.startswith("lolbins-"):
        parts = t.split("-")
        return "lolbins-" + (parts[1] if len(parts) > 1 else "unknown")
    return t.split("-")[0]


def groups(rows):
    return sorted({group_of(r["tag"]) for r in rows if group_of(r["tag"]) != "baseline"})


def split(rows, held_group, seed=42, max_test_neg=120):
    baseline = [r for r in rows if r["tag"] == "baseline"]
    held = [r for r in rows if group_of(r["tag"]) == held_group]
    others = [r for r in rows if group_of(r["tag"]) not in ("baseline", held_group)]

    rnd = random.Random(seed)
    rnd.shuffle(baseline)
    cut = int(len(baseline) * 0.7)
    neg_train, neg_test = baseline[:cut], baseline[cut:]

    test = held + neg_test[:max_test_neg]
    train = others + neg_train
    return train, test
