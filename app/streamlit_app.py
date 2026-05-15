from pathlib import Path
import json

import pandas as pd
import streamlit as st
import joblib

st.set_page_config(page_title="Readmission Risk", layout="wide")

st.markdown("""
<style>
/* Premium Dark Medical Theme */
[data-testid="stAppViewContainer"] {
    background: linear-gradient(135deg, #07151f 0%, #112a3d 100%);
}
[data-testid="stHeader"] {
    background-color: transparent;
}
/* Hide Streamlit elements */
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}

/* Typography styling */
h1 {
    color: #48e5c2 !important;
    font-weight: 800 !important;
    letter-spacing: -1px;
    padding-bottom: 20px;
}
h2, h3 {
    color: #e5f4f0 !important;
    font-weight: 600 !important;
}

/* Glassmorphism for inputs */
.stSelectbox div[data-baseweb="select"] > div, 
.stNumberInput div[data-baseweb="input"] > div {
    background-color: rgba(255, 255, 255, 0.03) !important;
    border: 1px solid rgba(72, 229, 194, 0.2) !important;
    border-radius: 10px !important;
    backdrop-filter: blur(10px);
    color: white !important;
    transition: all 0.3s ease;
}
.stSelectbox div[data-baseweb="select"] > div:hover, 
.stNumberInput div[data-baseweb="input"] > div:hover {
    border: 1px solid rgba(72, 229, 194, 0.6) !important;
    box-shadow: 0 0 10px rgba(72, 229, 194, 0.1);
}

/* Premium Button */
div.stButton > button {
    background: linear-gradient(135deg, #48e5c2, #29b89b) !important;
    color: #07151f !important;
    border: none !important;
    border-radius: 12px !important;
    padding: 0.75rem 2rem !important;
    font-weight: 700 !important;
    font-size: 1.1rem !important;
    width: 100%;
    transition: all 0.3s ease !important;
    box-shadow: 0 4px 15px rgba(72, 229, 194, 0.3) !important;
}
div.stButton > button:hover {
    transform: translateY(-3px) !important;
    box-shadow: 0 8px 25px rgba(72, 229, 194, 0.5) !important;
}

/* Metric styling */
div[data-testid="stMetricValue"] {
    color: #48e5c2 !important;
    font-size: 3rem !important;
    font-weight: 800 !important;
    text-shadow: 0 0 20px rgba(72, 229, 194, 0.4);
}
div[data-testid="stMetricLabel"] {
    color: #a4c8c0 !important;
    font-size: 1.2rem !important;
}

/* Sidebar / Dataframes */
[data-testid="stDataFrame"] {
    border: 1px solid rgba(72, 229, 194, 0.2);
    border-radius: 10px;
    overflow: hidden;
}

/* General Text */
p {
    color: #a4c8c0 !important;
}

/* Custom glowing divider */
hr {
    border: 0;
    height: 1px;
    background: linear-gradient(90deg, transparent, rgba(72, 229, 194, 0.5), transparent);
    margin: 2rem 0;
}
</style>
""", unsafe_allow_html=True)

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_DIR = BASE_DIR / "models"
DATA_DIR = BASE_DIR / "data"

MODEL_PATH = MODEL_DIR / "xgb_model.joblib"
FEATURES_PATH = MODEL_DIR / "feature_columns.json"
DEFAULTS_PATH = MODEL_DIR / "feature_defaults.json"
THRESHOLD_PATH = MODEL_DIR / "threshold.json"


def load_artifacts():
    if not MODEL_PATH.exists():
        st.error("Model not found. Run `python3 src/train_model.py` first.")
        st.stop()
    if not FEATURES_PATH.exists() or not DEFAULTS_PATH.exists():
        st.error("Model artifacts missing. Run `python3 src/train_model.py` to create them.")
        st.stop()

    model = joblib.load(MODEL_PATH)
    with open(FEATURES_PATH, "r") as f:
        feature_columns = json.load(f)
    with open(DEFAULTS_PATH, "r") as f:
        feature_defaults = json.load(f)
    threshold = 0.45
    if THRESHOLD_PATH.exists():
        with open(THRESHOLD_PATH, "r") as f:
            threshold = json.load(f).get("threshold", threshold)
    return model, feature_columns, feature_defaults, threshold


@st.cache_data
def load_options():
    data_path = DATA_DIR / "processed_data.csv"
    if not data_path.exists():
        return None
    df = pd.read_csv(data_path)
    return df


def sanitize_columns(columns):
    return (
        columns.astype(str)
        .str.replace("[", "(", regex=False)
        .str.replace("]", ")", regex=False)
        .str.replace("<", "lt", regex=False)
    )


def convert_age_to_numeric(age_value):
    # Expected format like "[50-60)"
    if isinstance(age_value, str) and "-" in age_value:
        age_clean = age_value.replace("[", "").replace(")", "")
        parts = age_clean.split("-")
        return (int(parts[0]) + int(parts[1])) / 2
    try:
        return float(age_value)
    except Exception:
        return 0.0


model, feature_columns, feature_defaults, threshold = load_artifacts()
options_df = load_options()

st.title("Hospital Readmission Risk Predictor")
st.caption("Model prioritizes recall to minimize missed high-risk patients, which is critical in healthcare settings.")

left, right = st.columns([1, 1])

with left:
    st.subheader("Patient Details")

    if options_df is not None:
        age_opts = sorted(options_df["age"].dropna().unique().tolist())
        gender_opts = sorted(options_df["gender"].dropna().unique().tolist())
        race_opts = sorted(options_df["race"].dropna().unique().tolist())
        change_opts = sorted(options_df["change"].dropna().unique().tolist())
        diabetes_opts = sorted(options_df["diabetesMed"].dropna().unique().tolist())
    else:
        age_opts = ["[0-10)", "[10-20)", "[20-30)", "[30-40)", "[40-50)", "[50-60)", "[60-70)", "[70-80)", "[80-90)", "[90-100)"]
        gender_opts = ["Male", "Female", "Unknown/Invalid"]
        race_opts = ["Caucasian", "AfricanAmerican", "Hispanic", "Asian", "Other", "Unknown"]
        change_opts = ["No", "Ch"]
        diabetes_opts = ["Yes", "No"]

    age = st.selectbox("Age Range", age_opts, index=min(len(age_opts) - 1, 5))
    gender = st.selectbox("Gender", gender_opts)
    race = st.selectbox("Race", race_opts)
    change = st.selectbox("Medication Change", change_opts)
    diabetes_med = st.selectbox("Diabetes Medication", diabetes_opts)

    time_in_hospital = st.number_input("Time In Hospital (days)", min_value=1, max_value=30, value=5)
    num_lab_procedures = st.number_input("Lab Procedures", min_value=0, max_value=200, value=40)
    num_procedures = st.number_input("Procedures", min_value=0, max_value=20, value=1)
    num_medications = st.number_input("Medications", min_value=0, max_value=50, value=10)
    number_outpatient = st.number_input("Outpatient Visits", min_value=0, max_value=50, value=0)
    number_emergency = st.number_input("Emergency Visits", min_value=0, max_value=50, value=0)
    number_inpatient = st.number_input("Inpatient Visits", min_value=0, max_value=50, value=0)

    predict_btn = st.button("Predict Risk")

with right:
    st.subheader("Prediction")

    if predict_btn:
        row = dict(feature_defaults)
        row.update(
            {
                "age": age,
                "gender": gender,
                "race": race,
                "change": change,
                "diabetesMed": diabetes_med,
                "time_in_hospital": time_in_hospital,
                "num_lab_procedures": num_lab_procedures,
                "num_procedures": num_procedures,
                "num_medications": num_medications,
                "number_outpatient": number_outpatient,
                "number_emergency": number_emergency,
                "number_inpatient": number_inpatient,
            }
        )

        df_input = pd.DataFrame([row])

        # Feature engineering
        df_input["age"] = df_input["age"].apply(convert_age_to_numeric)
        df_input["total_visits"] = (
            df_input["number_outpatient"]
            + df_input["number_emergency"]
            + df_input["number_inpatient"]
        )
        df_input["total_procedures"] = df_input["num_lab_procedures"] + df_input["num_procedures"]
        df_input["med_changed"] = df_input["change"].apply(lambda x: 1 if x == "Ch" else 0)

        X_input = pd.get_dummies(df_input, drop_first=True)
        X_input.columns = sanitize_columns(X_input.columns)
        X_input = X_input.reindex(columns=feature_columns, fill_value=0)

        prob = model.predict_proba(X_input)[:, 1][0]
        risk = "High" if prob >= threshold else "Low"

        st.metric("Readmission Risk", risk)
        st.metric("Probability", f"{prob:.3f}")

        # Feature importance (global)
        importances = pd.DataFrame(
            {
                "feature": feature_columns,
                "importance": model.feature_importances_,
            }
        ).sort_values("importance", ascending=False)

        st.subheader("Top Feature Importances")
        st.bar_chart(importances.head(10).set_index("feature"))

        # Patient-aligned explanation
        st.subheader("Why This Patient Looks Risky")
        patient_vec = X_input.iloc[0]
        contrib = importances.copy()
        contrib["value"] = [patient_vec.get(f, 0) for f in contrib["feature"]]
        contrib["score"] = contrib["importance"] * contrib["value"]
        top_reasons = contrib[contrib["score"] > 0].sort_values("score", ascending=False).head(10)

        if len(top_reasons) == 0:
            st.write("No strong feature signals were detected for this patient.")
        else:
            st.dataframe(top_reasons[["feature", "value", "importance"]])

st.divider()
st.caption("Goal: balanced performance. We prioritize recall to reduce missed high-risk patients, while monitoring precision for practical usability.")
