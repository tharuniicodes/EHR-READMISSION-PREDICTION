from pathlib import Path
import json
import joblib
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_DIR = BASE_DIR / "models"
MODEL_PATH = MODEL_DIR / "xgb_model.joblib"
FEATURES_PATH = MODEL_DIR / "feature_columns.json"
DEFAULTS_PATH = MODEL_DIR / "feature_defaults.json"
THRESHOLD_PATH = MODEL_DIR / "threshold.json"

model = None
feature_columns: list[str] = []
feature_defaults: dict = {}
threshold = 0.45

try:
    if MODEL_PATH.exists():
        model = joblib.load(MODEL_PATH)
    if FEATURES_PATH.exists():
        feature_columns = json.loads(FEATURES_PATH.read_text())
    if DEFAULTS_PATH.exists():
        feature_defaults = json.loads(DEFAULTS_PATH.read_text())
    if THRESHOLD_PATH.exists():
        threshold = json.loads(THRESHOLD_PATH.read_text()).get("threshold", threshold)
except Exception as e:
    print(f"Error loading model artifacts: {e}")


def _age_bucket(age: int | None) -> str:
    if age is None:
        return "[50-60)"
    bounds = [(0, 10), (10, 20), (20, 30), (30, 40), (40, 50), (50, 60), (60, 70), (70, 80), (80, 90), (90, 100)]
    for lo, hi in bounds:
        if lo <= age < hi:
            return f"[{lo}-{hi})"
    return "[90-100)"


def _sanitize_columns(columns):
    return (
        columns.astype(str)
        .str.replace("[", "(", regex=False)
        .str.replace("]", ")", regex=False)
        .str.replace("<", "lt", regex=False)
    )


def predict_from_encounter(patient: dict, encounter: dict):
    if model is None:
        raise RuntimeError("Model not loaded")

    row = dict(feature_defaults)
    row.update({
        "age": _age_bucket(patient.get("age")),
        "gender": patient.get("gender", "Unknown/Invalid"),
        "race": patient.get("race", "Unknown"),
        "change": "No",
        "diabetesMed": "No",
        "time_in_hospital": encounter.get("timeInHospital", 1) or 1,
        "num_lab_procedures": encounter.get("numProcedures", 0) or 0,
        "num_procedures": encounter.get("numProcedures", 0) or 0,
        "num_medications": encounter.get("numMedications", 0) or 0,
        "number_outpatient": encounter.get("outpatientVisits", 0) or 0,
        "number_emergency": encounter.get("emergencyVisits", 0) or 0,
        "number_inpatient": encounter.get("inpatientVisits", 0) or 0,
    })

    df_input = pd.DataFrame([row])
    df_input["total_visits"] = (
        df_input["number_outpatient"] + df_input["number_emergency"] + df_input["number_inpatient"]
    )
    df_input["total_procedures"] = df_input["num_lab_procedures"] + df_input["num_procedures"]
    df_input["med_changed"] = df_input["change"].apply(lambda x: 1 if x == "Ch" else 0)

    X_input = pd.get_dummies(df_input, drop_first=True)
    X_input.columns = _sanitize_columns(X_input.columns)
    X_input = X_input.reindex(columns=feature_columns, fill_value=0)

    prob = float(model.predict_proba(X_input)[:, 1][0])
    risk = "High" if prob >= threshold else "Low"
    return prob, risk, threshold
