# crc-test

Test app for [crc-py](backend/crc-py) - a course requisite calculator. Frontend submits a course code (and optionally a course database), and the backend parses prerequisite expressions with crc-py's Lark grammar and returns every possible way to satisfy them (transitive closure).

## Repository layout

| Path               | What it is                                                        |
| ------------------ | ----------------------------------------------------------------- |
| `backend/`         | Flask app that wraps crc-py (`app.py`, `run.sh`, `requirements.txt`) |
| `backend/crc-py/`  | The [crc-py](https://github.com/mciiee/crc-py) library (git submodule) |
| `frontend/`        | Vite + Tailwind app (git submodule, [crc-frontend](https://github.com/mciiee/crc-frontend)) |

## Requirements

- Python >= 3.12 (tested on 3.14)
- Node.js (only needed to build the frontend; a prebuilt `frontend/dist` also works)

## Quick start

```bash
# 1. clone with submodules
git clone --recurse-submodules <this-repo>
cd crc-test

# 2. build the frontend (skip if frontend/dist already exists)
cd frontend && npm install && npm run build && cd ..

# 3. run the backend (creates backend/.venv on first run)
cd backend && ./run.sh
```

Open http://127.0.0.1:8000 — the backend serves both the built frontend and
the API. Enter a course code (e.g. `MATH 510`), optionally upload a course
database JSON file (otherwise `backend/crc-py/courses/courses-nokaz.json` is
used), and press **Calculate**.

Run the server manually (skip dependency reinstall):

```bash
cd backend && .venv/bin/python app.py
```

`HOST` and `PORT` environment variables override the bind address
(default `127.0.0.1:8000`).

## Development

```bash
# backend (auto-reloads on crc-py edits)
cd backend && .venv/bin/python app.py

# frontend (Vite dev server, proxies /api -> 127.0.0.1:8000)
cd frontend && npm run dev
```

The backend's requirements install crc-py in editable mode
(`pip install -e ./crc-py`), so edits to the submodule are picked up
immediately.

## API

Full reference in [backend/README.md](backend/README.md). Summary:

### `GET /api/health`

Liveness probe → `{"status": "ok"}`.

### `POST /api/calculate`

Multipart form (what the frontend sends):

| field               | meaning                                       |
| ------------------- | --------------------------------------------- |
| `course-code`       | e.g. `MATH 510`                               |
| `courses-json-file` | course database JSON (optional)               |

JSON body alternative:

```json
{
  "course_code": "MATH 510",
  "courses": [ { "code": "MATH 161", "Prerequisites": null } ]
}
```

Response:

```json
{
  "course": "MATH 425",
  "prerequisites": "MATH 321 OR ECON 211",
  "paths": [
    ["MATH 161", "MATH 162", "MATH 321"],
    ["ECON 101", "ECON 102", "ECON 211"]
  ]
}
```

`paths` lists every way to satisfy the prerequisites; each entry contains all
courses needed along that way, transitively. Errors return HTTP 400/404 with
`{"error", "message"}`.

### Course database format

A JSON array in the same shape crc-py reads:

```json
[
  { "code": "MATH 510", "Prerequisites": "MATH 361" },
  { "code": "MATH 425", "Prerequisites": "MATH 321 OR ECON 211" },
  { "code": "HST 200",  "Prerequisites": "Subject \"HST\" BETWEEN 100 and 199" }
]
```

Supported prerequisite syntax: atomic courses (`MATH 161`), conjunctions
(`AND`), disjunctions (`OR`), parentheses, adjoin courses
(`MATH 161/MATH 162` — take either), and ranges
(`Subject "HST" BETWEEN 100 and 199`).

Fallback chain when no file is uploaded:
-> `backend/sample-courses.json` -> `backend/crc-py/courses/courses-nokaz.json`.
