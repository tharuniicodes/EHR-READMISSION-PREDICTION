from pathlib import Path

import pandas as pd
import joblib
from sklearn.model_selection import train_test_split
from xgboost import XGBClassifier

# Load data
data_path = Path(__file__).resolve().parent.parent / "data" / "processed_data.csv"
df = pd.read_csv(data_path)

# Feature engineering (same as training)
df["age"] = df["age"].str.replace("[", "", regex=False).str.replace(")", "", regex=False)
df["age"] = df["age"].str.split("-").apply(lambda x: (int(x[0]) + int(x[1])) / 2)

df["total_visits"] = df["number_outpatient"] + df["number_emergency"] + df["number_inpatient"]
df["total_procedures"] = df["num_lab_procedures"] + df["num_procedures"]
df["med_changed"] = df["change"].apply(lambda x: 1 if x == "Ch" else 0)

# Prepare data
X = df.drop("target", axis=1)
y = df["target"]

drop_cols = ["diag_1", "diag_2", "diag_3", "payer_code"]
X = X.drop(columns=drop_cols, errors="ignore")

X = pd.get_dummies(X, drop_first=True)

# Split
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

# Train FINAL model (your best config)
xgb = XGBClassifier(
    eval_metric="logloss",
    n_estimators=250,
    max_depth=5,
    learning_rate=0.07,
    subsample=0.8,
    colsample_bytree=0.8,
    scale_pos_weight=5,
    random_state=42
)

xgb.fit(X_train, y_train)

# Save model
model_path = Path(__file__).resolve().parent.parent / "models" / "xgb_model.pkl"
joblib.dump(xgb, model_path)

# Save columns
cols_path = Path(__file__).resolve().parent.parent / "models" / "model_columns.pkl"
joblib.dump(X.columns.tolist(), cols_path)

print("✅ Model and columns saved successfully!")
