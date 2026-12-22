"""Shared feature scaling so training and serving can never drift apart."""
from urllib.parse import urlparse

FEATURE_NAMES = ["tab_switches", "scroll_speed", "mouse_distance", "idle_time", "unproductive_site"]
N_FEATURES = len(FEATURE_NAMES)
SEQ_LEN = 5            # one event every ~3 s, so the model sees the last ~15 s
ALERT_THRESHOLD = 70.0  # percent; the extension shows a warning at or above this

PRODUCTIVE_KEYWORDS = (
    "docs", "wikipedia", "github", "stackoverflow", "notion", "kaggle",
    "research", "medium.com", "arxiv", "coursera", "udemy",
)


def categorize_url(url: str) -> str:
    """'productive' or 'unproductive', judged on the host only (not the path or query string)."""
    if "//" not in url:
        url = "//" + url  # accept a bare hostname as well as a full URL
    host = urlparse(url).netloc.lower()
    return "productive" if any(k in host for k in PRODUCTIVE_KEYWORDS) else "unproductive"


def _clip(v: float, hi: float = 3.0) -> float:
    return max(0.0, min(float(v), hi))


def build_features(tab_switches, scroll_speed, mouse_distance, idle_time, url_category) -> list[float]:
    """One event -> a fixed-length vector. Raw units: counts, px per 3 s, px per 3 s, ms."""
    return [
        _clip(float(tab_switches) / 5.0),
        _clip(float(scroll_speed) / 5000.0),
        _clip(float(mouse_distance) / 50000.0),
        _clip(float(idle_time) / 10000.0),
        1.0 if url_category == "unproductive" else 0.0,
    ]


def heuristic_score(features: list[float]) -> float:
    """Transparent rule used until a trained model exists: tab switching on an unproductive site.

    It is a rule of thumb, not a learned probability, and the API labels it as such.
    """
    tabs, _scroll, _mouse, _idle, unproductive = features
    raw = 0.15 + 0.35 * min(tabs, 1.0) + 0.4 * unproductive * min(tabs, 1.0) + 0.1 * unproductive
    return round(100.0 * min(raw, 0.99), 2)
