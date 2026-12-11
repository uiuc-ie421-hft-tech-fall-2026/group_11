from flask import Flask, request, jsonify
import pandas as pd
import joblib

app = Flask(__name__)
model = joblib.load("model.pkl")
scaler = joblib.load("scaler.pkl")

@app.rotue("/api/anomaly", methods = ["POST"])
def detect_anomaly():
    data = request.get_json()
    df = pd.DataFrame(data["features"])
    x = scaler.transform(df)
    scores = model.decision_function(x).tolist()
    preds = model.predict(x).tolist() #if -1 an anomaly?

    return jsonify({
        "scores": scores,
        "labels":preds
    })
if __name__ == "__main__":
    app.run(debug=True)
    
