from flask import Flask, request, jsonify
import pandas as pd
import joblib, os
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import IsolationForest

app = Flask(__name__)

MODEL_PATH = "model.pkl"
SCALER_PATH = "scaler.pkl"

# ---------- 1) TRAIN ENDPOINT ----------
@app.route("/api/train", methods=["POST"])
def train_iforest():
    data = request.get_json()
    df   = pd.DataFrame(data["features"],
             columns=["gs","baro_rate","track",
                      "icao_type_num","delta_track",
                      "delta_pos_nm","alt_baro"])

    # scale → fit → dump
    scaler = StandardScaler().fit(df)
    X      = scaler.transform(df)

    model  = IsolationForest(contamination=0.03, random_state=42).fit(X)
    joblib.dump(model,  MODEL_PATH)
    joblib.dump(scaler, SCALER_PATH)

    return jsonify({"status":"model trained", "samples":len(df)})

# ---------- 2) INFERENCE ENDPOINT ----------
@app.route("/api/anomaly", methods=["POST"])
def anomaly():
    if not os.path.exists(MODEL_PATH):
        return jsonify({"error":"model_not_trained"}), 400

    model  = joblib.load(MODEL_PATH)
    scaler = joblib.load(SCALER_PATH)

    data   = request.get_json()
    df     = pd.DataFrame(data["features"])
    X      = scaler.transform(df)

    scores = model.decision_function(X).tolist()
    labels = model.predict(X).tolist()  # 1 normal, -1 anomaly
    return jsonify({"scores": scores, "labels": labels})

if __name__ == "__main__":
    app.run(debug=True)
