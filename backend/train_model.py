"""Train the PEWS LSTM and report how it does against simple baselines on held-out sessions.

Data: rows in behavior.db that carry a real label (interactions.label = 1/0). With fewer than MIN_REAL_ROWS
labelled rows it falls back to synthetic sessions (synth.py) and says so, because a score on data I generated
only shows the model can recover the generator.

    python train_model.py            # writes model.pth + model.json next to this file
"""
import json
import os
import random
import sqlite3
import sys

import numpy as np
import torch
import torch.nn as nn

from features import ALERT_THRESHOLD, SEQ_LEN, build_features
from model import HERE, META_PATH, MODEL_PATH, RNNModel, sha256
from synth import make_sessions

DB_PATH = os.environ.get("PEWS_DB", os.path.join(HERE, "behavior.db"))
MIN_REAL_ROWS = 300
EPOCHS = 40
SEED = 0


def windows(sessions):
    """[(features, labels)] -> X (n, SEQ_LEN, F), y (n,), one window per event, padded with the oldest event."""
    xs, ys = [], []
    for feats, labels in sessions:
        for t in range(len(feats)):
            w = feats[max(0, t - SEQ_LEN + 1): t + 1]
            w = [w[0]] * (SEQ_LEN - len(w)) + w
            xs.append(w)
            ys.append(labels[t])
    return np.array(xs, dtype=np.float32), np.array(ys, dtype=np.float32)


def load_real_sessions():
    """Labelled rows from the local DB, cut into runs of 40 consecutive events."""
    if not os.path.exists(DB_PATH):
        return []
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT tab_switches, scroll_speed, mouse_distance, idle_time, url_category, label "
        "FROM interactions WHERE label IS NOT NULL ORDER BY id"
    ).fetchall()
    conn.close()
    if len(rows) < MIN_REAL_ROWS:
        return []
    feats = [build_features(*r[:5]) for r in rows]
    labels = [int(r[5]) for r in rows]
    return [(feats[i:i + 40], labels[i:i + 40]) for i in range(0, len(rows) - 39, 40)]


def metrics(y, p):
    from sklearn.metrics import roc_auc_score
    thr = ALERT_THRESHOLD / 100.0
    alert = p >= thr
    tp = int((alert & (y == 1)).sum())
    return {
        "auc": round(float(roc_auc_score(y, p)), 3) if len(set(y)) > 1 else None,
        "alerts": int(alert.sum()),
        "precision_at_alert": round(tp / alert.sum(), 3) if alert.sum() else None,
        "recall_at_alert": round(tp / max(1, int((y == 1).sum())), 3),
    }


def main():
    random.seed(SEED); np.random.seed(SEED); torch.manual_seed(SEED)
    real = load_real_sessions()
    source = "real labelled rows" if real else "synthetic sessions (no real labels yet)"
    sessions = real or make_sessions(600, SEED)
    random.Random(SEED).shuffle(sessions)
    n = len(sessions)
    tr, va, te = sessions[: int(n * .6)], sessions[int(n * .6): int(n * .8)], sessions[int(n * .8):]
    (Xtr, ytr), (Xva, yva), (Xte, yte) = windows(tr), windows(va), windows(te)
    print(f"data: {source}; sessions train/val/test = {len(tr)}/{len(va)}/{len(te)}; positive rate {ytr.mean():.2f}")

    net = RNNModel()
    opt = torch.optim.Adam(net.parameters(), lr=3e-3)
    lossf = nn.BCEWithLogitsLoss()
    Xt, yt = torch.tensor(Xtr), torch.tensor(ytr)
    best, best_state = 1e9, None
    for epoch in range(EPOCHS):
        net.train()
        perm = torch.randperm(len(Xt))
        for i in range(0, len(Xt), 64):
            idx = perm[i:i + 64]
            opt.zero_grad()
            lossf(net(Xt[idx]), yt[idx]).backward()
            opt.step()
        net.eval()
        with torch.no_grad():
            vl = lossf(net(torch.tensor(Xva)), torch.tensor(yva)).item()
        if vl < best:
            best, best_state = vl, {k: v.clone() for k, v in net.state_dict().items()}
    net.load_state_dict(best_state)
    net.eval()
    with torch.no_grad():
        p_lstm = torch.sigmoid(net(torch.tensor(Xte))).numpy()

    from sklearn.linear_model import LogisticRegression
    last = lambda X: X[:, -1, :]
    lr_event = LogisticRegression(max_iter=1000).fit(last(Xtr), ytr)
    p_event = lr_event.predict_proba(last(Xte))[:, 1]
    flat = lambda X: np.concatenate([X.mean(1), X[:, -1, :]], axis=1)
    lr_win = LogisticRegression(max_iter=1000).fit(flat(Xtr), ytr)
    p_win = lr_win.predict_proba(flat(Xte))[:, 1]

    report = {
        "always_focused": {"accuracy": round(float(1 - yte.mean()), 3)},
        "logistic_current_event": metrics(yte, p_event),
        "logistic_window_summary": metrics(yte, p_win),
        "lstm": metrics(yte, p_lstm),
    }
    report["lstm"]["accuracy_at_0.5"] = round(float(((p_lstm >= .5) == yte).mean()), 3)
    print(json.dumps(report, indent=2))

    torch.save(net.state_dict(), MODEL_PATH)
    meta = {"sha256": sha256(MODEL_PATH), "n_features": int(Xte.shape[2]), "seq_len": SEQ_LEN,
            "data_source": source, "alert_threshold_pct": ALERT_THRESHOLD, "held_out_test": report}
    with open(META_PATH, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    print(f"saved {MODEL_PATH} and {META_PATH}")
    if not real:
        print("NOTE: trained on synthetic data; scores above are not evidence about real procrastination.")


if __name__ == "__main__":
    sys.exit(main())
