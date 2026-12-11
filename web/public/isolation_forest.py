import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
import joblib

df = pd.read_csv("adsb_features.csv")
scaler = StandardScaler()
x = scaler.fit_transform(df)

model = IsolationForest(contamination = 0.03)
model.fit(x)

joblib.dump(model, "model.pkl")
joblib.dump(scaler, "scaler.pkl")

