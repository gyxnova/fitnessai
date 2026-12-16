from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


ROOT = Path(__file__).resolve().parent.parent
SEED = 2026
NUMERIC_FEATURES = [
    "user_level_rank",
    "n_equipment",
    "owns_dumbbells",
    "owns_mat",
    "owns_band",
    "owns_barbell",
    "exercise_level_rank",
    "default_minutes",
    "minutes_available",
    "goal_match",
    "needs_equipment",
    "time_share",
    "gap",
    "difficulty",
]
CATEGORICAL_FEATURES = ["area", "user_goal"]
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES


def load_outcomes():
    return pd.read_csv(ROOT / "ml" / "data" / "outcomes.csv")


def split_by_user(outcomes):
    rng = np.random.default_rng(SEED)
    users = outcomes["user_id"].unique()
    shuffled_users = rng.permutation(users)
    train_user_count = int(0.8 * len(shuffled_users))
    train_users = shuffled_users[:train_user_count]
    test_users = shuffled_users[train_user_count:]
    assert set(train_users).isdisjoint(set(test_users))

    train_mask = outcomes["user_id"].isin(train_users)
    test_mask = outcomes["user_id"].isin(test_users)
    train_data = outcomes.loc[train_mask].copy()
    test_data = outcomes.loc[test_mask].copy().reset_index(drop=True)
    return train_data, test_data, train_users, test_users


def build_preprocessor(
    scale_numeric,
    numeric_features=NUMERIC_FEATURES,
    categorical_features=CATEGORICAL_FEATURES,
):
    numeric_transformer = StandardScaler() if scale_numeric else "passthrough"
    return ColumnTransformer(
        [
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore"),
                categorical_features,
            ),
            ("numeric", numeric_transformer, numeric_features),
        ],
        sparse_threshold=0,
    )


def build_logistic_pipeline(
    numeric_features=NUMERIC_FEATURES,
    categorical_features=CATEGORICAL_FEATURES,
):
    return Pipeline(
        [
            (
                "preprocessor",
                build_preprocessor(
                    scale_numeric=True,
                    numeric_features=numeric_features,
                    categorical_features=categorical_features,
                ),
            ),
            ("classifier", LogisticRegression(max_iter=1000)),
        ]
    )


def build_models():
    return {
        "logistic_regression": build_logistic_pipeline(),
        "hist_gradient_boosting": Pipeline(
            [
                ("preprocessor", build_preprocessor(scale_numeric=False)),
                (
                    "classifier",
                    HistGradientBoostingClassifier(random_state=SEED),
                ),
            ]
        ),
    }
