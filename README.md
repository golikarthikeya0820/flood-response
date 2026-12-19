# FloodResponseAI

A hackathon-ready emergency operations command-center demo for flood response triage in **Hyderabad**, built with **React + Vite**, **Python FastAPI**, **SQLite**, **Google Gemini (`google-genai` SDK)**, and **Leaflet + OpenStreetMap**.

> **⚠️ Important Safety & Fictional Data Notice**
> - All seeded incidents, reports, rescue boats, and teams are **clearly labelled fictional demo data** for Hyderabad.
> - This app **does not** send real emergency messages, place calls, or contact real rescue services.
> - Every rescue dispatch requires **explicit officer approval** inside the dashboard. Nothing is dispatched automatically.

---

## How the App Works (In Plain English)

1. **Report Intake & Honest AI Assistance**
   - When someone submits a flood report, the backend tries to analyze it with **Google Gemini** using the official `google-genai` Python SDK.
   - Gemini only extracts facts stated in the text, flags missing details, and writes a cautious summary. It is instructed **never to invent GPS coordinates** or claim unverified reports are true.
   - If you do **not** add a `GEMINI_API_KEY` (or the API call fails), the app still works using a transparent **rule-based fallback extractor** and clearly labels the badge as **`Fallback Mode (No Gemini Key)`**.

2. **Deterministic Priority & Reliability Engine (Not AI-Only)**
   - **Reliability Score (0–100):** Calculated from source type weight, corroborating reports, location verification status, completeness of details, and contradiction penalties.
   - **Priority Score (0–100):** Calculated from severity, people affected, water depth, medical emergencies, vulnerable groups, and a small reliability modifier.
   - Click any incident card to view the **exact point-by-point math**.

3. **Safe Uncertainty Handling**
   - **Missing locations:** Reports without coordinates are marked `location_unknown`, kept **off the map**, and **excluded from automated dispatch proposals** until an officer verifies the location.
   - **Duplicates:** Similar reports are **linked** to the canonical incident as duplicates — never silently deleted.
   - **Contradictions:** If two linked reports strongly disagree (severity, people count, water depth, or road blocked vs. clear), the incident is flagged `CONFLICT` and **both reports remain visible side-by-side**.

4. **Limited Rescue Fleet & Officer Approval Workflow**
   - The demo intentionally limits the fleet to **4 rescue boats** and **5 rescue teams** across Hyderabad.
   - Clicking **Generate Proposed Allocations** ranks eligible incidents by priority score and matches the nearest available units (using Haversine distance).
   - Every proposal waits in **Pending Approval** until an officer clicks **Approve Dispatch (Sim)** or **Reject**. Rejecting frees the units back to `available`.
   - Every action is recorded in **Audit History**.

---

## Folder Structure

```text
FloodResponseAI/
├── .env.example          # Safe template for backend environment variables
├── .gitignore            # Prevents secrets (.env), DB files & node_modules from being committed
├── README.md             # This beginner setup guide
├── docs/
│   └── IMPLEMENTATION_PLAN.md
├── backend/
│   ├── requirements.txt  # Python packages
│   ├── app/              # FastAPI server, SQLite DB, Gemini service, deterministic engine, seed data
│   └── tests/            # Automated pytest suite
└── frontend/
    ├── package.json      # JavaScript packages (React, Vite, Leaflet, Lucide icons)
    └── src/              # Dark command-center dashboard UI
```

---

## Beginner-Friendly Mac Setup Guide

You need two small Terminal windows open (one for the **backend** server, one for the **frontend** dashboard).

### Step 0: Open the Project Folder in Terminal

Open the **Terminal** app on your Mac (`Command + Space`, type `Terminal`, press `Enter`). Then move into this project folder:

```bash
cd /Users/karthikeyagoli/Desktop/FloodResponseAI
```

*(What this does: `cd` means "change directory" so your commands run inside the FloodResponseAI folder.)*

---

### Step 1: Create Your Private `.env` File (Optional Gemini Key)

Copy the safe template file `.env.example` to `.env`:

```bash
cp .env.example .env
```

*(What this does: `cp` duplicates `.env.example` into `.env`. Because `.env` is listed in `.gitignore`, Git will never upload your private API key.)*

- If you have a Google Gemini API key (from [Google AI Studio](https://aistudio.google.com/apikey)), open `.env` and paste it after `GEMINI_API_KEY=`.
- If you do **not** have a key yet, leave it blank — the app will run honestly in **Fallback Mode**.
- **Security note:** Never copy `GEMINI_API_KEY` into the `frontend/` folder. It stays strictly on the backend.

---

### Step 2: Start the Python Backend (Terminal Window 1)

Create/activate the Python virtual environment and install backend packages (first time only):

```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt
```

*(What these commands do: `python3 -m venv` creates an isolated Python folder so packages don't mess up your Mac; `source ... activate` turns it on; `pip install` downloads FastAPI, SQLite helpers, the official `google-genai` SDK, and pytest.)*

Now start the backend API server:

```bash
cd backend
uvicorn app.main:app --reload --port 8000
```

*(What this does: `uvicorn` starts the FastAPI server at `http://127.0.0.1:8000`. `--reload` automatically restarts the server whenever you edit Python files. Keep this window open!)*

You can test the backend right away by opening `http://127.0.0.1:8000/api/health` in your browser.

---

### Step 3: Start the React Frontend (Terminal Window 2)

Open a **second** Terminal tab/window (`Command + T`), move to the `frontend` folder, install packages (first time only), and run Vite:

```bash
cd /Users/karthikeyagoli/Desktop/FloodResponseAI/frontend
npm install
npm run dev
```

*(What these commands do: `npm install` downloads React, Vite, and Leaflet; `npm run dev` starts the dashboard and automatically forwards `/api` requests to your backend on port `8000`.)*

Now open **`http://localhost:5173`** in Chrome or Safari!

---

## Running the Automated Backend Tests

In a Terminal window inside `FloodResponseAI`:

```bash
backend/.venv/bin/pytest -v backend/tests
```

*(What this does: Runs automated checks confirming unknown locations never invent coordinates, duplicates are linked not deleted, contradictions stay visible, allocations exclude unknown locations, and officer approval works.)*

---

## Quick Hackathon Demo Walkthrough (2 Minutes)

1. **Show honesty & uncertainty:** On **Operations View**, point out the amber simulation banner, the **Gemini Live / Fallback** badge, and the **2 incidents excluded from map** notice.
2. **Inspect Duplicate Linking:** Click **`INC-HYD-001` (Moosarambagh)** → scroll to **Linked Reports** to show the duplicate report preserved (not deleted!).
3. **Inspect Contradiction Detection:** Click **`INC-HYD-002` (Tolichowki)** → view the red **Contradictory Reports Detected** box comparing the citizen report vs. field scout report side-by-side.
4. **Verify an Unknown Location:** Click the **Location Unknown** filter chip → select **`INC-HYD-005` (LB Nagar)** → click **Verify Location** → confirm coordinates → watch it appear on the map!
5. **Limited Fleet Allocation & Approval:** Go to **Dispatch & Approvals** → click **Generate Proposed Allocations** → inspect skipped incidents (including any remaining unknown locations) → **Approve Dispatch (Sim)** on the top incident and **Reject** another to see its boat/team instantly return to `available`.
6. **Audit History:** Open **Audit History** to show every officer action and system decision logged with timestamps.
7. **Reset anytime:** Click **Reset Demo** in the top header to restore the clean fictional Hyderabad dataset.
