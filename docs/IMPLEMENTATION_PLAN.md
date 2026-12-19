# FloodResponseAI — Implementation Plan

> **Important Simulation Notice:** All seeded incidents, reports, rescue boats, and teams in this application are **fictional demo data for Hyderabad** created strictly for hackathon demonstration and learning. This application does **not** contact real emergency services or send real emergency messages.

## Goals & Architecture Principles

1. **Human-in-the-loop safety:** Every rescue dispatch proposal requires explicit officer approval or rejection. Nothing is dispatched automatically.
2. **Deterministic core decisions:** Priority scores, reliability scores, duplicate linking, contradiction checks, and boat/team allocation are computed by transparent, reproducible Python rules — not by an opaque AI prompt.
3. **Gemini as an assistant, not a commander:** The backend uses the official `google-genai` Python SDK to extract structured fields from messy text reports, spot missing details, and explain what was found. If no `GEMINI_API_KEY` is configured (or the API call fails), the backend explicitly reports that it used a deterministic rule-based fallback extractor.
4. **Honest handling of uncertainty:**
   - Never invent coordinates. Reports without verified coordinates are flagged `location_unknown`, excluded from the map, and excluded from geographic dispatch until an officer verifies the location.
   - Duplicate reports are linked to a canonical incident — never silently deleted.
   - Contradictory reports remain visible side-by-side and flag the incident for officer review.
5. **Security:** `GEMINI_API_KEY` lives only in backend `.env` (gitignored) and is never sent to or embedded in React/browser code.

## Folder Structure

```text
FloodResponseAI/
├── .env.example                 # Template for backend environment variables
├── .gitignore                   # Keeps secrets, DB files, venvs & build output out of git
├── README.md                    # Beginner-friendly Mac setup & usage guide
├── docs/
│   └── IMPLEMENTATION_PLAN.md   # This plan
├── backend/
│   ├── requirements.txt         # Python dependencies (FastAPI, google-genai, pytest, etc.)
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py              # FastAPI server & REST API endpoints
│   │   ├── config.py            # Reads .env securely on the backend only
│   │   ├── database.py          # SQLite schema & safe parameterized DB helpers
│   │   ├── schemas.py           # Pydantic request/response data validation
│   │   ├── gemini_service.py    # Official google-genai SDK + honest fallback extractor
│   │   ├── engine.py            # Deterministic priority, reliability, duplicate, conflict & allocation logic
│   │   └── seed.py              # Fictional Hyderabad demo data (incidents, reports, limited fleet)
│   └── tests/
│       └── test_engine_and_api.py
└── frontend/
    ├── index.html
    ├── package.json
    ├── vite.config.js           # Dev proxy (/api -> http://127.0.0.1:8000)
    └── src/
        ├── main.jsx
        ├── App.jsx
        ├── api.js
        ├── index.css            # Dark emergency command-center theme
        └── components/
            ├── Header.jsx
            ├── StatsBar.jsx
            ├── IncidentMap.jsx          # Leaflet + OpenStreetMap
            ├── IncidentList.jsx
            ├── IncidentDetail.jsx       # Breakdowns, duplicates, conflicts, missing details
            ├── ReportFormModal.jsx      # Submit new report (location optional)
            ├── AllocationsPanel.jsx     # Proposed dispatches + Approve/Reject
            ├── ResourcesPanel.jsx       # Limited rescue boats & teams availability
            ├── AuditLogPanel.jsx        # Complete officer & system audit trail
            └── VerifyLocationModal.jsx  # Officer verifies unknown locations
```

## Milestones

| Milestone | Deliverable | Verification |
| :--- | :--- | :--- |
| **M1** | Plan, `.gitignore`, `.env.example` | Files exist, secrets excluded |
| **M2** | SQLite schema & fictional Hyderabad seed data (8 canonical incidents incl. duplicates, contradictions, unknown locations; 4 boats, 5 teams) | Schema initializes cleanly and seeds idempotently |
| **M3** | Deterministic engine (reliability, priority, duplicates, contradictions, Haversine allocator) & `google-genai` integration with honest fallback | Pure Python unit tests for every rule |
| **M4** | FastAPI REST API endpoints + officer approval workflow + audit trail | Automated `pytest` suite covering API flows |
| **M5** | React + Vite dark command-center dashboard with Leaflet/OSM map, cards, forms, proposals, resources, audit log | All UI panels connected to real backend API |
| **M6** | Production frontend build & live local integration smoke check | `npm run build` + `pytest` pass, zero errors |
| **M7** | Beginner-friendly Mac `README.md` with step-by-step commands | Clear copy-paste instructions verified against project files |
