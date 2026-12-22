# 📘 Procrastination Early Warning System (PEWS)
### **AI that predicts when you're about to get distracted — before it happens**

PEWS is a **Chrome + AI productivity tool** that silently monitors your browsing behavior and predicts when your attention is about to break.  
Instead of tracking screen time, PEWS analyzes tiny micro-patterns like:

- 🌀 **Tab switching frequency**
- 🖱️ **Mouse movement patterns**
- 📜 **Scroll speed**
- ⏳ **Idle time**
- 🌐 **Website category**

A lightweight **PyTorch RNN (LSTM)** model predicts your distraction probability in real time — completely **offline**, **local**, and **privacy-safe**.

If your distraction risk spikes:

> 🔥 **“Distraction risk: 83% — take a short break?”**

---

## 🚀 Features

### ✔ Real-time distraction prediction  
Uses your behavior stream to estimate distraction probability.

### ✔ Chrome extension (passive tracking)  
Shows helpful alerts — *without blocking you*.

### ✔ Local FastAPI backend  
All processing runs on your machine.

### ✔ SQLite behavioral database  
Stores your interaction events for training the ML model.

### ✔ Lightweight PyTorch LSTM  
Generates real-time probability scores (0–100%).

### ✔ 100% Privacy-Focused  
No external APIs. No cloud. Fully inspectable.

---

---

## Architecture

```mermaid
flowchart LR
    subgraph ext["Chrome extension (extension/)"]
        Content["content.js<br/>mouse, scroll, idle every 3s"]
        BG["background.js<br/>service worker, counts tab switches"]
        Popup["popup.js<br/>backend status check"]
    end
    subgraph api["FastAPI backend (backend/)"]
        Main["main.py<br/>POST /collect, GET /"]
        Feat["features.py<br/>categorize_url, build_features"]
        Model["model.py<br/>LSTM or heuristic score"]
    end
    DB[("SQLite behavior.db<br/>interactions, predictions")]
    Weights[("model.pth + model.json")]
    Train["train_model.py + synth.py"]

    Content -->|"getTabSwitches"| BG
    Content -->|"collect payload"| BG
    BG -->|"POST /collect"| Main
    Popup -->|"GET /"| Main
    Main --> Feat
    Main -->|"last 5 readings"| Model
    Main -->|"insert rows"| DB
    Model -->|"loads if checksum matches"| Weights
    Train -->|"writes"| Weights
    Train -->|"reads labelled rows"| DB
    Main -->|"distraction_probability"| BG
    BG -->|"reply"| Content
```

```mermaid
sequenceDiagram
    participant C as "content.js"
    participant B as "background.js"
    participant A as "FastAPI /collect"
    participant M as "model.py"
    C->>B: "getTabSwitches"
    B-->>C: "tab_switches"
    C->>B: "collect payload (origin only)"
    B->>A: "POST /collect"
    A->>A: "store interaction row"
    A->>M: "predict_distraction(last 5 readings)"
    M-->>A: "score 0-100"
    A->>A: "store prediction row"
    A-->>B: "distraction_probability, model"
    B-->>C: "result"
    C->>C: "show overlay if score is 70 or more"
```

* **Extension**: `extension/content.js` (sampling and overlay), `extension/background.js` (tab-switch counter and the only code that calls the API), `extension/popup.js`
* **API**: `backend/main.py` (CORS limited to the extension and localhost, SQLite writes, sliding window of 5 events)
* **Features and scoring**: `backend/features.py`, `backend/model.py` (falls back to a rule when `model.pth` is missing or fails its checksum)
* **Training**: `backend/train_model.py`, `backend/synth.py`; tables are created in `backend/main.py` and `backend/db_init.py`

## Run it

```bash
cd backend
python -m venv .venv && .venv/Scripts/activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt   # dev file adds numpy + scikit-learn, which training needs
python train_model.py                                # optional, see "What the model is" below
uvicorn main:app --host 127.0.0.1 --port 8000
```

Then open `chrome://extensions`, switch on *Developer mode*, choose *Load unpacked* and pick the `extension/` folder.
The popup shows whether the backend is reachable.

## What the model is, honestly

- **Input:** the last 5 readings (about 15 seconds): tab switches, scroll speed, mouse distance, idle time and
  whether the site is a distracting one. The LSTM looks at that short sequence, not one reading in isolation.
- **No model file, no random scores.** Until you run `train_model.py` (or if `model.pth` is missing or does not match
  its `model.json` checksum), the API uses a plain, transparent rule and says so: responses carry
  `"model": "heuristic"` or `"model": "lstm"`.
- **Training data is synthetic until you label real sessions.** `synth.py` generates noisy sessions with a sticky
  focused/distracted state, and nothing in the extension writes real labels yet (`interactions.label` stays empty).
  `train_model.py` uses real labelled rows automatically once there are 300 of them.
- **Held-out result on the synthetic sessions** (120 unseen sessions, alert threshold 70%). This only shows the
  model can recover the generator, not that it predicts real procrastination:

  | Model | AUC | Precision at alert | Recall at alert |
  |---|---|---|---|
  | Logistic regression, current reading only | 0.94 | 0.95 | 0.74 |
  | Logistic regression, last-5 summary | 0.97 | 0.96 | 0.83 |
  | LSTM (shipped) | 0.98 | 0.96 | 0.88 |

  The sequence helps, but a simple logistic model on a 5-reading summary gets most of the way there.
- **What I found and fixed in the original code:** the content script referenced its payload before declaring it, so
  it threw on every tick and never sent anything; its requests would also have been refused by the backend's CORS
  rule, so they now go through the extension's service worker; the model never saw the site category that its own
  training labels depended on, so it could not do better than "always focused" (67% accuracy, no alert ever fired
  at 70%); and without a `model.pth` the old code returned random-weight numbers as if they were predictions.
- **Privacy:** only the site's origin (for example `https://github.com`) is sent to the local backend, never the
  path or query string, and only the category is stored. Nothing leaves your machine.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && pytest      # API, features, model loading, fallback
node --test "extension/tests/*.test.mjs"                                      # extension scripts against a fake browser
```

Not covered: running inside real Chrome, and any evaluation on real human data.

