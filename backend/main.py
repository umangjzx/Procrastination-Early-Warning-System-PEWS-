import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import sqlite3
import threading
import uvicorn
from model import predict_distraction
from urllib.parse import urlparse

DB_PATH = os.environ.get("PEWS_DB", "behavior.db")

app = FastAPI()

# Only the PEWS Chrome extension and local pages may call this API (not arbitrary websites).
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(chrome-extension://[a-p]{32}|https?://(localhost|127\.0\.0\.1)(:\d+)?)$",
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cursor = conn.cursor()
DB_LOCK = threading.Lock()  # FastAPI runs sync endpoints in a thread pool; serialize use of the shared connection

# Create the tables if db_init.py was never run, so the first request does not fail.
cursor.executescript("""
CREATE TABLE IF NOT EXISTS interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    tab_switches INTEGER, scroll_speed REAL, idle_time INTEGER, mouse_distance REAL,
    url_category TEXT,
    label INTEGER  -- 1 = distraction, 0 = focused, NULL = unlabeled
);
CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    score REAL
);
""")
conn.commit()


class Interaction(BaseModel):
    tab_switches: int
    scroll_speed: float
    mouse_distance: float
    idle_time: int
    url: str


def categorize_url(url: str) -> str:
    domain = urlparse(url).netloc.lower()
    productive_keywords = [
        "docs", "wikipedia", "github", "stackoverflow", "notion", "kaggle",
        "research", "medium.com", "arxiv", "coursera", "udemy"
    ]
    for k in productive_keywords:
        if k in url.lower():
            return "productive"
    return "unproductive"


@app.post("/collect")
def collect(data: Interaction):
    url_category = categorize_url(data.url)

    with DB_LOCK:
        cursor.execute("""
            INSERT INTO interactions (tab_switches, scroll_speed, idle_time, mouse_distance, url_category)
            VALUES (?, ?, ?, ?, ?)
        """, (data.tab_switches, data.scroll_speed, data.idle_time, data.mouse_distance, url_category))
        conn.commit()

    # simple scaling
    features = [
        float(data.tab_switches),
        float(data.scroll_speed) / 5000.0,
        float(data.mouse_distance) / 50000.0,
        float(data.idle_time) / 10000.0,
    ]

    score = predict_distraction(features)

    with DB_LOCK:
        cursor.execute("INSERT INTO predictions (score) VALUES (?)", (score,))
        conn.commit()

    return {"distraction_probability": score}


@app.get("/")
def root():
    return {"status": "PEWS backend running"}


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
