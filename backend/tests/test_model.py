import importlib
import json
import os
import sys

import torch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import features  # noqa: E402
from features import N_FEATURES, SEQ_LEN, build_features, heuristic_score  # noqa: E402


def test_build_features_shape_range_and_url_flag():
    f = build_features(2, 2500, 25000, 5000, "unproductive")
    assert len(f) == N_FEATURES
    assert f[-1] == 1.0 and build_features(2, 2500, 25000, 5000, "productive")[-1] == 0.0
    assert all(0.0 <= v <= 3.0 for v in build_features(10**6, 10**9, 10**9, 10**9, "x"))
    assert all(v == 0.0 for v in build_features(0, 0, 0, 0, "productive"))


def test_heuristic_rises_with_tab_switching_on_distracting_sites():
    calm = heuristic_score(build_features(0, 500, 5000, 8000, "productive"))
    busy = heuristic_score(build_features(4, 3000, 30000, 500, "unproductive"))
    assert busy > calm and 0 <= calm <= 100 and busy <= 99


def _load_model_module(path):
    os.environ["PEWS_MODEL"] = path
    import model
    return importlib.reload(model)


def test_no_model_file_means_rule_based_not_random_weights(tmp_path):
    m = _load_model_module(str(tmp_path / "missing.pth"))
    assert m.model_kind() == "heuristic"
    w = [build_features(0, 0, 0, 0, "productive")] * SEQ_LEN
    assert m.predict_distraction(w) == m.predict_distraction(w)  # deterministic


def _save_model(tmp_path, tamper=False):
    import model as m
    path = tmp_path / "m.pth"
    torch.manual_seed(1)
    torch.save(m.RNNModel().state_dict(), path)
    meta = {"sha256": m.sha256(str(path)), "n_features": N_FEATURES}
    (tmp_path / "m.json").write_text(json.dumps(meta))
    if tamper:
        with open(path, "ab") as f:
            f.write(b"x")
    return str(path)


def test_verified_model_loads_and_scores_short_windows(tmp_path):
    m = _load_model_module(_save_model(tmp_path))
    assert m.model_kind() == "lstm"
    one = [build_features(1, 1000, 10000, 2000, "unproductive")]
    assert 0 <= m.predict_distraction(one) <= 100  # shorter than SEQ_LEN is padded, not an error
    assert 0 <= m.predict_distraction(one * 12) <= 100  # longer is truncated


def test_tampered_model_is_rejected(tmp_path):
    m = _load_model_module(_save_model(tmp_path, tamper=True))
    assert m.model_kind() == "heuristic"


def test_synthetic_sessions_are_labelled_and_reproducible():
    from synth import make_sessions
    a, b = make_sessions(5, seed=3), make_sessions(5, seed=3)
    assert a == b
    xs, ys = a[0]
    assert len(xs) == len(ys) == 40 and set(ys) <= {0, 1} and len(xs[0]) == N_FEATURES


def test_zz_restore_module_state():
    os.environ["PEWS_MODEL"] = os.path.join(os.path.dirname(__file__), "none.pth")
    importlib.reload(sys.modules["model"])
    assert features.SEQ_LEN == SEQ_LEN
