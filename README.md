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

⚠️ FOR PATIENT PRIVACY: Do not commit the data. data/ and data.json are in .gitignore. Check with
   git status before committing, and never use  git add . 