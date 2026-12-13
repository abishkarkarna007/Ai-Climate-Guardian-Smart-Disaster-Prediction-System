"""Steps 6 and 8 - train, select and save one model per hazard.

    python -m ml_pipeline.train              # all hazards
    python -m ml_pipeline.train flood cyclone

The algorithm is chosen by grouped cross-validated ROC-AUC on the training part
only; the alert threshold comes from the out-of-fold predictions. The test part
is used once, to report performance.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_curve, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from ml_pipeline.evaluate import METRICS_PATH, metrics
from ml_pipeline.preprocessing import BUILDERS, Dataset

MODEL_DIR = Path(__file__).resolve().parent.parent / "trained_models"
SEED = 42


def candidates() -> dict:
    impute = lambda: SimpleImputer(strategy="median", keep_empty_features=True)
    models = {
        "Logistic Regression": make_pipeline(impute(), StandardScaler(),
                                             LogisticRegression(max_iter=3000)),
        "Decision Tree": make_pipeline(impute(), DecisionTreeClassifier(max_depth=5, min_samples_leaf=25,
                                                                        random_state=SEED)),
        "Random Forest": make_pipeline(impute(), RandomForestClassifier(
            n_estimators=120, max_depth=10, min_samples_leaf=10, random_state=SEED, n_jobs=1)),
        "Gradient Boosting": HistGradientBoostingClassifier(
            learning_rate=0.05, max_iter=150, max_leaf_nodes=15, min_samples_leaf=30,
            l2_regularization=1.0, early_stopping=False, random_state=SEED),
    }
    return models


def group_labels(dataset: Dataset, mask: np.ndarray) -> np.ndarray:
    """Cross-validation groups: whole events, or site-years for daily series."""
    groups = dataset.groups[mask]
    if dataset.split.startswith("Grouped"):
        return groups
    # Daily series: keep blocks of 90 consecutive rows together.
    return np.arange(len(groups)) // 90


def out_of_fold(model, X, y, groups) -> np.ndarray:
    scores = np.zeros(len(y))
    for fit, check in StratifiedGroupKFold(5, shuffle=True, random_state=SEED).split(X, y, groups):
        model.fit(X.iloc[fit], y[fit])
        scores[check] = model.predict_proba(X.iloc[check])[:, 1]
    return scores


def pick_threshold(y, scores) -> float:
    precision, recall, thresholds = precision_recall_curve(y, scores)
    f1 = 2 * precision * recall / np.maximum(precision + recall, 1e-9)
    return float(thresholds[int(np.argmax(f1[:-1]))])


def risk_levels(base_rate: float, threshold: float) -> dict:
    """Moderate/High/Critical cut-offs, always above the base rate."""
    high = max(threshold, min(2 * base_rate, 0.6), 0.05)
    return {"moderate": round(max((base_rate + high) / 2, 0.5 * high), 4), "high": round(high, 4),
            "critical": round(high + 0.6 * (1 - high), 4)}


def train(hazard: str) -> dict:
    data = BUILDERS[hazard]()
    train_mask = ~data.test_mask
    X, y = data.X[train_mask], data.y[train_mask]
    groups = group_labels(data, train_mask)

    comparison, best = {}, None
    for name, model in candidates().items():
        scores = out_of_fold(model, X, y, groups)
        auc = float(roc_auc_score(y, scores))
        comparison[name] = round(auc, 3)
        if best is None or auc > best[0]:
            best = (auc, name, model, scores)
    _, name, model, scores = best

    threshold = pick_threshold(y, scores)
    model.fit(X, y)
    test_scores = model.predict_proba(data.X[data.test_mask])[:, 1]
    result = metrics(data.y[data.test_mask], test_scores, threshold)

    info = {
        "algorithm": name, "cv_roc_auc": comparison, "train_rows": int(train_mask.sum()),
        "label_source": data.label_source, "predicts": data.predicts, "split": data.split,
        "score_meaning": data.score_meaning, "test": result,
        "levels": risk_levels(float(np.mean(y)), threshold),
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    medians = X.median().fillna(0).to_dict()
    MODEL_DIR.mkdir(exist_ok=True)
    joblib.dump({"model": model, "features": list(data.X.columns), "medians": medians,
                 "levels": info["levels"], "metrics": result, "algorithm": name,
                 "label_source": data.label_source, "predicts": data.predicts,
                 "score_meaning": data.score_meaning, "trained_at": info["trained_at"]},
                MODEL_DIR / f"{hazard}.joblib", compress=3)
    print(f"{hazard:10} {name:20} rows={len(data.y):6} test ROC-AUC={result['roc_auc']} "
          f"F1={result['f1']} precision={result['precision']} recall={result['recall']}")
    return info


def main(hazards: list[str]) -> None:
    unknown = set(hazards) - set(BUILDERS)
    if unknown:
        raise SystemExit(f"Unknown hazard(s): {', '.join(unknown)}")
    saved = json.loads(METRICS_PATH.read_text(encoding="utf-8")) if METRICS_PATH.exists() else {}
    saved = {name: info for name, info in saved.items() if name in BUILDERS}
    for hazard in hazards or list(BUILDERS):
        saved[hazard] = train(hazard)
    METRICS_PATH.write_text(json.dumps(saved, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
