import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.common import FEATURES, ROOT, SEED, build_models, split_by_user
from ml.simulate import simulate
from ml.train import calculate_metrics


BOOTSTRAP_RESAMPLES = 200
SCALES = (0.5, 1.0, 2.0, 3.0)
SCORER_COLUMNS = [
    ("oracle", "oracle"),
    ("logistic", "logistic"),
    ("gradient_boosting", "gradient boosting"),
    ("popularity", "popularity"),
    ("random", "random"),
]


def main():
    candidates = pd.read_csv(ROOT / "ml" / "data" / "candidates.csv")
    table_rows = []
    json_rows = []

    for scale in SCALES:
        outcomes = simulate(candidates, seed=SEED, scale=scale)
        train_data, test_data, _, test_users = split_by_user(outcomes)

        X_train = train_data[FEATURES]
        X_test = test_data[X_train.columns]
        y_train = train_data["completed"]
        y_test = test_data["completed"].to_numpy()

        models = build_models()
        models["logistic_regression"].fit(X_train, y_train)
        models["hist_gradient_boosting"].fit(X_train, y_train)

        global_train_rate = train_data["completed"].mean()
        exercise_rates = train_data.groupby("exercise_id")["completed"].agg(
            ["sum", "count"]
        )
        popularity = (
            exercise_rates["sum"] + 5 * global_train_rate
        ) / (exercise_rates["count"] + 5)
        popularity_scores = (
            test_data["exercise_id"]
            .map(popularity)
            .fillna(global_train_rate)
            .to_numpy()
        )
        scores = {
            "oracle": test_data["p_signal"].to_numpy(),
            "logistic": models["logistic_regression"].predict_proba(X_test)[:, 1],
            "gradient_boosting": models["hist_gradient_boosting"].predict_proba(
                X_test
            )[:, 1],
            "popularity": popularity_scores,
            "random": np.random.default_rng(SEED).random(len(test_data)),
        }

        test_user_positions = pd.Index(test_users).get_indexer(test_data["user_id"])
        request_ids = test_data["request_id"].to_numpy()
        unit_weights = np.ones(len(test_users), dtype=int)
        point_metrics = {
            scorer: calculate_metrics(
                y_test,
                predictions,
                test_user_positions,
                unit_weights,
                request_ids,
            )
            for scorer, predictions in scores.items()
        }

        bootstrap_rng = np.random.default_rng(SEED)
        bootstrap_auc = {scorer: [] for scorer in scores}
        for _ in range(BOOTSTRAP_RESAMPLES):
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
                    request_ids,
                )
                bootstrap_auc[scorer].append(metrics["AUC"])

        auc_intervals = {
            scorer: np.percentile(values, [2.5, 97.5])
            for scorer, values in bootstrap_auc.items()
        }
        completion_rate = outcomes["completed"].mean()
        table_row = {
            "scale": f"{scale:.1f}",
            "completion rate": f"{completion_rate:.3f}",
        }
        auc_json = {}
        precision_json = {}
        for scorer, column_name in SCORER_COLUMNS:
            auc = point_metrics[scorer]["AUC"]
            interval = auc_intervals[scorer]
            table_row[f"{column_name} AUC"] = (
                f"{auc:.3f} [{interval[0]:.3f}, {interval[1]:.3f}]"
            )
            table_row[f"{column_name} precision@1"] = (
                f"{point_metrics[scorer]['precision@1']:.3f}"
            )
            auc_json[scorer] = {
                "value": float(auc),
                "ci95": [float(interval[0]), float(interval[1])],
            }
            precision_json[scorer] = float(point_metrics[scorer]["precision@1"])

        table_rows.append(table_row)
        json_rows.append(
            {
                "scale": scale,
                "completion_rate": float(completion_rate),
                "test_auc": auc_json,
                "precision_at_1": precision_json,
            }
        )

    model_dir = ROOT / "ml" / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    with (model_dir / "sensitivity.json").open("w", encoding="utf-8") as output_file:
        json.dump(json_rows, output_file, indent=2)
        output_file.write("\n")

    print(pd.DataFrame(table_rows).to_string(index=False))


if __name__ == "__main__":
    main()
