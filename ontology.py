"""
ontology.py — a small, hand-curated diagnosis ontology for ED visits.

Three levels, each one an "is-a" step:

    chapter    ICD chapter                  e.g. Circulatory
      category clinical concept             e.g. Heart failure     <- ICD-9 and ICD-10 meet here
        diagnosis one (cleaned) ICD title   e.g. Congestive heart failure

The category level plays the role of a UMLS concept or an AHRQ CCSR category: a single
node that codes from both ICD versions point to (MIMIC spans the Oct 2015 ICD-9 -> ICD-10
switch, so the same condition appears under two vocabularies).

Patterns are regular expressions matched at the START of the code, written without dots
(I50 matches I50, I509, I5023 ...; 428 matches 4280, 42831 ...). Codes in a chapter that
match no category fall into "Other <chapter>".

This file holds no patient data and is safe to commit.
"""

import re

# Symptom chapter (ICD-10 R00-R99, ICD-9 780-799): split by the symptom itself.
#   (category, ICD-10 prefixes, ICD-9 prefixes)
SYMPTOMS = [
    ("Chest pain",           ("R07",), ("7865",)),
    ("Abdominal pain",       ("R10",), ("7890",)),
    ("Headache",             ("R51",), ("7840",)),
    ("Fainting / dizziness", ("R55", "R42"), ("7802", "7804")),
    ("Fever",                ("R50",), ("7806",)),
    ("Breathing / cough",    ("R06", "R05"), ("7860", "7862")),
    ("Confusion / weakness", ("R41", "R53"), ("7809", "7807")),
]

# chapter -> [(category, ICD-10 regex, ICD-9 regex)]
CATEGORIES = {
    "Circulatory": [
        ("Heart attack (AMI)",            r"I2[12]",          r"410"),
        ("Other ischemic heart disease",  r"I2[045]",         r"41[1-4]"),
        ("Heart failure",                 r"I50",             r"428"),
        ("Arrhythmia",                    r"I4[789]",         r"427"),
        ("Hypertension",                  r"I1[0-6]",         r"40[1-5]"),
        ("Stroke",                        r"I6[0-4]",         r"43[0-4]|436"),
        ("Blood clot (PE / DVT)",         r"I26|I8[02]",      r"4151|453"),
    ],
    "Respiratory": [
        ("Pneumonia",                     r"J1[2-8]",         r"48[0-6]"),
        ("COPD and asthma",               r"J4[45]",          r"49[1236]"),
        ("Upper respiratory infection",   r"J0[0-6]",         r"46[0-5]"),
        ("Respiratory failure",           r"J96",             r"5188[124]"),
    ],
    "Digestive": [
        ("GI bleeding",                   r"K92[012]|K625",   r"578|5693"),
        ("Gallbladder and pancreas",      r"K8[0-7]",         r"57[4-7]"),
        ("Appendicitis",                  r"K3[5-7]",         r"54[0-3]"),
        ("Bowel obstruction",             r"K56",             r"560"),
        ("Liver disease",                 r"K7[0-7]",         r"57[0-3]"),
        ("Stomach and esophagus",         r"K2\d|K3[01]",     r"53[0-7]"),
    ],
    "Genitourinary": [
        ("Urinary tract infection",       r"N390|N30",        r"5990|595"),
        ("Kidney injury and failure",     r"N1[7-9]",         r"58[4-6]"),
        ("Kidney stones",                 r"N2[0-3]",         r"59[24]"),
    ],
    "Infectious": [
        ("Sepsis",                        r"A4[01]",          r"038"),
        ("Intestinal infection",          r"A0\d",            r"00\d"),
    ],
    "Endocrine and metabolic": [
        ("Diabetes",                      r"E0[89]|E1[0-3]",  r"250"),
        ("Fluid and electrolytes",        r"E8[67]",          r"276"),
        ("Thyroid",                       r"E0[0-7]",         r"24[0-6]"),
    ],
    "Mental and behavioral": [
        ("Alcohol use",                   r"F10",             r"291|303|3050"),
        ("Other substance use",           r"F1[1-9]",         r"292|304|305[1-9]"),
        ("Depression and anxiety",        r"F3[23]|F4[0-3]",  r"296[23]|300|309|311"),
        ("Psychosis and bipolar",         r"F2\d|F3[01]",     r"295|297|298|296[0145]"),
    ],
    "Nervous system and sense organs": [
        ("Seizure and epilepsy",          r"G4[01]",          r"345"),
        ("Migraine",                      r"G43",             r"346"),
        ("Eye and ear",                   r"H",               r"3[6-8]\d"),
    ],
    "Injury and poisoning": [
        ("Head injury",                   r"S06",             r"85[0-4]"),
        ("Fracture",                      r"S\d2",            r"8[0-2]\d"),
        ("Sprain and dislocation",        r"S\d3",            r"8[34]\d"),
        ("Wound and bruise",              r"S\d[01]",         r"8[7-9]\d|9[12]\d"),
        ("Poisoning and overdose",        r"T3[6-9]|T[45]\d|T6[0-5]", r"9[6-8]\d"),
        ("Complication of care",          r"T8[0-8]",         r"99[6-9]"),
    ],
    "Musculoskeletal": [
        ("Back and neck pain",            r"M54|M4[78]|M5[01]", r"72[0-4]"),
        ("Joints and arthritis",          r"M[01]\d|M25",     r"71\d"),
    ],
    "Skin": [
        ("Cellulitis and abscess",        r"L0[23]",          r"68[12]"),
    ],
}

_COMPILED = {
    ch: [(name, re.compile(p10), re.compile(p9)) for name, p10, p9 in cats]
    for ch, cats in CATEGORIES.items()
}


def _clean(code):
    return str(code).replace(".", "").upper().strip()


def symptom_name(code, version):
    """Symptom category for an R / 780-799 code, or None."""
    code = _clean(code)
    for name, icd10, icd9 in SYMPTOMS:
        if code.startswith(icd10 if int(version) == 10 else icd9):
            return name
    return None


def category_of(chapter, code, version):
    """Level-2 concept for one ED diagnosis. Both ICD versions land on the same name."""
    if not isinstance(chapter, str) or not chapter or chapter == "Unknown":
        return "Unknown"
    if code is None or (isinstance(code, float) and code != code) or version != version:
        return f"Other {chapter.lower()}"
    if chapter == "Symptoms and signs":
        return symptom_name(code, version) or "Other symptoms"
    code = _clean(code)
    for name, r10, r9 in _COMPILED.get(chapter, []):
        if (r10 if int(version) == 10 else r9).match(code):
            return name
    return f"Other {chapter.lower()}"
