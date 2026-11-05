"""Save the decision service's OpenAPI description to docs/report/data/openapi.json (pretty-printed).

Thesis material: API appendix / endpoint table (chapter 4). No figure.
Report material (thesis), not part of the running system.

GET http://127.0.0.1:8000/openapi.json (an open endpoint; no key is sent). Needs the API running.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\fetch_openapi.py
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "report" / "data" / "openapi.json"

with urllib.request.urlopen("http://127.0.0.1:8000/openapi.json", timeout=10) as r:  # nosec B310 - fixed local URL
    spec = json.loads(r.read().decode())
OUT.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
print(f"wrote {OUT}: {spec['info']['title']} {spec['info']['version']}, paths: {', '.join(spec['paths'])}")
