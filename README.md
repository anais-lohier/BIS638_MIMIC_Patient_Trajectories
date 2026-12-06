# From Emergency Department to Discharge: Mapping Patient Care Trajectories in MIMIC-IV

BIS 638 final project, Team SQLevitating: Caprice Culkin, Caroline Gheen, Bemnet Nigatu Kinfe, Anaïs Lohier, Mesgana Solomon

**Live dashboard:** https://anais-lohier.github.io/BIS638_MIMIC_Patient_Trajectories/

**Presentation:** https://anais-lohier.github.io/BIS638_MIMIC_Patient_Trajectories/presentation/ (open in Chrome, press F for full screen, arrow keys to move; the dashboard slide needs internet)

## What this is

An interactive Sankey dashboard of all 425,087 emergency department (ED) visits in MIMIC-IV. It follows each visit from the ED diagnosis to where the patient went next (home, observation, hospital ward, ICU) and how the hospital stay ended. You can color the flow by diagnosis, triage acuity, age, sex, race and ethnicity, insurance, arrival mode or number of ED visits, click into any group, and compare age-adjusted rates.

We started with one question: does the ED diagnosis agree with the final hospital diagnosis along the care path? Exploring MIMIC showed us that every answer depends on other variables (diagnosis on acuity, race on age), so instead of narrowing to one question we built a front end that lets anyone ask their own question of the full dataset.

## How it is built

1. **SQL pipeline** (`pipeline/sql_pipeline.ipynb`, Google Colab with Cloud SQL MySQL and BigQuery): joins nine tables from the MIMIC-IV ED, hospital and ICU modules into one analysis table with one row per ED visit.
   - Every table attaches with a LEFT JOIN onto the ED visit, and a primary key on `ed_stay_id` makes the build fail if any join duplicates a visit.
   - Window functions pick each admission's first ICU unit, number each patient's visits, and keep one DRG of each type.
   - Labs run in BigQuery with time-window joins (a lab counts for a visit only if drawn between ED arrival and departure, and a lab inside two overlapping visits counts once).
   - ICD-9 and ICD-10 codes are mapped into one set of diagnosis groups, with common symptoms split out.
   - Each part is checked two ways, and a 5,000-visit sample was matched back against the database.
2. **`build_data.py`** (with `ontology.py` for the diagnosis hierarchy): turns the analysis table into `data.json`, a set of pre-built views with counts only, plus age-adjusted rates (direct standardization to all visits, three age bands).
3. **`index.html` and `style.css`**: a static page that draws the Sankey from `data.json` with Plotly. No database is needed to view it.

## Privacy

MIMIC-IV is credentialed data under the PhysioNet data use agreement. Visit-level data stays in Cloud SQL and Colab and never enters this repo, a Codespace or an AI tool. `data.json` holds only aggregates:

- Every number covers at least 11 visits, and every count is rounded to the nearest 5.
- Groups and paths under 11 visits are merged into "Other" or left out of the diagram.
- Age-adjusted rates are hidden when any age band has 1 to 10 events.
- When merging hides one of a group's outcomes completely, the group is marked with * so it never reads as a false 0%.
- No identifiers or dates are written. `build_data.py` refuses to write the file if a count of 1 to 10 slips through.

## Repo layout

```
index.html, style.css        the dashboard page
data.json                    pre-built views, counts only (built from all 425,087 ED visits)
build_data.py                analysis table -> data.json, with the privacy rules
ontology.py                  ICD chapter -> clinical concept -> diagnosis hierarchy
presentation/index.html      the class presentation, one HTML file
pipeline/sql_pipeline.ipynb  the SQL pipeline (code only, no outputs, no password)
checks/check_repo.py         privacy check on the repo and data.json
checks/check_build.py        test build on made-up data
.github/workflows/checks.yml runs both checks on every push and pull request
```

## Rebuilding data.json (team only, needs MIMIC access)

1. Start the Cloud SQL instance.
2. In Colab, run the Setup cells of `pipeline/sql_pipeline.ipynb` (the database password goes in Colab Secrets as `DB_PASS`).
3. Run:

       !git clone -q https://github.com/anais-lohier/BIS638_MIMIC_Patient_Trajectories.git repo
       import sys, json; sys.path.insert(0, "repo")
       import build_data
       COLS = """ed_stay_id, pathway, ed_disposition, first_careunit, final_outcome, hospital_expire_flag,
                 ed_los_hours, hosp_los_days, age_at_ed, age_group, sex, race_group, insurance, acuity,
                 arrival_transport, n_patient_visits, mdc_group, dx_group, ed_icd_code, ed_icd_version, ed_icd_title"""
       full = run(f"SELECT {COLS} FROM analysis")
       print("visits:", len(full))                       # should be 425087
       out = build_data.build(full)
       build_data.check_privacy(out)                     # stops if any count under 11 slipped in
       json.dump(out, open("data.json", "w"), separators=(",", ":"))

   The full build takes about 30 minutes. The data is in memory once "visits:" prints, so the instance can be stopped then.
4. Stop the Cloud SQL instance.
5. Commit `data.json` (GitHub's web upload limit is 25 MB, and the file is about 24.7 MB). The checks run on the push.

## Data

Johnson, A., Bulgarelli, L., Pollard, T., Gow, B., Moody, B., Horng, S., Celi, L. A., & Mark, R. (2024). MIMIC-IV (version 3.1). PhysioNet. https://doi.org/10.13026/kpb9-mt58

Johnson, A., Bulgarelli, L., Pollard, T., Celi, L. A., Mark, R., & Horng, S. (2023). MIMIC-IV-ED (version 2.2). PhysioNet. https://doi.org/10.13026/5ntk-km72
