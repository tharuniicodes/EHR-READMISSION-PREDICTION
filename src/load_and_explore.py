from pathlib import Path

import pandas as pd

# Load dataset (path relative to this file, not the working directory)
data_path = Path(__file__).resolve().parent.parent / "data" / "diabetic_data.csv"
df = pd.read_csv(data_path)

print("Dataset Loaded Successfully!")

print("\nShape:", df.shape)
print("\nColumns:", df.columns.tolist())

print("\nFirst 5 rows:")
print(df.head())

print("\nReadmitted values:")
print(df["readmitted"].value_counts())
