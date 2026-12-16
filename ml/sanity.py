import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.common import (
    build_logistic_pipeline,
    load_outcomes,
    split_by_user,
)
from ml.simulate import NOT_FEATURES


def main():
    with (ROOT / "ml" / "models" / "model_v1.json").open(
        encoding="utf-8"
    ) as metadata_file:
        metadata = json.load(metadata_file)

    numeric_features = metadata["features"]["numeric"]
    categorical_features = metadata["features"]["categorical"]
    features = numeric_features + categorical_features
    print(f"numeric features: {numeric_features}")
    print(f"categorical features: {categorical_features}")

    forbidden_features = set(NOT_FEATURES) | {
        "user_id",
        "request_id",
        "exercise_id",
    }
    assert not set(features).intersection(forbidden_features)

    outcomes = load_outcomes()
    train_data, test_data, _, _ = split_by_user(outcomes)
    X_train = train_data[features].copy()
    X_test = test_data[features].copy()
    y_train = train_data["completed"]
    y_test = test_data["completed"].to_numpy()

    def test_auc(model, train_features=X_train, test_features=X_test, labels=y_train):
        model.fit(train_features, labels)
        return roc_auc_score(y_test, model.predict_proba(test_features)[:, 1])

    full_auc = test_auc(build_logistic_pipeline(numeric_features, categorical_features))
    results = [{"control": "full logistic", "test AUC": full_auc}]

    shuffled_labels = np.random.default_rng(2026).permutation(y_train.to_numpy())
    shuffled_auc = test_auc(
        build_logistic_pipeline(numeric_features, categorical_features),
        labels=shuffled_labels,
    )
    assert 0.47 <= shuffled_auc <= 0.53
    results.append({"control": "shuffled train labels", "test AUC": shuffled_auc})

    drop_groups = [
        ("drop goal_match", {"goal_match"}),
        ("drop needs_equipment", {"needs_equipment"}),
        ("drop level/difficulty/gap", {"exercise_level_rank", "difficulty", "gap"}),
        (
            "drop time features",
            {"time_share", "default_minutes", "minutes_available"},
        ),
    ]
    for control, dropped_features in drop_groups:
        selected_numeric = [
            feature for feature in numeric_features if feature not in dropped_features
        ]
        selected_categorical = [
            feature
            for feature in categorical_features
            if feature not in dropped_features
        ]
        results.append(
            {
                "control": control,
                "test AUC": test_auc(
                    build_logistic_pipeline(selected_numeric, selected_categorical),
                    train_features=train_data[selected_numeric + selected_categorical],
                    test_features=test_data[selected_numeric + selected_categorical],
                ),
            }
        )

    train_hinge_features = X_train.copy()
    test_hinge_features = X_test.copy()
    train_hinge_features["time_over"] = (train_hinge_features["time_share"] - 0.5).clip(
        lower=0
    )
    test_hinge_features["time_over"] = (test_hinge_features["time_share"] - 0.5).clip(
        lower=0
    )
    hinge_auc = test_auc(
        build_logistic_pipeline(
            numeric_features + ["time_over"], categorical_features
        ),
        train_features=train_hinge_features,
        test_features=test_hinge_features,
    )
    results.append({"control": "hinge + time_over", "test AUC": hinge_auc})

    table = pd.DataFrame(results)
    table["change vs full model"] = table["test AUC"] - full_auc
    table["test AUC"] = table["test AUC"].map(lambda value: f"{value:.3f}")
    table["change vs full model"] = table["change vs full model"].map(
        lambda value: f"{value:+.3f}"
    )
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
