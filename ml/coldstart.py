import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.common import (  # noqa: E402
    SEED,
    split_by_user,
)
from ml.simulate_v2 import simulate_v2  # noqa: E402
from ml.train_v2 import (  # noqa: E402
    HIST,
    V1,
    add_derived_features,
    format_metric,
    make_model,
    per_request_metrics,
)


TASTE_SD = 0.8
BOOTSTRAP_RESAMPLES = 200
BUCKETS = (
    ("0-9", lambda value: 0 <= value <= 9),
    ("10-29", lambda value: 10 <= value <= 29),
    ("30-99", lambda value: 30 <= value <= 99),
    ("100+", lambda value: value >= 100),
)
SCORERS = (
    "popularity",
    "logistic_v1",
    "hist_gradient_boosting_hist",
)


def bucket_request_positions(hist_n_values):
    bucket_positions = {}
    for bucket_name, predicate in BUCKETS:
        bucket_positions[bucket_name] = np.asarray(
            [index for index, value in enumerate(hist_n_values) if predicate(value)],
            dtype=int,
        )
    return bucket_positions


def summarize_bucket_request_metrics(
    request_metrics,
    request_user_positions,
    test_user_count,
    bootstrap_draws,
):
    summary = {}
    for metric, values in request_metrics.items():
        valid = np.isfinite(values)
        user_sums = np.bincount(
            request_user_positions[valid],
            weights=values[valid],
            minlength=test_user_count,
        )
        user_counts = np.bincount(
            request_user_positions[valid],
            minlength=test_user_count,
        )
        if user_counts.sum() == 0:
            summary[metric] = {
                "value": None,
                "ci95": [None, None],
            }
            continue

        point_value = float(user_sums.sum() / user_counts.sum())
        bootstrap_values = []
        for sampled_users in bootstrap_draws:
            sampled_sum = float(user_sums[sampled_users].sum())
            sampled_count = int(user_counts[sampled_users].sum())
            if sampled_count:
                bootstrap_values.append(sampled_sum / sampled_count)

        if not bootstrap_values:
            summary[metric] = {
                "value": point_value,
                "ci95": [None, None],
            }
            continue

        low, high = np.percentile(bootstrap_values, [2.5, 97.5])
        summary[metric] = {
            "value": point_value,
            "ci95": [float(low), float(high)],
        }
    return summary


def main():
    candidates = pd.read_csv(ROOT / "ml" / "data" / "candidates.csv")
    df = add_derived_features(simulate_v2(candidates, TASTE_SD))

    train_data, test_data, train_users, test_users = split_by_user(df)
    assert set(train_users).isdisjoint(set(test_users))

    y_train = train_data["completed"]
    y_test = test_data["completed"].to_numpy()
    req_groups = list(test_data.groupby("req_key", sort=False).indices.values())

    req_user_ids = np.asarray(
        [test_data.iloc[positions[0]]["user_id"] for positions in req_groups]
    )
    test_user_positions = pd.Index(test_users).get_indexer(req_user_ids)
    assert (test_user_positions >= 0).all()

    hist_n_values = np.asarray(
        [test_data.iloc[positions[0]]["hist_n"] for positions in req_groups],
        dtype=int,
    )
    bucket_positions = bucket_request_positions(hist_n_values)

    jitter = np.random.default_rng(SEED + 1).uniform(
        0, 1e-12, size=len(test_data)
    )
    request_metrics = {}

    global_train_rate = float(y_train.mean())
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
    request_metrics["popularity"] = per_request_metrics(
        y_test,
        popularity_scores,
        req_groups,
        jitter,
    )

    logistic_model = make_model(V1, use_hist_gradient_boosting=False)
    logistic_model.fit(train_data[V1], y_train)
    logistic_scores = logistic_model.predict_proba(test_data[V1])[:, 1]
    request_metrics["logistic_v1"] = per_request_metrics(
        y_test,
        logistic_scores,
        req_groups,
        jitter,
    )

    hist_model = make_model(HIST, use_hist_gradient_boosting=True)
    hist_model.fit(train_data[HIST], y_train)
    hist_scores = hist_model.predict_proba(test_data[HIST])[:, 1]
    request_metrics["hist_gradient_boosting_hist"] = per_request_metrics(
        y_test,
        hist_scores,
        req_groups,
        jitter,
    )

    bootstrap_rng = np.random.default_rng(SEED)
    bootstrap_draws = [
        bootstrap_rng.choice(
            len(test_users), size=len(test_users), replace=True
        )
        for _ in range(BOOTSTRAP_RESAMPLES)
    ]

    table_rows = []
    json_buckets = {}
    for bucket_name, _ in BUCKETS:
        positions = bucket_positions[bucket_name]
        table_row = {
            "bucket": bucket_name,
            "request_count": int(len(positions)),
        }
        json_bucket = {
            "request_count": int(len(positions)),
        }

        for scorer in SCORERS:
            auc_values = request_metrics[scorer]["within_request_auc"][positions]
            bucket_user_positions = test_user_positions[positions]
            summary = summarize_bucket_request_metrics(
                {"within_request_auc": auc_values},
                bucket_user_positions,
                len(test_users),
                bootstrap_draws,
            )["within_request_auc"]

            if summary["value"] is None:
                table_row[scorer] = "nan [nan, nan]"
            else:
                table_row[scorer] = format_metric(summary)
            json_bucket[scorer] = summary

        table_rows.append(table_row)
        json_buckets[bucket_name] = json_bucket

    table = pd.DataFrame(table_rows).set_index("bucket")
    table.index.name = "hist_n"
    print(table.to_string())

    payload = {
        "seed": SEED,
        "taste_sd": TASTE_SD,
        "bootstrap_repetitions": BOOTSTRAP_RESAMPLES,
        "buckets": json_buckets,
    }
    model_dir = ROOT / "ml" / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    with (model_dir / "coldstart.json").open("w", encoding="utf-8") as output_file:
        json.dump(payload, output_file, indent=2)
        output_file.write("\n")


if __name__ == "__main__":
    main()
