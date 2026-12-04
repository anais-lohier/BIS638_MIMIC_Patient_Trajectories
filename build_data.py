"""
build_data.py — turns the visit-level data (one row per ED visit) into data.json
for the dashboard (index.html + style.css). Uses ontology.py for diagnoses.

HOW IT RUNS: in Colab, on the full analysis table, so visit-level data never leaves Cloud SQL
and Colab (see "Rebuilding data.json" in README.md). build(df) takes the table and returns the
views; check_privacy(out) stops if any small count slipped in. The command line
(python build_data.py file.csv) still works, but only where visit-level data is allowed to live:
never in a Codespace or this repo.

PRIVACY — data.json contains only pre-built views, and every number in it describes
at least MIN_CELL (11) visits:
  * Each view colours visits by ONE category at a time (e.g. diagnosis) across the four
    stages of care, so groups stay large. Zoomed views add one condition (e.g. only
    Circulatory visits) and exist only for boxes of at least ZOOM_MIN (100) visits.
  * Before anything is written, groups/pathways with fewer than 11 visits are merged
    into "Other"; anything still under 11 after merging is left out of the diagram and
    only counted as "not shown".
  * Counts of 1-10 are written as null (shown as "<11"). Averages and medians (age,
    hours in the ED, hospital stay) are written only for groups of 11 or more.
  * No identifiers, dates, or per-visit values are written.
  * Every count is then rounded to the nearest 5 (percentages use the rounded counts), so a
    hidden "<11" can't be recovered by subtracting the other numbers from a total.
  * Age-adjusted rates (direct standardization to all visits, 3 age bands) are written only
    when every band in that group has at least 11 visits, and no band has 1-10 events.
  * A group is marked "part" when privacy merging hides one of its outcomes completely
    (it had visits that went to the ICU, say, but none are drawn under it), so the page can
    say so instead of showing a misleading 0%.
  * The script refuses to write the file if any count between 1 and 10 slips through.
Keep data/ out of git (see .gitignore). data.json can be committed once check_privacy() passes.
"""

import argparse
import json
import re
from pathlib import Path

import pandas as pd

from ontology import SYMPTOMS, category_of   # diagnosis ontology (no patient data)

MIN_CELL = 11    # hide/merge anything describing 1-10 visits
ZOOM_MIN = 100   # only build zoomed views for boxes of at least this many visits
TOP_N = 15       # most groups coloured per view; the rest become "Other groups"
ROUND_TO = 5     # every count is rounded to the nearest 5, so hidden numbers can't be worked out by subtraction
TOP_NAMES = 8    # diagnoses kept per condition group at the deepest ontology level
ADJ_BANDS = [(0, 45, "<45"), (45, 65, "45-64"), (65, 200, "65+")]   # broad age bands for age adjustment
STD_WEIGHTS = {}   # share of ALL visits in each band (the standard population), set in build()

# ---------------------------------------------------------------- labels ---

DISPOSITION = {
    "HOME": "Home", "LEFT WITHOUT BEING SEEN": "Left early", "ELOPED": "Left early",
    "LEFT AGAINST MEDICAL ADVICE": "Left early", "TRANSFER": "Transferred",
}   # anything else (incl. the handful of ED deaths) -> "Other"
DISCHARGE = {
    "Home": "Home ", "Care facility": "Facility", "Hospice": "Hospice", "Died": "Died ",
    "Not recorded": "Not recorded",
}   # trailing spaces keep "Home"/"Died"/"Other" distinct from the ED column; the rest -> "Other "
ESI = {1: "ESI 1 · immediate", 2: "ESI 2 · emergent", 3: "ESI 3 · urgent",
       4: "ESI 4 · less urgent", 5: "ESI 5 · non-urgent"}
ARRIVAL = {"WALK IN": "Walk-in", "AMBULANCE": "Ambulance", "HELICOPTER": "Helicopter",
           "OTHER": "Other", "UNKNOWN": "Unknown"}

# ICD chapters behind each diagnosis group (shown in the hover card)
ICD_CHAPTERS = {
    "Infectious": ("A00–B99", "001–139"), "Neoplasms": ("C00–D49", "140–239"),
    "Blood and immune": ("D50–D89", "280–289"), "Endocrine and metabolic": ("E00–E89", "240–279"),
    "Mental and behavioral": ("F01–F99", "290–319"), "Nervous system and sense organs": ("G00–H95", "320–389"),
    "Circulatory": ("I00–I99", "390–459"), "Respiratory": ("J00–J99", "460–519"),
    "Digestive": ("K00–K95", "520–579"), "Skin": ("L00–L99", "680–709"),
    "Musculoskeletal": ("M00–M99", "710–739"), "Genitourinary": ("N00–N99", "580–629"),
    "Pregnancy": ("O00–O9A", "630–679"), "Symptoms and signs": ("R00–R99", "780–799"),
    "Other symptoms": ("R00–R99 (other)", "780–799 (other)"),
    "Injury and poisoning": ("S00–T88", "800–999"), "Health status and services": ("Z00–Z99", "V01–V91"),
}

# the categories you can colour by (data.json key -> column)
GROUP_KEYS = {
    "dx": "dx_detail", "mdc": "mdc_group", "acu": "acuity", "age": "age_group", "sex": "sex",
    "race": "race_group", "ins": "insurance", "arr": "arrival_transport", "freq": "frequency_group",
    # diagnosis ontology, 3 levels: ICD chapter -> condition group -> diagnosis
    "dx1": "dx_chapter", "dx2": "dx_concept", "dx3": "dx_leaf",
}
STANDARD = ["dx", "mdc", "acu", "age", "sex", "race", "ins", "arr", "freq"]   # usable after any zoom
ONTO_NEXT = {"dx1": "dx2", "dx2": "dx3"}       # clicking a box at one level opens the next
STAGE_KEYS = {"leave": "leave", "hosp": "hosp", "dis": "dis"}   # stages 2-4 of the diagram


def dotted(code, version):
    """Write ICD codes the usual way: R079 -> R07.9, 78650 -> 786.50, E8889 -> E888.9"""
    code = str(code).replace(".", "").upper()
    if version == 9 and code.startswith("E"):
        return code[:4] + ("." + code[4:] if len(code) > 4 else "")
    return code[:3] + ("." + code[3:] if len(code) > 3 else "")


def symptom_group(code, version):
    name = category_of("Symptoms and signs", code, version)
    return name if name == "Other symptoms" else f"{name} (symptom)"


def frequency_group(n):
    if pd.isna(n):
        return "Unknown"
    n = int(n)
    return "1 visit" if n == 1 else "2-3 visits" if n <= 3 else "4-9 visits" if n <= 9 else "10+ visits"


def short_icu(name):
    if pd.isna(name):
        return None
    return name[name.find("(") + 1:name.find(")")] if "(" in name else name


def clean_title(t):
    """Merge ICD-9 / ICD-10 wordings of the same thing ("Chest pain nos" = "Chest pain, unspecified")."""
    if pd.isna(t):
        return None
    t = re.sub(r"[,;]", " ", str(t).lower())
    t = re.sub(r"\b(unspecified|unsp|nos|nec)\b", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" -/")
    return t.capitalize() or None


# ------------------------------------------------------------- prepare ---

def load(path: Path) -> pd.DataFrame:
    if path.suffix.lower() in {".xlsx", ".xls"}:
        return pd.read_excel(path, dtype={"ed_icd_code": str})
    return pd.read_csv(path, low_memory=False, dtype={"ed_icd_code": str})


def add_ontology(df):
    """Level 1 = ICD chapter, level 2 = clinical concept (ICD-9 and ICD-10 merged),
    level 3 = cleaned diagnosis title. Rare titles fold into one box per concept."""
    df["dx_chapter"] = df["dx_group"].fillna("Unknown")
    df["dx_concept"] = [category_of(ch, c, v) for ch, c, v in
                        zip(df["dx_chapter"], df["ed_icd_code"], df["ed_icd_version"])]
    counts = df["dx_name"].groupby(df["dx_concept"]).value_counts()
    keep = set()
    for concept, vc in counts.groupby(level=0):
        vc = vc.droplevel(0)
        keep |= {(concept, t) for t in vc[vc >= MIN_CELL].index[:TOP_NAMES]}
    df["dx_leaf"] = [t if (c, t) in keep else f"Other: {c.lower()}" for c, t in zip(df["dx_concept"], df["dx_name"])]


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["frequency_group"] = df["n_patient_visits"].map(frequency_group)
    # MIMIC records insurance on hospital admissions only, so ED-only visits have none
    df["insurance"] = df["insurance"].fillna("Not recorded (ED only)")
    df["acuity"] = df["acuity"].map(lambda a: ESI.get(int(a), "Unknown") if pd.notna(a) else "Unknown")
    df["dx_detail"] = df["dx_group"]
    sx = df["dx_group"] == "Symptoms and signs"
    df.loc[sx, "dx_detail"] = [symptom_group(c, v) for c, v in zip(df.loc[sx, "ed_icd_code"], df.loc[sx, "ed_icd_version"])]
    df["dx_name"] = df["ed_icd_title"].map(clean_title)
    add_ontology(df)
    for col in ["sex", "age_group", "race_group", "arrival_transport", "dx_detail", "dx_leaf"]:
        df[col] = df[col].fillna("Unknown")
    df["mdc_group"] = df["mdc_group"].fillna("Not admitted")
    df["arrival_transport"] = df["arrival_transport"].replace(ARRIVAL)

    # the four stages of care
    path = df["pathway"].fillna("Unknown")
    df["admitted"] = path.isin(["ED > hospital", "ED > hospital > ICU", "ED > observation"])
    leave = df["ed_disposition"].map(DISPOSITION).fillna("Other")
    leave = leave.mask(path == "ED > observation", "Observation")
    df["leave"] = leave.mask(path.isin(["ED > hospital", "ED > hospital > ICU"]), "Admitted")
    icu = df["first_careunit"].map(short_icu)
    top_icu = icu[path == "ED > hospital > ICU"].value_counts().index[:4]
    icu = icu.where(icu.isin(top_icu), "Other ICU")
    hosp = pd.Series("Ward", index=df.index).mask(path == "ED > hospital > ICU", icu)
    df["hosp"] = hosp.where(df["admitted"], "")
    df["dis"] = df["final_outcome"].map(DISCHARGE).fillna("Other ").where(df["admitted"], "")
    df["icu"] = ~df["hosp"].isin(["", "Ward"])
    df["died"] = df["hospital_expire_flag"].eq(1)
    age = pd.to_numeric(df["age_at_ed"], errors="coerce")
    df["adj_band"] = None
    for lo, hi, name in ADJ_BANDS:
        df.loc[(age >= lo) & (age < hi), "adj_band"] = name
    for col in list(GROUP_KEYS.values()) + list(STAGE_KEYS.values()):
        df[col] = df[col].astype(str)
    return df


# ---------------------------------------------------------- safe stats ---

def small(n):
    return 0 < n < MIN_CELL


def rnd(n):
    """Round a count to the nearest ROUND_TO (0 stays 0)."""
    return int(ROUND_TO * round(int(n) / ROUND_TO))


def safe_count(n):
    """1-10 -> None (shown as "<11"); everything else rounded to the nearest 5."""
    n = int(n)
    return None if small(n) else rnd(n)


def safe_num(s, how):
    s = pd.to_numeric(s, errors="coerce").dropna()
    if len(s) < MIN_CELL:
        return None
    return round(float(s.median() if how == "median" else s.mean()), 1)


def stats(g):
    return {"n": rnd(len(g)), "died": safe_count(g["died"].sum()), "age": safe_num(g["age_at_ed"], "mean"),
            "ed": safe_num(g["ed_los_hours"], "mean"), "edMed": safe_num(g["ed_los_hours"], "median"),
            "los": safe_num(g["hosp_los_days"], "mean"), "losMed": safe_num(g["hosp_los_days"], "median")}


def counts_list(series):
    return [[k, safe_count(v)] for k, v in series.value_counts().items()]


def age_adjusted(v):
    """Direct age standardization: the rate this group would have if its visits had the same
    age mix as ALL visits (3 broad bands). Returned only when every band has >= 11 visits in
    this group, so no rate rests on a tiny stratum; otherwise None. A rate is also left out
    when its total events, or the events in any one band, are 1-10, so a small count can't be
    worked back out of the rate and the band sizes."""
    sizes = v["adj_band"].value_counts()
    if any(sizes.get(band, 0) < MIN_CELL for band in STD_WEIGHTS):
        return None
    out = {}
    for flag in ("admitted", "icu", "died"):
        band_events = v.groupby("adj_band")[flag].sum()
        # same rule as the plain count, applied to the total and to each age band
        if small(v[flag].sum()) or any(small(band_events.get(band, 0)) for band in STD_WEIGHTS):
            out[flag] = None
            continue
        rate = v.groupby("adj_band")[flag].mean()
        out[flag] = round(float(sum(w * rate[band] for band, w in STD_WEIGHTS.items())), 3)
    return {"adm": out["admitted"], "icu": out["icu"], "died": out["died"]}


# --------------------------------------------------------------- views ---

PATH = ["grp", "leave", "hosp", "dis"]


def safe_rows(v: pd.DataFrame, gcol: str):
    """Give each visit a group (top groups, rest "Other groups"), then merge small pathways
    step by step until every (group, ED exit, hospital, discharge) cell has >= 11 visits.
    Visits still in a cell under 11 are left out of the diagram (returned as a count)."""
    v = v.copy()
    sizes = v[gcol].value_counts()
    top = [g for g in sizes.index if sizes[g] >= MIN_CELL][:TOP_N]
    v["grp"] = v[gcol].where(v[gcol].isin(top), "Other groups")

    def is_small():
        return v.groupby(PATH)["grp"].transform("size") < MIN_CELL

    v.loc[is_small(), "grp"] = "Other groups"                       # 1. small group threads -> Other groups
    m = is_small() & (v["dis"] != "")
    v.loc[m, "dis"] = "Other "                                        # 2. rare discharge -> Other
    m = is_small() & v["icu"]
    v.loc[m, "hosp"] = "Other ICU"                                    # 3. rare ICU unit -> Other ICU
    keep = ~is_small()                                                # 4. anything still small: not drawn
    return v[keep], int((~keep).sum())


def build_view(v: pd.DataFrame, gkey: str) -> dict:
    gcol = GROUP_KEYS[gkey]
    kept, hidden = safe_rows(v, gcol)

    # groups where privacy merging hides an outcome completely: the group has visits with that
    # outcome (ED exit, ICU, discharge) but none of them are drawn under the group, so it would
    # read as 0%. Written as yes/no only, never a count.
    partial = set()
    for g, drawn in kept[kept["grp"] != "Other groups"].groupby("grp"):
        orig = v[v[gcol] == g]
        for col in ("leave", "dis"):
            had = set(orig.loc[orig[col] != "", col]) - set(drawn.loc[drawn[col] != "", col])
            if had:
                partial.add(g)
        if orig["icu"].any() and not drawn["icu"].any():
            partial.add(g)

    nodes = []
    for s, col in enumerate(PATH):
        for name, g in kept[kept[col] != ""].groupby(col):
            node = {"s": s, "name": name, **stats(g)}
            if s == 0 and name in partial:
                node["part"] = True
            nodes.append(node)
    links = []
    for s in range(3):
        a, b = PATH[s], PATH[s + 1]
        for (an, bn, grp), g in kept[kept[b] != ""].groupby([a, b, "grp"]):
            links.append({"s": s, "a": an, "b": bn, "grp": grp, **stats(g)})

    folded = sorted(set(v[gcol]) - set(kept.loc[kept["grp"] != "Other groups", "grp"]))
    others = sorted(([name, safe_count((v[gcol] == name).sum())] for name in folded), key=lambda kv: -(kv[1] or 0))

    adm = v[v["admitted"] & ~v["insurance"].str.startswith("Not recorded")]
    panel = {
        "n": rnd(len(v)), "adm": safe_count(v["admitted"].sum()), "icu": safe_count(v["icu"].sum()),
        "died": safe_count(v["died"].sum()), "age": safe_num(v["age_at_ed"], "mean"),
        "ed": safe_num(v["ed_los_hours"], "mean"), "edMed": safe_num(v["ed_los_hours"], "median"),
        "edN": safe_count(v["ed_los_hours"].notna().sum()),
        "los": safe_num(v["hosp_los_days"], "mean"), "losMed": safe_num(v["hosp_los_days"], "median"),
        "losN": safe_count(v["hosp_los_days"].notna().sum()), "ageN": safe_count(v["age_at_ed"].notna().sum()),
        "adj": age_adjusted(v),
        "demo": {"age": counts_list(v["age_group"]), "sex": counts_list(v["sex"]),
                 "race": counts_list(v["race_group"]), "ins": counts_list(adm["insurance"])},
    }
    return {"n": rnd(len(v)), "hidden": safe_count(hidden), "nodes": nodes, "links": links, "others": others, "panel": panel}


def zoomable(v: pd.DataFrame) -> bool:
    """Worth its own diagram: >= ZOOM_MIN visits and >= 2 pathways with >= 11 visits each."""
    if len(v) < ZOOM_MIN:
        return False
    return int((v.groupby(["leave", "hosp", "dis"]).size() >= MIN_CELL).sum()) >= 2


def colourings_for(ckey):
    """Which 'colour by' options a zoomed view offers."""
    ks = [k for k in STANDARD if k != ckey]
    if ckey in ONTO_NEXT:                      # ontology: open the next level, diagnosis already chosen
        ks = [ONTO_NEXT[ckey]] + [k for k in ks if k != "dx"]
    return ks


def build(df: pd.DataFrame) -> dict:
    df = prepare(df)
    bands = df["adj_band"].dropna()
    STD_WEIGHTS.clear()
    STD_WEIGHTS.update({name: float((bands == name).mean()) for _, _, name in ADJ_BANDS})
    out = {"minCell": MIN_CELL, "zoomMin": ZOOM_MIN, "base": {}, "zoom": {}, "zoomable": {}}
    for gkey in STANDARD + ["dx1"]:
        out["base"][gkey] = build_view(df, gkey)

    # zoomed views: one condition (a group, an ontology level, or a stage box)
    conditions = [(k, GROUP_KEYS[k]) for k in STANDARD + ["dx1", "dx2"]] + list(STAGE_KEYS.items())
    for ckey, ccol in conditions:
        for cval in sorted(df[ccol].unique()):
            if cval == "":
                continue
            sub = df[df[ccol] == cval]
            if not zoomable(sub):
                continue
            ks = colourings_for(ckey)
            out["zoomable"][f"{ckey}={cval}"] = ks
            for gkey in ks:
                out["zoom"][f"{ckey}={cval}|{gkey}"] = build_view(sub, gkey)

    # top ED diagnoses per box (only names seen in >= 11 visits), with % admitted
    cols = list(GROUP_KEYS.values()) + list(STAGE_KEYS.values())
    small_df = df[["dx_name", "admitted"] + cols].assign(all="__all__")

    def top_titles(col):
        g = small_df.groupby([col, "dx_name"]).agg(n=("admitted", "size"), adm=("admitted", "sum")).reset_index()
        totals = small_df.groupby(col).size()
        g = g[g["n"] >= MIN_CELL].copy()
        g["nR"] = g["n"].map(rnd)                                    # shares come from rounded counts
        g["share"] = (g["nR"] / g[col].map(totals).map(rnd)).round(3)
        g = g.sort_values("share", ascending=False).groupby(col).head(5)
        return {v: [{"t": r.dx_name, "share": r.share, "n": int(r.nR),
                     "adm": round(rnd(r.adm) / r.nR, 3) if r.adm >= MIN_CELL else None,
                     "admN": rnd(r.adm) if r.adm >= MIN_CELL else None}
                    for r in rows.itertuples()] for v, rows in g.groupby(col) if v != ""}

    out["topDx"] = {"__all__": top_titles("all").get("__all__", [])}
    for key, col in {**GROUP_KEYS, **STAGE_KEYS}.items():
        out["topDx"][key] = top_titles(col)

    # ontology: the most common ICD-10 / ICD-9 code behind each diagnosis name and each
    # condition group (>= 11 visits), so the page can show both vocabularies landing on one node
    def top_codes(col):
        codes = {}
        for (name, ver), g in df.dropna(subset=[col, "ed_icd_code"]).groupby([col, "ed_icd_version"]):
            vc = g["ed_icd_code"].value_counts()
            if vc.iloc[0] >= MIN_CELL:
                codes.setdefault(name, {})[f"icd{int(ver)}"] = dotted(vc.index[0], int(ver))
        return codes
    out["dxCodes"] = top_codes("dx_name")
    out["conceptCodes"] = top_codes("dx_concept")
    chapters = {g: f"ICD-10 {a} · ICD-9 {b}" for g, (a, b) in ICD_CHAPTERS.items()}
    for name, icd10, icd9 in SYMPTOMS:
        chapters[f"{name} (symptom)"] = f"ICD-10 {', '.join(icd10)} · ICD-9 {', '.join(dotted(c, 9) for c in icd9)}"
    out["chapters"] = chapters
    named = ~df["dx_concept"].str.startswith(("Other", "Unknown"))
    out["ontology"] = {"mapped": round(float(named.mean()), 3),
                       "icd9": rnd((df["ed_icd_version"] == 9).sum()), "icd10": rnd((df["ed_icd_version"] == 10).sum())}
    report_unmapped(df)
    out["synthetic"] = bool("is_synthetic" in df and df["is_synthetic"].eq(1).all())
    return out


def report_unmapped(df):
    """Print (never save) what the ontology doesn't cover yet, so we know what to add to ontology.py.
    "Mapped" = the visit's ED diagnosis matched a named condition group, not "Other ..." / "Unknown"."""
    named = ~df["dx_concept"].str.startswith(("Other", "Unknown"))
    print(f"\nOntology coverage: {named.sum():,} of {len(df):,} visits ({named.mean():.1%}) matched a named condition group.")
    by_ch = (~named).groupby(df["dx_chapter"]).sum().sort_values(ascending=False)
    print("Unmatched visits by chapter:")
    for ch, n in by_ch[by_ch >= MIN_CELL].items():
        print(f"  {n:6,}  {ch}")
    top = df[~named].groupby(["dx_chapter", "dx_name"]).size().sort_values(ascending=False)
    top = top[top >= MIN_CELL].head(30)
    print(f"Most common unmatched diagnoses (>= {MIN_CELL} visits; safe to share, no patient data):")
    for (ch, name), n in top.items():
        print(f"  {n:6,}  {ch} | {name}")
    print()


def check_privacy(out: dict):
    """Stop if any count between 1 and 10 slipped into the file."""
    bad = []

    def walk(x, where):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("n", "died", "adm", "icu", "edN", "losN", "ageN", "hidden", "admN") and isinstance(v, int) and (0 < v < 10 or v % ROUND_TO):
                    bad.append(f"{where}.{k}={v}")
                walk(v, f"{where}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                if isinstance(v, list) and len(v) == 2 and isinstance(v[1], int) and (0 < v[1] < 10 or v[1] % ROUND_TO):
                    bad.append(f"{where}[{i}]={v}")
                walk(v, f"{where}[{i}]")
    walk({"base": out["base"], "zoom": out["zoom"], "topDx": out["topDx"]}, "data")
    if bad:
        raise SystemExit(f"privacy check failed: {len(bad)} small or unrounded counts, e.g. {bad[:3]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path, help="CSV or XLSX with one row per ED visit")
    ap.add_argument("--out", type=Path, default=Path("data.json"))
    args = ap.parse_args()

    out = build(load(args.input))
    check_privacy(out)
    args.out.write_text(json.dumps(out, separators=(",", ":")))
    hidden = out["base"]["dx"]["hidden"]
    hidden = "fewer than 11" if hidden is None else f"{hidden:,}"
    print(f"wrote {args.out} — {out['base']['dx']['n']:,} visits, {len(out['zoom']):,} zoomed views, "
          f"{args.out.stat().st_size / 1e6:.1f} MB · every number covers >= {MIN_CELL} visits, rounded to {ROUND_TO} "
          f"({hidden} visits in very small pathways not drawn)")


if __name__ == "__main__":
    main()
