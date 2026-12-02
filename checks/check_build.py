"""
Build test, run by GitHub Actions: builds data.json from a made-up table with the same
columns and types as the SQL analysis table, then runs the privacy check on it.
No MIMIC data is used. This catches code changes that break the build or let small counts through.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build_data  # noqa: E402

rng = np.random.default_rng(638)
N = 6000

# made-up visits
path = rng.choice(["ED only", "ED > hospital", "ED > hospital > ICU", "ED > observation", None], N,
                  p=[.5, .25, .08, .16, .01])
admitted = pd.Series(path).isin(["ED > hospital", "ED > hospital > ICU", "ED > observation"]).values
codes = [("R079", 10, "Chest pain, unspecified", "Symptoms and signs"),
         ("78650", 9, "CHEST PAIN NOS", "Symptoms and signs"),
         ("I509", 10, "Heart failure, unspecified", "Circulatory"),
         ("486", 9, "PNEUMONIA,ORGANISM UNSPECIFIED", "Respiratory"),
         ("S0990XA", 10, "Unspecified injury of head", "Injury and poisoning"),
         (None, np.nan, None, "No ED diagnosis")]
pick = rng.integers(0, len(codes), N)

df = pd.DataFrame({
    "ed_stay_id": np.arange(N),
    "pathway": path,
    "ed_disposition": rng.choice(["HOME", "ADMITTED", "LEFT WITHOUT BEING SEEN", "TRANSFER", "ELOPED"], N),
    "first_careunit": np.where(path == "ED > hospital > ICU",
                               rng.choice(["Medical Intensive Care Unit (MICU)", "Surgical Intensive Care Unit (SICU)",
                                           "Cardiac Vascular Intensive Care Unit (CVICU)", "Neuro SICU (Neuro SICU)"], N), None),
    "final_outcome": rng.choice(["Home", "Care facility", "Hospice", "Died", "Not recorded", "Transfer"], N),
    "hospital_expire_flag": np.where(admitted, rng.choice([0, 1], N, p=[.97, .03]), np.nan),
    "ed_los_hours": rng.gamma(3, 2, N),
    "hosp_los_days": np.where(admitted, rng.gamma(2, 2, N), np.nan),
    "age_at_ed": rng.integers(18, 92, N).astype(float),
    "age_group": rng.choice(["18-24", "25-34", "35-44", "45-54", "55-64", "65-74", "75-84", "85+"], N),
    "sex": rng.choice(["F", "M", None], N, p=[.53, .469, .001]),
    "race_group": rng.choice(["White", "Black", "Hispanic/Latino", "Asian", "Other", "Unknown"], N),
    "insurance": np.where(admitted, rng.choice(["Medicare", "Medicaid", "Private", "Other"], N), None),
    "acuity": rng.choice([1, 2, 3, 4, 5, np.nan], N).astype(float),
    "arrival_transport": rng.choice(["WALK IN", "AMBULANCE", "HELICOPTER", "UNKNOWN"], N),
    "n_patient_visits": rng.integers(1, 15, N),
    "mdc_group": np.where(admitted, rng.choice(["MDC 05 Circulatory", "MDC 04 Respiratory", "MDC 06 Digestive"], N), None),
    "dx_group": [codes[i][3] for i in pick],
    "ed_icd_code": [codes[i][0] for i in pick],
    "ed_icd_version": [codes[i][1] for i in pick],
    "ed_icd_title": [codes[i][2] for i in pick],
})

# building and checking
out = build_data.build(df)
build_data.check_privacy(out)
assert out["base"]["dx"]["n"] == build_data.rnd(N), "total visits changed in the build"
print(f"build test passed: {len(out['zoom'])} zoomed views")
