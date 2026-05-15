from pathlib import Path

import pandas as pd
import numpy as np

# Load dataset
data_path = Path(__file__).resolve().parent.parent / "data" / "diabetic_data.csv"
df = pd.read_csv(data_path)

print("Initial Shape:", df.shape)

# -----------------------------------
# STEP 1: Replace ? with NaN
# -----------------------------------
df = df.replace("?", np.nan)

# Check missing values
print("\nTop Missing Values:")
print(df.isnull().sum().sort_values(ascending=False).head(10))

# -----------------------------------
# STEP 2: Create Target Variable
# -----------------------------------
# <30 = 1 (readmitted quickly)
# others = 0

df["target"] = df["readmitted"].apply(lambda x: 1 if x == "<30" else 0)

print("\nTarget Distribution:")
print(df["target"].value_counts())

# -----------------------------------
# STEP 3: Drop useless columns
# -----------------------------------
df = df.drop(columns=["encounter_id", "patient_nbr", "readmitted"])

# -----------------------------------
# STEP 4: Drop high-missing columns
# -----------------------------------
# weight usually has too many missing values

if "weight" in df.columns:
    df = df.drop(columns=["weight"])

# -----------------------------------
# STEP 5: Fill categorical missing values
# -----------------------------------
cat_cols = df.select_dtypes(include="object").columns

for col in cat_cols:
    df[col] = df[col].fillna("Unknown")

# -----------------------------------
# STEP 6: Final Check
# -----------------------------------
print("\nFinal Shape:", df.shape)
print("\nRemaining Missing Values:")
print(df.isnull().sum().sum())

# -----------------------------------
# STEP 7: Save Cleaned Data
# -----------------------------------
processed_path = Path(__file__).resolve().parent.parent / "data" / "processed_data.csv"
df.to_csv(processed_path, index=False)

print("\n✅ Preprocessing Completed & Saved!")
