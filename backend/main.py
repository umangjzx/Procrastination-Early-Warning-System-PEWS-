import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import sqlite3
import threading
from collections import deque

import uvicorn

from features import SEQ_LEN, build_features, categorize_url
from model import model_kind, predict_distraction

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
WINDOW: deque = deque(maxlen=SEQ_LEN)  # recent events of the single local user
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


@app.post("/collect")
def collect(data: Interaction):
    url_category = categorize_url(data.url)

    with DB_LOCK:
        cursor.execute("""
            INSERT INTO interactions (tab_switches, scroll_speed, idle_time, mouse_distance, url_category)
            VALUES (?, ?, ?, ?, ?)
        """, (data.tab_switches, data.scroll_speed, data.idle_time, data.mouse_distance, url_category))
        conn.commit()

    # The model reads the last SEQ_LEN events, so it can tell a sustained slide from one noisy reading.
    features = build_features(data.tab_switches, data.scroll_speed, data.mouse_distance, data.idle_time, url_category)
    with DB_LOCK:
        WINDOW.append(features)
        window = list(WINDOW)

    score = predict_distraction(window)

    with DB_LOCK:
        cursor.execute("INSERT INTO predictions (score) VALUES (?)", (score,))
        conn.commit()

    # "model" says whether the score is a trained LSTM or the plain rule used when no verified model exists.
    return {"distraction_probability": score, "model": model_kind()}


@app.get("/")
def root():
    return {"status": "PEWS backend running", "model": model_kind()}


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
