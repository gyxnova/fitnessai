import json
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.common import (  # noqa: E402
    CATEGORICAL_FEATURES,
    FEATURES,
    NUMERIC_FEATURES,
    SEED,
    build_logistic_pipeline,
    build_preprocessor,
    split_by_user,
)
from ml.simulate_v2 import NOT_FEATURES_V2, simulate_v2  # noqa: E402


V1 = list(FEATURES)
HIST = V1 + [
    "hist_n",
    "hist_rate",
    "hist_rate_equip",
    "hist_rate_long",
    "hist_rate_hard",
    "hist_n_equip",
    "hist_n_long",
    "hist_n_hard",
]
HIST_REL = HIST + ["rel_equip", "rel_long", "rel_hard"]
FEATURE_LISTS = {"V1": V1, "HIST": HIST, "HIST_REL": HIST_REL}
METRICS = (
    ("within-request AUC", "within_request_auc"),
    ("precision@1", "precision_at_1"),
    ("NDCG@5", "ndcg_at_5"),
)
FORBIDDEN_FEATURES = {
    "user_id",
    "request_id",
    "req_key",
    "exercise_id",
}
BOOTSTRAP_REPETITIONS = 300


def add_derived_features(df):
    df = df.copy()
    df["is_long"] = (df["default_minutes"] >= 15).astype(int)
    df["is_hard"] = (df["exercise_level_rank"] >= 2).astype(int)
    df["rel_equip"] = df["needs_equipment"] * (
        df["hist_rate_equip"] - df["hist_rate"]
    )
    df["rel_long"] = df["is_long"] * (df["hist_rate_long"] - df["hist_rate"])
    df["rel_hard"] = df["is_hard"] * (df["hist_rate_hard"] - df["hist_rate"])
    return df


def assert_feature_safety():
    forbidden = set(NOT_FEATURES_V2) | FORBIDDEN_FEATURES
    for name, features in FEATURE_LISTS.items():
        assert not forbidden.intersection(features), (
            f"{name} contains forbidden features: "
            f"{sorted(forbidden.intersection(features))}"
        )


def check_history_leakage(df, seed=SEED):
    requests = (
        df.groupby(["user_id", "req_key"], sort=False)
        .agg(
            t=("t", "first"),
            hist_n=("hist_n", "first"),
        )
        .reset_index()
    )
    first_requests = requests.sort_values("t").groupby("user_id").head(1)
    assert first_requests["hist_n"].eq(0).all(), (
        "A user's first request must have hist_n == 0."
    )

    sample_size = min(200, len(requests))
    sampled = requests.sample(
        n=sample_size, replace=False, random_state=np.random.default_rng(seed)
    )
    user_rows = {
        user_id: group for user_id, group in df.groupby("user_id", sort=False)
    }
    for row in sampled.itertuples(index=False):
        earlier_rows = user_rows[row.user_id]
        brute_force_hist_n = int((earlier_rows["t"] < row.t).sum())
        assert brute_force_hist_n == row.hist_n, (
            f"hist_n mismatch for user {row.user_id}, request {row.req_key}: "
            f"{row.hist_n} != {brute_force_hist_n}"
        )


def make_model(feature_set, use_hist_gradient_boosting=False):
    categorical = [
        feature for feature in feature_set if feature in CATEGORICAL_FEATURES
    ]
    numeric = [feature for feature in feature_set if feature not in categorical]
    if not use_hist_gradient_boosting:
        return build_logistic_pipeline(
            numeric_features=numeric,
            categorical_features=categorical,
        )
    return Pipeline(
        [
            (
                "preprocessor",
                build_preprocessor(
                    scale_numeric=False,
                    numeric_features=numeric,
                    categorical_features=categorical,
                ),
            ),
            (
                "classifier",
                HistGradientBoostingClassifier(random_state=SEED),
            ),
        ]
    )


def per_request_metrics(y_true, scores, groups, jitter):
    metric_values = {
        "within_request_auc": [],
        "precision_at_1": [],
        "ndcg_at_5": [],
    }
    request_users = []
    discount = 1 / np.log2(np.arange(2, 7))

    for positions in groups:
        relevance = y_true[positions]
        adjusted_scores = scores[positions] + jitter[positions]
        ranked_relevance = relevance[
            np.argsort(-adjusted_scores, kind="stable")
        ]

        positive_scores = adjusted_scores[relevance == 1]
        negative_scores = adjusted_scores[relevance == 0]
        if positive_scores.size and negative_scores.size:
            metric_values["within_request_auc"].append(
                float(
                    np.count_nonzero(
                        positive_scores[:, None] > negative_scores[None, :]
                    )
                    / (positive_scores.size * negative_scores.size)
                )
            )
        else:
            metric_values["within_request_auc"].append(np.nan)

        metric_values["precision_at_1"].append(float(ranked_relevance[0]))
        gains = ranked_relevance[:5]
        dcg = float(np.sum(gains * discount[: len(gains)]))
        ideal_gains = min(int(relevance.sum()), 5)
        idcg = float(discount[:ideal_gains].sum())
        metric_values["ndcg_at_5"].append(dcg / idcg if idcg else 0.0)

    return {
        metric: np.asarray(values, dtype=float)
        for metric, values in metric_values.items()
    }


def summarize_request_metrics(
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
        point_value = float(user_sums.sum() / user_counts.sum())

        bootstrap_values = []
        for sampled_users in bootstrap_draws:
            sampled_sum = float(user_sums[sampled_users].sum())
            sampled_count = int(user_counts[sampled_users].sum())
            assert sampled_count > 0, (
                f"Bootstrap sample has no valid requests for {metric}."
            )
            bootstrap_values.append(sampled_sum / sampled_count)

        low, high = np.percentile(bootstrap_values, [2.5, 97.5])
        summary[metric] = {
            "value": point_value,
            "ci95": [float(low), float(high)],
        }
    return summary


def format_metric(metric_summary):
    value = metric_summary["value"]
    low, high = metric_summary["ci95"]
    return f"{value:.3f} [{low:.3f}, {high:.3f}]"


def run_experiment(df, taste_sd, bootstrap_draws):
    train_data, test_data, train_users, test_users = split_by_user(df)
    assert set(train_users).isdisjoint(set(test_users))

    X_train = train_data
    y_train = train_data["completed"]
    X_test = test_data
    y_test = test_data["completed"].to_numpy()
    req_groups = list(test_data.groupby("req_key", sort=False).indices.values())
    req_user_ids = np.asarray(
        [test_data.iloc[positions[0]]["user_id"] for positions in req_groups]
    )
    test_user_positions = pd.Index(test_users).get_indexer(req_user_ids)
    assert (test_user_positions >= 0).all()

    jitter = np.random.default_rng(SEED + 1).uniform(
        0, 1e-12, size=len(test_data)
    )
    request_metrics = {}

    random_scores = np.random.default_rng(SEED).random(len(test_data))
    request_metrics["random"] = per_request_metrics(
        y_test,
        random_scores,
        req_groups,
        jitter,
    )

    global_train_rate = float(y_train.mean())
    exercise_rates = train_data.groupby("exercise_id")["completed"].agg(
        ["sum", "count"]
    )
    popularity = (
        exercise_rates["sum"] + 5 * global_train_rate
    ) / (exercise_rates["count"] + 5)
    popularity_scores = (
        test_data["exercise_id"].map(popularity).fillna(global_train_rate).to_numpy()
    )
    request_metrics["popularity"] = per_request_metrics(
        y_test,
        popularity_scores,
        req_groups,
        jitter,
    )

    model_specs = [
        ("logistic_v1", V1, False),
        ("logistic_hist", HIST, False),
        ("logistic_hist_rel", HIST_REL, False),
        ("hist_gradient_boosting_v1", V1, True),
        ("hist_gradient_boosting_hist", HIST, True),
    ]
    best_model = None
    best_model_name = None
    best_model_auc = -np.inf
    for model_name, feature_set, use_hist_gradient_boosting in model_specs:
        model = make_model(feature_set, use_hist_gradient_boosting)
        model.fit(X_train[feature_set], y_train)
        predictions = model.predict_proba(X_test[feature_set])[:, 1]
        scorer_metrics = per_request_metrics(
            y_test,
            predictions,
            req_groups,
            jitter,
        )
        request_metrics[model_name] = scorer_metrics
        auc = float(np.nanmean(scorer_metrics["within_request_auc"]))
        if auc > best_model_auc:
            best_model = model
            best_model_name = model_name
            best_model_auc = auc

    request_metrics["oracle"] = per_request_metrics(
        y_test,
        test_data["p_signal"].to_numpy(),
        req_groups,
        jitter,
    )

    results = {
        scorer: summarize_request_metrics(
            scorer_metrics,
            test_user_positions,
            len(test_users),
            bootstrap_draws,
        )
        for scorer, scorer_metrics in request_metrics.items()
    }
    return results, best_model, best_model_name, len(train_users), len(test_users)


def print_results_table(taste_sd, results):
    rows = []
    for scorer, metrics in results.items():
        row = {"scorer": scorer}
        for column, metric in METRICS:
            row[column] = format_metric(metrics[metric])
        rows.append(row)
    table = pd.DataFrame(rows).set_index("scorer")
    table.index.name = f"taste_sd={taste_sd} / scorer"
    print(table.to_string())


def main():
    assert_feature_safety()
    candidates = pd.read_csv(ROOT / "ml" / "data" / "candidates.csv")
    user_count = candidates["user_id"].nunique()
    test_user_count = user_count - int(0.8 * user_count)
    bootstrap_rng = np.random.default_rng(SEED)
    bootstrap_draws = [
        bootstrap_rng.choice(
            test_user_count, size=test_user_count, replace=True
        )
        for _ in range(BOOTSTRAP_REPETITIONS)
    ]

    all_results = {}
    model_metadata = None
    model_to_save = None
    for taste_sd in (0.0, 0.8):
        df = simulate_v2(candidates, taste_sd)
        df = add_derived_features(df)
        check_history_leakage(df)
        results, best_model, best_model_name, train_count, test_count = (
            run_experiment(df, taste_sd, bootstrap_draws)
        )
        all_results[str(taste_sd)] = results
        print_results_table(taste_sd, results)
        if taste_sd == 0.8:
            model_to_save = best_model
            model_metadata = {
                "version": "v2",
                "chosen_scorer": best_model_name,
                "feature_lists": FEATURE_LISTS,
                "metrics": results,
                "train_user_count": train_count,
                "test_user_count": test_count,
                "seed": SEED,
                "taste_sd": taste_sd,
                "scikit_learn_version": sklearn.__version__,
            }

    model_dir = ROOT / "ml" / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(model_to_save, model_dir / "model_v2.joblib")
    with (model_dir / "model_v2.json").open("w", encoding="utf-8") as file:
        json.dump(model_metadata, file, indent=2)
        file.write("\n")
    results_payload = {
        "seed": SEED,
        "bootstrap_repetitions": BOOTSTRAP_REPETITIONS,
        "metrics": all_results,
    }
    with (model_dir / "results_v2.json").open("w", encoding="utf-8") as file:
        json.dump(results_payload, file, indent=2)
        file.write("\n")


if __name__ == "__main__":
    main()
