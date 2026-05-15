#!/usr/bin/env python3
import json
from pathlib import Path

import joblib
import pandas as pd
import matplotlib.pyplot as plt
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.calibration import calibration_curve
from sklearn.model_selection import train_test_split

BASE = Path(__file__).resolve().parent
if (BASE / 'data').exists():
    root = BASE
else:
    root = BASE.parent

data_path = root / 'data' / 'processed_data.csv'
model_path = root / 'models' / 'xgb_model.joblib'
feature_cols_path = root / 'models' / 'feature_columns.json'
threshold_path = root / 'models' / 'threshold.json'
output_path = root / 'web' / 'metrics.json'
roc_path = root / 'web' / 'roc_curve.png'
cal_path = root / 'web' / 'calibration_curve.png'

if not data_path.exists():
    raise FileNotFoundError(f"Missing data file: {data_path}")
if not model_path.exists():
    raise FileNotFoundError(f"Missing model file: {model_path}")
if not feature_cols_path.exists():
    raise FileNotFoundError(f"Missing feature columns: {feature_cols_path}")

with open(feature_cols_path, 'r') as f:
    feature_columns = json.load(f)

threshold = 0.45
if threshold_path.exists():
    with open(threshold_path, 'r') as f:
        threshold = json.load(f).get('threshold', threshold)

# Load data
_df = pd.read_csv(data_path)

# Keep a copy for group analysis
_df['age_num'] = _df['age'].str.replace('[', '', regex=False).str.replace(')', '', regex=False)
_df['age_num'] = _df['age_num'].str.split('-').apply(lambda x: (int(x[0]) + int(x[1])) / 2)

# Feature engineering
_df['total_visits'] = _df['number_outpatient'] + _df['number_emergency'] + _df['number_inpatient']
_df['total_procedures'] = _df['num_lab_procedures'] + _df['num_procedures']
_df['med_changed'] = _df['change'].apply(lambda x: 1 if x == 'Ch' else 0)

X = _df.drop('target', axis=1)
X = X.drop(columns=['diag_1', 'diag_2', 'diag_3', 'payer_code'])
y = _df['target']

X = pd.get_dummies(X, drop_first=True)
X.columns = (
    X.columns.astype(str)
    .str.replace('[', '(', regex=False)
    .str.replace(']', ')', regex=False)
    .str.replace('<', 'lt', regex=False)
)

# Align features to training
X = X.reindex(columns=feature_columns, fill_value=0)

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

idx_test = X_test.index
_df_test = _df.loc[idx_test].copy()

model = joblib.load(model_path)

y_prob = model.predict_proba(X_test)[:, 1]
y_pred = (y_prob >= threshold).astype(int)

metrics = {
    'dataset_size': int(len(_df)),
    'threshold': float(threshold),
    'accuracy': float(accuracy_score(y_test, y_pred)),
    'precision': float(precision_score(y_test, y_pred)),
    'recall': float(recall_score(y_test, y_pred)),
    'f1': float(f1_score(y_test, y_pred)),
    'auc': float(roc_auc_score(y_test, y_prob)),
    'confusion_matrix': confusion_matrix(y_test, y_pred).tolist(),
    'fairness': {
        'female': {
            'precision': float(precision_score(y_test[_df_test['gender'] == 'Female'], y_pred[_df_test['gender'] == 'Female'])),
            'recall': float(recall_score(y_test[_df_test['gender'] == 'Female'], y_pred[_df_test['gender'] == 'Female'])),
        },
        'male': {
            'precision': float(precision_score(y_test[_df_test['gender'] == 'Male'], y_pred[_df_test['gender'] == 'Male'])),
            'recall': float(recall_score(y_test[_df_test['gender'] == 'Male'], y_pred[_df_test['gender'] == 'Male'])),
        },
        'age_65_plus': {
            'precision': float(precision_score(y_test[_df_test['age_num'] >= 65], y_pred[_df_test['age_num'] >= 65])),
            'recall': float(recall_score(y_test[_df_test['age_num'] >= 65], y_pred[_df_test['age_num'] >= 65])),
        },
    },
}

# ROC curve
fpr, tpr, _ = roc_curve(y_test, y_prob)
plt.figure(figsize=(5.5, 4.2))
plt.plot(fpr, tpr, color="#0f3d3e", linewidth=2, label=f"AUC = {metrics['auc']:.3f}")
plt.plot([0, 1], [0, 1], color="#b8b4ab", linestyle="--", linewidth=1)
plt.xlabel("False Positive Rate")
plt.ylabel("True Positive Rate")
plt.title("ROC Curve")
plt.legend(loc="lower right")
plt.tight_layout()
plt.savefig(roc_path, dpi=160)
plt.close()

# Calibration curve
prob_true, prob_pred = calibration_curve(y_test, y_prob, n_bins=10)
plt.figure(figsize=(5.5, 4.2))
plt.plot(prob_pred, prob_true, marker="o", color="#e07a5f", linewidth=2)
plt.plot([0, 1], [0, 1], color="#b8b4ab", linestyle="--", linewidth=1)
plt.xlabel("Mean Predicted Probability")
plt.ylabel("Fraction of Positives")
plt.title("Calibration Curve")
plt.tight_layout()
plt.savefig(cal_path, dpi=160)
plt.close()

output_path.write_text(json.dumps(metrics, indent=2))
print(f"Wrote metrics to {output_path}")
print(f"Wrote ROC curve to {roc_path}")
print(f"Wrote calibration curve to {cal_path}")
