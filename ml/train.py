import json
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.common import (
    CATEGORICAL_FEATURES,
    FEATURES,
    NUMERIC_FEATURES,
    SEED,
    build_models,
    load_outcomes,
    split_by_user,
)
from ml.simulate import NOT_FEATURES, PARAMS


def request_top_positions(scores, request_ids):
    scored = pd.DataFrame({"request_id": request_ids, "score": scores})
    return (
        scored.groupby("request_id", sort=False)["score"]
        .idxmax()
        .to_numpy(dtype=int)
    )


def calculate_metrics(y_true, scores, row_user_positions, user_weights, request_ids):
    row_weights = user_weights[row_user_positions]
    top_positions = request_top_positions(scores, request_ids)
    request_weights = user_weights[row_user_positions[top_positions]]

    return {
        "AUC": roc_auc_score(y_true, scores, sample_weight=row_weights),
        "precision@1": np.average(y_true[top_positions], weights=request_weights),
        "lift@1": np.average(y_true[top_positions], weights=request_weights)
        / np.average(y_true, weights=row_weights),
    }


def format_metric(value, interval):
    return f"{value:.3f} [{interval[0]:.3f}, {interval[1]:.3f}]"


def main():
    outcomes = load_outcomes()

    assert not set(FEATURES).intersection(NOT_FEATURES), (
        "A feature listed in NOT_FEATURES would leak the outcome."
    )

    train_data, test_data, train_users, test_users = split_by_user(outcomes)

    X_train = train_data[FEATURES]
    y_train = train_data["completed"]
    X_test = test_data[FEATURES]
    y_test = test_data["completed"].to_numpy()

    models = build_models()

    scores = {
        "random": np.random.default_rng(SEED).random(len(test_data)),
    }
    global_train_rate = train_data["completed"].mean()
    exercise_rates = train_data.groupby("exercise_id")["completed"].agg(
        ["sum", "count"]
    )
    popularity = (
        exercise_rates["sum"] + 5 * global_train_rate
    ) / (exercise_rates["count"] + 5)
    scores["popularity"] = (
        test_data["exercise_id"].map(popularity).fillna(global_train_rate).to_numpy()
    )
    scores["oracle ceiling"] = test_data["p_signal"].to_numpy()

    for model_name, model in models.items():
        model.fit(X_train, y_train)
        scores[model_name] = model.predict_proba(X_test)[:, 1]

    test_user_positions = pd.Index(test_users).get_indexer(test_data["user_id"])
    point_metrics = {}
    bootstrap_metrics = {
        scorer: {"AUC": [], "precision@1": [], "lift@1": []}
        for scorer in scores
    }
    unit_weights = np.ones(len(test_users), dtype=int)

    for scorer, predictions in scores.items():
        point_metrics[scorer] = calculate_metrics(
            y_test,
            predictions,
            test_user_positions,
            unit_weights,
            test_data["request_id"].to_numpy(),
        )

    bootstrap_rng = np.random.default_rng(SEED)
    for _ in range(200):
        sampled_users = bootstrap_rng.choice(
            len(test_users), size=len(test_users), replace=True
        )
        user_weights = np.bincount(sampled_users, minlength=len(test_users))
        for scorer, predictions in scores.items():
            metrics = calculate_metrics(
                y_test,
                predictions,
                test_user_positions,
                user_weights,
                test_data["request_id"].to_numpy(),
            )
            for metric_name, value in metrics.items():
                bootstrap_metrics[scorer][metric_name].append(value)

    metric_intervals = {
        scorer: {
            metric_name: np.percentile(values, [2.5, 97.5])
            for metric_name, values in metric_samples.items()
        }
        for scorer, metric_samples in bootstrap_metrics.items()
    }
    metrics_table = [
        {
            "scorer": scorer,
            "AUC": format_metric(
                point_metrics[scorer]["AUC"], metric_intervals[scorer]["AUC"]
            ),
            "precision@1": format_metric(
                point_metrics[scorer]["precision@1"],
                metric_intervals[scorer]["precision@1"],
            ),
            "lift@1": format_metric(
                point_metrics[scorer]["lift@1"],
                metric_intervals[scorer]["lift@1"],
            ),
        }
        for scorer in scores
    ]

    trained_model_names = list(models)
    chosen_model = max(
        trained_model_names, key=lambda name: point_metrics[name]["AUC"]
    )
    model_dir = ROOT / "ml" / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(models[chosen_model], model_dir / "model_v1.joblib")

    metadata = {
        "version": "v1",
        "features": {
            "numeric": NUMERIC_FEATURES,
            "categorical": CATEGORICAL_FEATURES,
        },
        "train_user_count": len(train_users),
        "test_user_count": len(test_users),
        "metrics_table": metrics_table,
        "seed": SEED,
        "scikit_learn_version": sklearn.__version__,
        "simulator_params": PARAMS,
        "chosen_model": chosen_model,
    }
    with (model_dir / "model_v1.json").open("w", encoding="utf-8") as metadata_file:
        json.dump(metadata, metadata_file, indent=2)
        metadata_file.write("\n")

    print(pd.DataFrame(metrics_table).to_string(index=False))


if __name__ == "__main__":
    main()
