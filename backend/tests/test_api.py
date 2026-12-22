import os
import sys
import tempfile

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_tmp = tempfile.mkdtemp()
os.environ["PEWS_DB"] = os.path.join(_tmp, "test.db")  # never touch the real behavior.db
os.environ["PEWS_MODEL"] = os.path.join(_tmp, "none.pth")  # no model: exercises the rule-based fallback

import main  # noqa: E402


@pytest.fixture()
def client():
    return TestClient(main.app)


PAYLOAD = {"tab_switches": 3, "scroll_speed": 1200.0, "mouse_distance": 8000.0, "idle_time": 500,
           "url": "https://github.com/user/repo"}


def test_root(client):
    assert client.get("/").json() == {"status": "PEWS backend running", "model": "heuristic"}


def test_collect_creates_tables_and_returns_probability(client):
    r = client.post("/collect", json=PAYLOAD)
    assert r.status_code == 200
    p = r.json()["distraction_probability"]
    assert 0 <= p <= 100
    assert r.json()["model"] == "heuristic"
    with main.DB_LOCK:
        assert main.cursor.execute("SELECT COUNT(*) FROM interactions").fetchone()[0] >= 1
        assert main.cursor.execute("SELECT COUNT(*) FROM predictions").fetchone()[0] >= 1


def test_collect_rejects_bad_payload(client):
    assert client.post("/collect", json={"tab_switches": "many"}).status_code == 422


def test_url_categories():
    assert main.categorize_url("https://github.com/x") == "productive"
    assert main.categorize_url("https://www.youtube.com/watch?v=1") == "unproductive"


def test_category_uses_the_host_not_the_query_string():
    assert main.categorize_url("https://www.youtube.com/watch?v=docs") == "unproductive"
    assert main.categorize_url("https://www.reddit.com/r/github") == "unproductive"
    assert main.categorize_url("github.com") == "productive"  # bare host is accepted


def test_cors_allows_extension_but_not_random_sites(client):
    ext = "chrome-extension://" + "a" * 32
    ok = client.options("/collect", headers={"Origin": ext, "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == ext
    bad = client.options("/collect", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers
