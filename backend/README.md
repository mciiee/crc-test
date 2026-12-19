# crc-test backend

Flask backend for the crc course requisite calculator, built on top of the
[crc-py](crc-py) library (Lark grammar parsing + adjacency-list search).

## Run

```bash
./run.sh            # creates .venv, installs deps, serves on 127.0.0.1:8000
```

or manually:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

`HOST` and `PORT` environment variables override the bind address.

## API

### `GET /api/health`

Liveness probe: `{"status": "ok"}`.

### `POST /api/calculate`

Compute every possible prerequisite path (transitive closure) for a course.

Multipart form (what the frontend sends):

| field               | meaning                                  |
| ------------------- | ---------------------------------------- |
| `course-code`       | e.g. `MATH 510`                          |
| `courses-json-file` | course database JSON file (optional: falls back to `crc-py/courses/courses-nokaz.json`, then `sample-courses.json`) |

JSON body alternative:

```json
{
  "course_code": "MATH 510",
  "courses": [
    {"code": "MATH 161", "Prerequisites": null},
    {"code": "MATH 273", "Prerequisites": "MATH 162 AND PHYS 161"}
  ]
}
```

Response:

```json
{
  "course": "MATH 510",
  "prerequisites": "MATH 407 AND MATH 411",
  "paths": [
    ["MATH 162", "MATH 273", "MATH 407", "MATH 411", "PHYS 161"],
    ["MATH 162", "MATH 274", "MATH 407", "MATH 411"]
  ]
}
```

Each entry of `paths` is one way of satisfying the prerequisites (all courses
that must be taken, transitively). `prerequisites` is the raw string from the
database. Errors return HTTP 400/404 with `{"error", "message"}`.

## Examples

```bash
# multipart (like the frontend form)
curl -F "course-code=MATH 510" \
     -F "courses-json-file=@sample-courses.json" \
     http://127.0.0.1:8000/api/calculate

# JSON body
curl -X POST http://127.0.0.1:8000/api/calculate \
     -H "Content-Type: application/json" \
     -d '{"course_code":"ECON 318","courses":'$(cat sample-courses.json)'}'

# range course: Subject "HST" BETWEEN 100 and 199
curl -F "course-code=HST 200" \
     -F "courses-json-file=@sample-courses.json" \
     http://127.0.0.1:8000/api/calculate
```

## Frontend

Run `npm run build` in `../frontend`; the backend serves `frontend/dist` at
`http://127.0.0.1:8000/`. The Vite dev server (`npm run dev`) proxies
`/api` to `http://127.0.0.1:8000`, and the API also sends CORS headers.
