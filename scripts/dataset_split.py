# -*- coding: utf-8 -*-
"""dataset_split.py —— 训练/测试划分（20241422 穆弈涵）

关键原则：**负样本不能同时出现在训练集和测试集**。
做法：
  - baseline 会话随机切成 70% 训练 / 30% 测试（固定随机种子，互不相交）
  - 留出的那一轮样本（含它的正样本和同轮后台流量）整个进测试集
  - 其余轮次进训练集
"""
import random


def split(rows, held_tag, seed=42, max_test_neg=120):
    baseline = [r for r in rows if r["tag"] == "baseline"]
    others = [r for r in rows if r["tag"] not in ("baseline", held_tag)]
    held = [r for r in rows if r["tag"] == held_tag]

    rnd = random.Random(seed)
    rnd.shuffle(baseline)
    cut = int(len(baseline) * 0.7)
    neg_train, neg_test = baseline[:cut], baseline[cut:]

    test = held + neg_test[:max_test_neg]
    train = others + neg_train
    return train, test
