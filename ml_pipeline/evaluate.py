"""Step 7 - evaluation metrics and report.

    python -m ml_pipeline.evaluate     # print the saved results of all models
"""
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import (accuracy_score, average_precision_score, confusion_matrix, f1_score,
                             precision_score, recall_score, roc_auc_score)

METRICS_PATH = Path(__file__).resolve().parent.parent / "trained_models" / "metrics.json"


def metrics(y_true: np.ndarray, scores: np.ndarray, threshold: float) -> dict:
    predicted = (scores >= threshold).astype(int)
    return {
        "accuracy": round(float(accuracy_score(y_true, predicted)), 3),
        "precision": round(float(precision_score(y_true, predicted, zero_division=0)), 3),
        "recall": round(float(recall_score(y_true, predicted, zero_division=0)), 3),
        "f1": round(float(f1_score(y_true, predicted, zero_division=0)), 3),
        "roc_auc": round(float(roc_auc_score(y_true, scores)), 3),
        "pr_auc": round(float(average_precision_score(y_true, scores)), 3),
        "confusion_matrix": confusion_matrix(y_true, predicted, labels=[0, 1]).tolist(),
        "threshold": round(float(threshold), 3),
        "test_rows": int(len(y_true)),
        "test_positive_rate": round(float(np.mean(y_true)), 4),
    }


def main() -> None:
    if not METRICS_PATH.exists():
        raise SystemExit("No metrics yet. Run: python -m ml_pipeline.train")
    for hazard, item in json.loads(METRICS_PATH.read_text(encoding="utf-8")).items():
        result = item["test"]
        (tn, fp), (fn, tp) = result["confusion_matrix"]
        print(f"\n== {hazard} [{item['algorithm']}] ==")
        print(f"predicts : {item['predicts']}")
        print(f"labels   : {item['label_source']}")
        print(f"split    : {item['split']} ({result['test_rows']} test rows, "
              f"{result['test_positive_rate']:.1%} positive)")
        for key in ("accuracy", "precision", "recall", "f1", "roc_auc", "pr_auc"):
            print(f"{key:9}: {result[key]}")
        print(f"confusion: TN={tn} FP={fp} FN={fn} TP={tp}")


if __name__ == "__main__":
    main()
