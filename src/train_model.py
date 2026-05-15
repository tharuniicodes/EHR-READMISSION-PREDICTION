from pathlib import Path
import json

import pandas as pd
import joblib

from sklearn.model_selection import train_test_split
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from xgboost import XGBClassifier
from imblearn.over_sampling import SMOTE

from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score

# -----------------------------------
# STEP 1: Load processed data
# -----------------------------------
data_path = Path(__file__).resolve().parent.parent / "data" / "processed_data.csv"
df = pd.read_csv(data_path)

print("Loaded Processed Data:", df.shape)

# -----------------------------------
# STEP 2: Feature engineering before encoding
# -----------------------------------
# Convert age range to numeric
df["age"] = df["age"].str.replace("[", "", regex=False).str.replace(")", "", regex=False)
df["age"] = df["age"].str.split("-").apply(lambda x: (int(x[0]) + int(x[1])) / 2)

# Combine visit counts into one feature
df["total_visits"] = (
    df["number_outpatient"] + df["number_emergency"] + df["number_inpatient"]
)

# Combine procedures
df["total_procedures"] = df["num_lab_procedures"] + df["num_procedures"]

# Binary for medication change
df["med_changed"] = df["change"].apply(lambda x: 1 if x == "Ch" else 0)

# -----------------------------------
# STEP 3: Split features & target
# -----------------------------------
X = df.drop("target", axis=1)

# DROP high-cardinality columns (very important)
drop_cols = ["diag_1", "diag_2", "diag_3", "payer_code"]
X = X.drop(columns=drop_cols)
y = df["target"]

# Save defaults from pre-encoded features for the app
def _default_for_series(s):
    if s.dtype.kind in "biufc":
        val = s.median()
        return float(val) if pd.notna(val) else 0.0
    mode = s.mode(dropna=True)
    if len(mode) > 0:
        return str(mode.iloc[0])
    return "Unknown"

feature_defaults = {col: _default_for_series(X[col]) for col in X.columns}

# -----------------------------------
# STEP 4: Convert categorical → numeric
# -----------------------------------
X = pd.get_dummies(X, drop_first=True)

# XGBoost does not allow [, ] or < in feature names
X.columns = (
    X.columns.astype(str)
    .str.replace("[", "(", regex=False)
    .str.replace("]", ")", regex=False)
    .str.replace("<", "lt", regex=False)
)

print("After Encoding Shape:", X.shape)

# -----------------------------------
# STEP 5: Train-test split
# -----------------------------------
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

# -----------------------------------
# STEP 5.1: Balance data with SMOTE
# -----------------------------------
smote = SMOTE(random_state=42)
X_train, y_train = smote.fit_resample(X_train, y_train)

# -----------------------------------
# STEP 6: Train models
# -----------------------------------

# Logistic Regression (faster, scalable solver)
lr = LogisticRegression(
    max_iter=500, solver="saga", n_jobs=-1, class_weight="balanced"
)
lr.fit(X_train, y_train)

# Random Forest (limit trees for speed)
rf = RandomForestClassifier(
    n_estimators=200, random_state=42, n_jobs=-1, class_weight="balanced"
)
rf.fit(X_train, y_train)

# Gradient Boosting
gb = GradientBoostingClassifier(random_state=42)
gb.fit(X_train, y_train)

# XGBoost (speed-optimized settings)
xgb = XGBClassifier(
    eval_metric="logloss",
    n_estimators=250,
    max_depth=5,
    learning_rate=0.07,
    subsample=0.8,
    colsample_bytree=0.8,
    scale_pos_weight=4,
    random_state=42,
)
xgb.fit(X_train, y_train)

# -----------------------------------
# STEP 7: Evaluation function
# -----------------------------------
def evaluate(model, name, threshold=None):
    y_prob = model.predict_proba(X_test)[:, 1]
    if threshold is None:
        y_pred = model.predict(X_test)
    else:
        y_pred = (y_prob >= threshold).astype(int)

    print(f"\n{name} Results:")
    print("Accuracy:", accuracy_score(y_test, y_pred))
    print("Precision:", precision_score(y_test, y_pred))
    print("Recall:", recall_score(y_test, y_pred))
    print("F1 Score:", f1_score(y_test, y_pred))
    print("ROC-AUC:", roc_auc_score(y_test, y_prob))

# -----------------------------------
# STEP 8: Evaluate all models
# -----------------------------------
evaluate(lr, "Logistic Regression")
evaluate(rf, "Random Forest")
evaluate(gb, "Gradient Boosting")
evaluate(xgb, "XGBoost", threshold=0.45)

# -----------------------------------
# STEP 9: Save model artifacts for the app
# -----------------------------------
model_dir = Path(__file__).resolve().parent.parent / "models"
model_dir.mkdir(exist_ok=True)

joblib.dump(xgb, model_dir / "xgb_model.joblib")
with open(model_dir / "feature_columns.json", "w") as f:
    json.dump(list(X.columns), f)
with open(model_dir / "feature_defaults.json", "w") as f:
    json.dump(feature_defaults, f)
with open(model_dir / "threshold.json", "w") as f:
    json.dump({"threshold": 0.45}, f)

print("\n✅ Model Training Completed!")
