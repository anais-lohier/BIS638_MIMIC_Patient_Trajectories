"""
Privacy checks for the repo, run by GitHub Actions on every push and pull request.

1. No visit-level files: fails if any .csv, .xlsx or file under data/ is tracked.
2. Notebooks: any tracked .ipynb must have no saved outputs (outputs can hold rows) and no
   password written into the code.
3. data.json (if committed): every count covers 11+ visits and is rounded to 5,
   and no identifiers or dates appear anywhere in it.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build_data  # noqa: E402

ID_KEYS = {"subject_id", "hadm_id", "stay_id", "ed_stay_id", "icu_stay_id", "transfer_id"}
DATE = re.compile(r"\b2[01]\d\d-\d\d-\d\d\b")   # MIMIC dates are shifted to 2100-2200

problems = []

# tracked files that should never be in the repo
tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split()
for f in tracked:
    if f.startswith("data/") or f.lower().endswith((".csv", ".xlsx", ".xls")):
        problems.append(f"visit-level file is tracked: {f}")

# notebooks: code only, no saved outputs, no password in the code
for f in tracked:
    if f.endswith(".ipynb"):
        nb = json.loads(Path(f).read_text())
        if any(c.get("outputs") for c in nb.get("cells", [])):
            problems.append(f"notebook has saved outputs (clear them before committing): {f}")
        code = "".join("".join(c.get("source", [])) for c in nb.get("cells", []))
        if re.search(r"""(password|DB_PASS)\s*=\s*["'][^"']+["']""", code, re.I):
            problems.append(f"password written into notebook code: {f}")

# data.json, if it is committed
path = Path("data.json")
if path.exists():
    raw = path.read_text()
    out = json.loads(raw)

    # same check build_data.py runs before writing the file
    try:
        build_data.check_privacy(out)
    except SystemExit as e:
        problems.append(str(e))

    # no identifier keys anywhere
    def walk(x, where):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ID_KEYS:
                    problems.append(f"identifier key in data.json: {where}.{k}")
                walk(v, f"{where}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{where}[{i}]")
    walk(out, "data")

    # no dates
    if DATE.search(raw):
        problems.append(f"date found in data.json: {DATE.search(raw).group()}")
    print(f"data.json checked ({len(raw) / 1e6:.1f} MB)")
else:
    print("no data.json committed, skipped")

if problems:
    print("PRIVACY CHECK FAILED")
    for p in problems[:20]:
        print("  " + p)
    sys.exit(1)
print("privacy checks passed")
