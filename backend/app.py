#!/usr/bin/env python3
"""Backend for crc-frontend.

Flask server that wraps the crc-py library (course requisite calculator):

  - POST /api/calculate  -> compute the transitive closure of all
                            prerequisite combinations for a course
  - GET  /api/health     -> liveness probe

Input to /api/calculate (either one):
  * multipart/form-data:  "course-code" (string) + "courses-json-file" (file)
  * application/json:     {"course_code": "MATH 510", "courses": [ ... ]}

The "courses" JSON is the course database in the same format crc-py's
graphs.main() reads (list of {"code": ..., "Prerequisites": ...}).

Static files from ../frontend/dist are served at "/" when a build exists.
"""

import json
import os
import sys
import threading
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

BACKEND_DIR = Path(__file__).resolve().parent
CRC_PY_DIR = BACKEND_DIR / "crc-py"
FRONTEND_DIST = BACKEND_DIR.parent / "frontend" / "dist"
COURSES_NOKAZ_JSON = CRC_PY_DIR / "courses" / "courses-nokaz.json"
DEFAULT_COURSES_JSON = BACKEND_DIR / "sample-courses.json"

# crc-py is normally installed as a package (``pip install -e crc-py``);
# keeping its source dir on sys.path makes the app work either way.
if str(CRC_PY_DIR) not in sys.path:
    sys.path.insert(0, str(CRC_PY_DIR))

from crc_py.graphs import AdjacencyList, possible_paths  # noqa: E402
from crc_py.parser import Parser  # noqa: E402

app = Flask(__name__, static_folder=None)

# --------------------------------------------------------------------------
# crc-py plumbing
# --------------------------------------------------------------------------

_parser_lock = threading.Lock()  # a Lark parser instance is not thread-safe
_parser = None


def get_parser() -> Parser:
    """Return a lazily created Parser (cached; guarded by a lock)."""
    global _parser
    with _parser_lock:
        if _parser is None:
            # No filepath -> Parser loads the packaged grammar
            # (crc_py/grammar/expr.lark) via importlib.resources.
            _parser = Parser()
        return _parser


def transform_with_lock(parser: Parser, text: str):
    """Parse + transform one prerequisite expression, thread-safely."""
    with _parser_lock:
        return parser.transform(text)


def build_database(courses: list, parser: Parser) -> tuple[AdjacencyList, dict]:
    """Build crc-py's AdjacencyList from the uploaded course database.

    Each entry must be a dict with a "code" and an optional
    "Prerequisites" string (the same format crc-py parses).

    Returns the AdjacencyList plus a map of course code -> raw
    prerequisite string (the parsed objects can't be JSON-serialized).
    """
    db = AdjacencyList()
    raw = {}
    for i, entry in enumerate(courses):
        if not isinstance(entry, dict):
            raise ValueError(f"courses[{i}] is not an object")
        code = entry.get("code")
        if not code:
            continue
        entry_course = transform_with_lock(parser, code)
        key = entry_course.code()
        prereqs = entry.get("Prerequisites")
        parsed = transform_with_lock(parser, prereqs) if prereqs else None
        db.add_entry_prereq(key, parsed)
        raw[key] = prereqs
    return db, raw


def parse_course(raw: str, parser: Parser):
    """Parse a single course code (e.g. "MATH 161") into a Course."""
    return transform_with_lock(parser, raw)


def compute_paths(db: AdjacencyList, course) -> list[list[str]]:
    """All transitive-closure prerequisite combinations, sorted + deduped."""
    paths = []
    for path_set in possible_paths(db, course):
        path = sorted(path_set)
        if path and path not in paths:
            paths.append(path)
    return paths


# --------------------------------------------------------------------------
# API routes
# --------------------------------------------------------------------------


@app.get("/api/health")
def health():
    return jsonify({"status": "ok"})


@app.post("/api/calculate")
def calculate():
    course_code_raw = None
    courses_payload = None

    if request.is_json:
        body = request.get_json(silent=True) or {}
        course_code_raw = body.get("course_code")
        courses_payload = body.get("courses")
    else:
        course_code_raw = request.form.get("course-code")
        upload = request.files.get("courses-json-file")
        if upload:
            try:
                courses_payload = json.loads(upload.read().decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                return (
                    jsonify(
                        {
                            "error": "invalid_json",
                            "message": f"Uploaded file is not valid JSON: {exc}",
                        }
                    ),
                    400,
                )

    if not course_code_raw or not str(course_code_raw).strip():
        return (
            jsonify(
                {
                    "error": "missing_course_code",
                    "message": "Provide a course code, e.g. MATH 161.",
                }
            ),
            400,
        )

    # No database supplied: fall back to crc-py's courses-nokaz.json,
    # then to the bundled sample for quick tests.
    if courses_payload is None:
        default_db = (
            COURSES_NOKAZ_JSON if COURSES_NOKAZ_JSON.is_file() else DEFAULT_COURSES_JSON
        )
        if default_db.is_file():
            with open(default_db, "r", encoding="utf-8") as fh:
                courses_payload = json.load(fh)
        else:
            return (
                jsonify(
                    {
                        "error": "missing_database",
                        "message": "Upload a courses JSON file or provide "
                        '"courses" in the JSON body.',
                    }
                ),
                400,
            )

    # Be lenient: accept either a bare array or {"courses": [...]}.
    if isinstance(courses_payload, dict) and "courses" in courses_payload:
        courses_payload = courses_payload["courses"]

    if not isinstance(courses_payload, list):
        return (
            jsonify(
                {
                    "error": "invalid_database",
                    "message": "The courses database must be a JSON array.",
                }
            ),
            400,
        )

    try:
        parser = get_parser()
    except Exception as exc:
        return jsonify({"error": "internal", "message": str(exc)}), 500

    try:
        db, raw_prereqs = build_database(courses_payload, parser)
    except Exception as exc:  # Lark parse errors + transformer RuntimeErrors
        return (
            jsonify(
                {
                    "error": "parse_failed",
                    "message": f"Failed to parse the course database: {exc}",
                }
            ),
            400,
        )

    try:
        course = parse_course(str(course_code_raw).strip(), parser)
    except Exception as exc:
        return (
            jsonify(
                {
                    "error": "parse_failed",
                    "message": f"Failed to parse course code "
                    f'"{course_code_raw}": {exc}',
                }
            ),
            400,
        )

    code = course.code()
    if code not in db.hmap:
        return (
            jsonify(
                {
                    "error": "course_not_found",
                    "message": f'Course "{code}" is not in the database.',
                }
            ),
            404,
        )

    raw_prereqs = raw_prereqs.get(code)
    paths = compute_paths(db, course)

    return jsonify(
        {
            "course": code,
            "prerequisites": raw_prereqs,  # string or null
            "paths": paths,
        }
    )


# --------------------------------------------------------------------------
# CORS (so the Vite dev server on another port can call the API)
# --------------------------------------------------------------------------


@app.after_request
def add_cors_headers(response):
    origin = request.headers.get("Origin")
    response.headers["Access-Control-Allow-Origin"] = origin or "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Vary"] = "Origin"
    return response


@app.route("/api/calculate", methods=["OPTIONS"])
def calculate_preflight():
    return ("", 204)


# --------------------------------------------------------------------------
# Serve the built frontend (frontend/dist) when available
# --------------------------------------------------------------------------


@app.route("/")
@app.route("/<path:filename>")
def serve_frontend(filename=None):
    if not FRONTEND_DIST.is_dir():
        return (
            "Frontend build not found. Run `npm run build` in ../frontend, "
            "or use the Vite dev server and call /api/calculate directly.",
            404,
        )
    target = FRONTEND_DIST / (filename or "index.html")
    if target.is_file():
        return send_from_directory(FRONTEND_DIST, filename or "index.html")
    # SPA fallback
    return send_from_directory(FRONTEND_DIST, "index.html")


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    app.run(host=host, port=port, debug=True)
