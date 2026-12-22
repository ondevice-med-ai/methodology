"""Scorer. It receives the cases with their references and the predictions of the quality repeat."""


def score(rows: list[dict]) -> dict:
    correct = wrong = 0
    for row in rows:
        reference, prediction = row["case"]["reference"], row["prediction"]
        same_status = prediction["status"] == reference["status"]
        if same_status and prediction["output"] == reference.get("output"):
            correct += 1
        elif prediction["status"] == "ok":
            wrong += 1
    return {"accuracy": round(correct / len(rows), 6), "wrong-answers": wrong}
