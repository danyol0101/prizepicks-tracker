"""
Train a model to predict whether popular NBA picks will hit.
Run after accumulating resolved data: python predict.py

Starts with logistic regression (interpretable baseline).
Adds XGBoost when enough data exists (500+ picks).
"""

import sys
import math
from datetime import datetime
from collections import Counter

from db import init_db, get_connection

# ── Feature engineering ─────────────────────────────────────────────────────

# One-hot categories for stat types
STAT_TYPES = [
    "Points", "Rebounds", "Assists", "Rebs+Asts", "Pts+Rebs+Asts",
    "Pts+Reb+Ast", "3-Pointers Made", "Blocks", "Steals", "Turnovers",
    "Pts+Reb", "Pts+Ast", "Blks+Stls", "Dunks",
]


def fetch_resolved():
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM picks WHERE hit IS NOT NULL ORDER BY date, popularity_rank"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def featurize(pick):
    """Convert a pick dict into a feature vector."""
    features = []

    # Popularity rank (1-10, normalized)
    features.append(pick["popularity_rank"] / 10.0)

    # Line score (normalized roughly by typical range)
    features.append(pick["line_score"] / 50.0)

    # Trending count (log-scaled, since it varies wildly)
    tc = max(pick["trending_count"], 1)
    features.append(math.log10(tc) / 6.0)  # log10(1M) ~ 6

    # Day of week (0=Mon, 6=Sun, normalized)
    day = datetime.strptime(pick["date"], "%Y-%m-%d").weekday()
    features.append(day / 6.0)

    # Stat type one-hot
    for st in STAT_TYPES:
        features.append(1.0 if pick["stat_type"] == st else 0.0)

    return features


def feature_names():
    """Return human-readable feature names matching featurize() output."""
    names = ["popularity_rank", "line_score", "log_trending", "day_of_week"]
    for st in STAT_TYPES:
        names.append(f"stat_{st}")
    return names


# ── Logistic Regression (from scratch, no sklearn needed) ───────────────────

def sigmoid(z):
    if z > 500:
        return 1.0
    if z < -500:
        return 0.0
    return 1.0 / (1.0 + math.exp(-z))


def train_logistic(X, y, lr=0.1, epochs=1000, reg=0.01):
    """Train logistic regression with gradient descent + L2 regularization."""
    n_features = len(X[0])
    weights = [0.0] * n_features
    bias = 0.0

    for epoch in range(epochs):
        dw = [0.0] * n_features
        db = 0.0

        for xi, yi in zip(X, y):
            z = sum(w * x for w, x in zip(weights, xi)) + bias
            pred = sigmoid(z)
            error = pred - yi

            for j in range(n_features):
                dw[j] += error * xi[j]
            db += error

        n = len(X)
        for j in range(n_features):
            weights[j] -= lr * (dw[j] / n + reg * weights[j])
        bias -= lr * (db / n)

    return weights, bias


def predict_logistic(X, weights, bias):
    """Return predicted probabilities."""
    return [sigmoid(sum(w * x for w, x in zip(weights, xi)) + bias) for xi in X]


def evaluate(y_true, y_probs, threshold=0.5):
    """Compute accuracy, precision, recall, and log loss."""
    y_pred = [1 if p >= threshold else 0 for p in y_probs]
    n = len(y_true)

    correct = sum(1 for yt, yp in zip(y_true, y_pred) if yt == yp)
    accuracy = correct / n

    tp = sum(1 for yt, yp in zip(y_true, y_pred) if yt == 1 and yp == 1)
    fp = sum(1 for yt, yp in zip(y_true, y_pred) if yt == 0 and yp == 1)
    fn = sum(1 for yt, yp in zip(y_true, y_pred) if yt == 1 and yp == 0)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0

    # Log loss
    eps = 1e-15
    log_loss = -sum(
        yt * math.log(max(p, eps)) + (1 - yt) * math.log(max(1 - p, eps))
        for yt, p in zip(y_true, y_probs)
    ) / n

    return {
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "log_loss": log_loss,
        "predicted_hits": sum(y_pred),
        "actual_hits": sum(y_true),
    }


# ── Leave-one-day-out cross validation ──────────────────────────────────────

def cross_validate(picks):
    """
    Leave-one-day-out CV: train on all days except one, predict that day.
    This prevents data leakage and simulates real usage (predict today using
    all past data).
    """
    dates = sorted(set(p["date"] for p in picks))

    if len(dates) < 3:
        print("  Need at least 3 days of data for cross-validation.")
        return None

    all_true = []
    all_probs = []

    for hold_out in dates:
        train_picks = [p for p in picks if p["date"] != hold_out]
        test_picks = [p for p in picks if p["date"] == hold_out]

        if len(train_picks) < 10:
            continue

        X_train = [featurize(p) for p in train_picks]
        y_train = [p["hit"] for p in train_picks]
        X_test = [featurize(p) for p in test_picks]
        y_test = [p["hit"] for p in test_picks]

        weights, bias = train_logistic(X_train, y_train)
        probs = predict_logistic(X_test, weights, bias)

        all_true.extend(y_test)
        all_probs.extend(probs)

    if not all_true:
        return None

    return evaluate(all_true, all_probs)


# ── Feature importance ──────────────────────────────────────────────────────

def show_feature_importance(weights, names):
    """Show which features the model weights most."""
    paired = list(zip(names, weights))
    paired.sort(key=lambda x: abs(x[1]), reverse=True)

    print(f"\n  {'Feature':<25}{'Weight':>10}{'Direction':>12}")
    print(f"  {'-' * 47}")

    for name, w in paired[:10]:  # top 10
        if abs(w) < 0.001:
            continue
        direction = "-> HIT" if w > 0 else "-> MISS"
        print(f"  {name:<25}{w:>10.4f}{direction:>12}")


# ── Main ────────────────────────────────────────────────────────────────────

def main():
    init_db()
    picks = fetch_resolved()

    n = len(picks)
    dates = sorted(set(p["date"] for p in picks))
    hits = sum(p["hit"] for p in picks)
    base_rate = hits / n * 100

    print(f"\n{'=' * 60}")
    print(f"  PRIZEPICKS POPULAR PICKS PREDICTOR")
    print(f"{'=' * 60}")
    print(f"  Resolved picks: {n}")
    print(f"  Days of data:   {len(dates)}")
    print(f"  Base hit rate:  {hits}/{n} = {base_rate:.1f}%")

    if n < 20:
        print(f"\n  Too few picks ({n}). Need at least 20 resolved picks.")
        print("  Keep collecting! Run collect.py + resolve.py daily.")
        return

    # Train on all data for feature importance
    X = [featurize(p) for p in picks]
    y = [p["hit"] for p in picks]
    names = feature_names()

    weights, bias = train_logistic(X, y)

    print(f"\n{'=' * 60}")
    print(f"  FEATURE IMPORTANCE (Logistic Regression)")
    print(f"{'=' * 60}")
    show_feature_importance(weights, names)

    # Cross-validation
    print(f"\n{'=' * 60}")
    print(f"  CROSS-VALIDATION (Leave-One-Day-Out)")
    print(f"{'=' * 60}")

    cv = cross_validate(picks)
    if cv:
        print(f"  Accuracy:   {cv['accuracy']:.1%}")
        print(f"  Precision:  {cv['precision']:.1%}")
        print(f"  Recall:     {cv['recall']:.1%}")
        print(f"  Log Loss:   {cv['log_loss']:.4f}")
        print(f"  Predicted hits: {cv['predicted_hits']}, Actual hits: {cv['actual_hits']}")

        # Compare to baseline (always predict majority class)
        majority = max(base_rate, 100 - base_rate)
        if cv["accuracy"] * 100 > majority + 2:
            print(f"\n  Model beats naive baseline ({majority:.1f}%) by {cv['accuracy']*100 - majority:.1f}pp")
        else:
            print(f"\n  Model is NOT yet beating naive baseline ({majority:.1f}%).")
            print("  This is expected with limited data. Keep collecting!")
    else:
        print("  Not enough days for cross-validation yet.")

    # Predict today's unresolved picks
    conn = get_connection()
    today_picks = conn.execute(
        "SELECT * FROM picks WHERE hit IS NULL ORDER BY date DESC, popularity_rank"
    ).fetchall()
    conn.close()
    today_picks = [dict(r) for r in today_picks]

    if today_picks:
        latest_date = today_picks[0]["date"]
        today_only = [p for p in today_picks if p["date"] == latest_date]

        print(f"\n{'=' * 60}")
        print(f"  PREDICTIONS FOR {latest_date}")
        print(f"{'=' * 60}")
        print(f"  {'Rank':<6}{'Player':<25}{'Stat':<18}{'Line':>6}{'P(Hit)':>8}")
        print(f"  {'-' * 63}")

        X_today = [featurize(p) for p in today_only]
        probs = predict_logistic(X_today, weights, bias)

        for pick, prob in zip(today_only, probs):
            label = "LEAN HIT" if prob >= 0.55 else ("LEAN MISS" if prob <= 0.45 else "TOSS-UP")
            print(f"  {pick['popularity_rank']:<6}{pick['player_name']:<25}"
                  f"{pick['stat_type']:<18}{pick['line_score']:>6.1f}{prob:>7.1%}  {label}")

        confident = [p for p, pr in zip(today_only, probs) if pr >= 0.55 or pr <= 0.45]
        print(f"\n  Confident picks: {len(confident)}/{len(today_only)}")

    print(f"\n  NOTE: {n} picks is a small sample. Predictions will improve")
    print(f"  significantly after 300+ resolved picks (30+ days).\n")


if __name__ == "__main__":
    main()
