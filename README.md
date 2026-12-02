## BIS 638 - Final Project

# From Emergency Department to Discharge: Mapping Patient Care Trajectories in MIMIC-IV

### SQLevitating

To start the front end:
1. Open the Codespace.
2. Get the latest code: run  git pull
3. Add the data: drag "COPY of analysis_sample.xlsx" into the Codespace Explorer,
   then move and rename it by running:
       mkdir -p data && mv "COPY of analysis_sample.xlsx" data/analysis_sample.xlsx
4. Run these commands in the terminal:
       pip install -r requirements.txt
       python build_data.py data/analysis_sample.xlsx
       python -m http.server 8000
5. Open the Ports tab and click the globe icon next to port 8000.
   (Stop the server with Ctrl+C.)

⚠️ FOR PATIENT PRIVACY: never commit visit-level data. data/, *.csv and *.xlsx are in .gitignore.
   Check with  git status  before committing, and never use  git add .

## Full data build (Colab, no Codespace needed)

The dashboard is built from all 425,087 ED visits inside the team Colab notebook, so the
visit-level table never leaves Cloud SQL and Colab. Only data.json (rounded counts of 11+ visits) comes out.

1. Start the Cloud SQL instance and run the Setup cell in the work notebook.
2. In Colab, open the Files panel and upload build_data.py and ontology.py from this repo (code only).
3. Run this cell:

       # build the dashboard data from the full analysis table
       import json
       import build_data
       COLS = """ed_stay_id, pathway, ed_disposition, first_careunit, final_outcome, hospital_expire_flag,
                 ed_los_hours, hosp_los_days, age_at_ed, age_group, sex, race_group, insurance, acuity,
                 arrival_transport, n_patient_visits, mdc_group, dx_group, ed_icd_code, ed_icd_version, ed_icd_title"""
       full = run(f"SELECT {COLS} FROM analysis")
       print("visits:", len(full))                       # should be 425087
       out = build_data.build(full)
       build_data.check_privacy(out)                     # stops here if any count under 11 slipped in
       with open("data.json", "w") as f:
           json.dump(out, f, separators=(",", ":"))
       from google.colab import files
       files.download("data.json")

4. Stop the Cloud SQL instance.
5. On GitHub, open this repo, click Add file > Upload files, drop in data.json and commit it.

## Publishing (GitHub Pages)

The page is static (index.html, style.css, data.json), so it does not need Cloud SQL once data.json is built.
Settings > Pages > Deploy from a branch > main / (root). A Pages site is public even when the repo is private,
so only publish a data.json that passed check_privacy() on the full data.
