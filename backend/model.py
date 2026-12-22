import hashlib
import json
import os

import torch
import torch.nn as nn

from features import N_FEATURES, SEQ_LEN, heuristic_score

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.environ.get("PEWS_MODEL", os.path.join(HERE, "model.pth"))
META_PATH = os.path.splitext(MODEL_PATH)[0] + ".json"


class RNNModel(nn.Module):
    def __init__(self, input_size: int = N_FEATURES, hidden_size: int = 16):
        super().__init__()
        self.lstm = nn.LSTM(input_size=input_size, hidden_size=hidden_size, batch_first=True)
        self.fc = nn.Linear(hidden_size, 1)

    def forward(self, x):
        # x: (batch, seq_len, input_size) -> logits (batch,)
        _, (h_n, _) = self.lstm(x)
        return self.fc(h_n[-1]).squeeze(-1)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load():
    """Return a trained network, or None when no verified model exists (never random weights)."""
    if not (os.path.exists(MODEL_PATH) and os.path.exists(META_PATH)):
        return None
    try:
        with open(META_PATH, encoding="utf-8") as f:
            meta = json.load(f)
        if meta.get("sha256") != sha256(MODEL_PATH) or meta.get("n_features") != N_FEATURES:
            print("[MODEL] model.pth does not match its metadata; using the rule-based score.")
            return None
        net = RNNModel()
        net.load_state_dict(torch.load(MODEL_PATH, map_location="cpu", weights_only=True))
        net.eval()
        print("[MODEL] Loaded model.pth")
        return net
    except Exception as exc:  # corrupt file, wrong shapes, bad JSON
        print(f"[MODEL] could not load model ({exc}); using the rule-based score.")
        return None


_model = _load()


def model_kind() -> str:
    return "lstm" if _model is not None else "heuristic"


def predict_distraction(window: list[list[float]]) -> float:
    """window: the most recent feature vectors, oldest first. Returns a percentage 0-100."""
    if _model is None:
        return heuristic_score(window[-1])
    seq = window[-SEQ_LEN:]
    seq = [seq[0]] * (SEQ_LEN - len(seq)) + seq  # pad by repeating the oldest event
    x = torch.tensor(seq, dtype=torch.float32).unsqueeze(0)
    with torch.no_grad():
        p = torch.sigmoid(_model(x)).item()
    return round(p * 100, 2)
