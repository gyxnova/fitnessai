"""Simulate outcomes with persistent user tastes and request-level history."""

from pathlib import Path

import numpy as np
import pandas as pd

from ml.simulate import PARAMS, sigmoid


NOT_FEATURES_V2 = [
    "signal",
    "p_signal",
    "completed",
    "taste_time",
    "taste_equip",
    "taste_challenge",
]


_HISTORY_PRIOR = 0.62


def _smoothed_rate(completed, count, strength):
    return (completed + strength * _HISTORY_PRIOR) / (count + strength)


def compute_history_features(rows):
    hist_n = len(rows)
    completed = sum(row[0] for row in rows)
    equip_rows = [row for row in rows if row[1] == 1]
    long_rows = [row for row in rows if row[2] >= 15]
    hard_rows = [row for row in rows if row[3] >= 2]

    return {
        "hist_n": hist_n,
        "hist_rate": _smoothed_rate(completed, hist_n, 5),
        "hist_n_equip": len(equip_rows),
        "hist_rate_equip": _smoothed_rate(
            sum(row[0] for row in equip_rows), len(equip_rows), 3
        ),
        "hist_n_long": len(long_rows),
        "hist_rate_long": _smoothed_rate(
            sum(row[0] for row in long_rows), len(long_rows), 5
        ),
        "hist_n_hard": len(hard_rows),
        "hist_rate_hard": _smoothed_rate(
            sum(row[0] for row in hard_rows), len(hard_rows), 5
        ),
    }


def _add_history_features(df):
    history_rows = df.copy()
    history_rows["_equip_completed"] = history_rows["completed"].where(
        history_rows["needs_equipment"] == 1, 0
    )
    history_rows["_long_count"] = (history_rows["default_minutes"] >= 15).astype(int)
    history_rows["_long_completed"] = history_rows["completed"].where(
        history_rows["_long_count"] == 1, 0
    )
    history_rows["_hard_count"] = (
        history_rows["exercise_level_rank"] >= 2
    ).astype(int)
    history_rows["_hard_completed"] = history_rows["completed"].where(
        history_rows["_hard_count"] == 1, 0
    )

    history = (
        history_rows.groupby(["user_id", "round", "request_id", "req_key", "t"])
        .agg(
            _n=("completed", "size"),
            _completed=("completed", "sum"),
            _equip_n=("needs_equipment", "sum"),
            _equip_completed=("_equip_completed", "sum"),
            _long_n=("_long_count", "sum"),
            _long_completed=("_long_completed", "sum"),
            _hard_n=("_hard_count", "sum"),
            _hard_completed=("_hard_completed", "sum"),
        )
        .reset_index()
        .sort_values(["user_id", "t"])
    )

    history_columns = {
        "hist_n": ("_n", 0.0),
        "_hist_completed": ("_completed", 0.0),
        "hist_n_equip": ("_equip_n", 0.0),
        "_hist_equip_completed": ("_equip_completed", 0.0),
        "hist_n_long": ("_long_n", 0.0),
        "_hist_long_completed": ("_long_completed", 0.0),
        "hist_n_hard": ("_hard_n", 0.0),
        "_hist_hard_completed": ("_hard_completed", 0.0),
    }
    for output_column, (source_column, fill_value) in history_columns.items():
        cumulative = history.groupby("user_id", sort=False)[source_column].cumsum()
        history[output_column] = (
            cumulative.groupby(history["user_id"], sort=False)
            .shift(1)
            .fillna(fill_value)
        )

    history["hist_n"] = history["hist_n"].astype(int)
    history["hist_n_equip"] = history["hist_n_equip"].astype(int)
    history["hist_n_long"] = history["hist_n_long"].astype(int)
    history["hist_n_hard"] = history["hist_n_hard"].astype(int)
    history["hist_rate"] = _smoothed_rate(
        history["_hist_completed"], history["hist_n"], 5
    )
    history["hist_rate_equip"] = _smoothed_rate(
        history["_hist_equip_completed"], history["hist_n_equip"], 3
    )
    history["hist_rate_long"] = _smoothed_rate(
        history["_hist_long_completed"], history["hist_n_long"], 5
    )
    history["hist_rate_hard"] = _smoothed_rate(
        history["_hist_hard_completed"], history["hist_n_hard"], 5
    )

    feature_columns = [
        "user_id",
        "round",
        "request_id",
        "req_key",
        "t",
        "hist_n",
        "hist_rate",
        "hist_n_equip",
        "hist_rate_equip",
        "hist_n_long",
        "hist_rate_long",
        "hist_n_hard",
        "hist_rate_hard",
    ]
    return df.merge(
        history[feature_columns],
        on=["user_id", "round", "request_id", "req_key", "t"],
        validate="many_to_one",
    )


def simulate_v2(candidates, taste_sd=0.8, seed=2026):
    rng = np.random.default_rng(seed)
    params = PARAMS
    users = sorted(candidates["user_id"].unique())
    trait_values = rng.normal(0, taste_sd, size=(len(users), 3))
    traits = pd.DataFrame(
        trait_values,
        columns=["taste_time", "taste_equip", "taste_challenge"],
    )
    traits.insert(0, "user_id", users)

    request_order = candidates[["user_id", "request_id"]].drop_duplicates()
    request_counts = request_order.groupby("user_id").size()
    request_counts_by_user = request_counts.to_dict()

    round_rows = []
    for round_number in range(1, 5):
        request_order["_order"] = rng.random(len(request_order))
        ordered = request_order.sort_values(
            ["user_id", "_order"]
        ).copy()
        ordered["round"] = round_number
        within_round = ordered.groupby("user_id", sort=False).cumcount() + 1
        ordered["t"] = within_round + (
            ordered["user_id"].map(request_counts_by_user) * (round_number - 1)
        )
        ordered["req_key"] = (
            ordered["user_id"].astype(str)
            + "_"
            + str(round_number)
            + "_"
            + ordered["request_id"].astype(str)
        )

        sampled = candidates.copy()
        sampled["_sample_order"] = rng.random(len(sampled))
        sampled = sampled.sort_values(
            ["user_id", "request_id", "_sample_order"]
        )
        sampled = sampled[
            sampled.groupby(["user_id", "request_id"], sort=False).cumcount()
            < params["shown_per_request"]
        ].drop(columns="_sample_order")
        round_rows.append(
            sampled.merge(
                ordered[
                    ["user_id", "request_id", "round", "req_key", "t"]
                ],
                on=["user_id", "request_id"],
                validate="many_to_one",
            )
        )

    df = pd.concat(round_rows, ignore_index=True)
    df = df.merge(traits, on="user_id", validate="many_to_one")

    df["time_share"] = df["default_minutes"] / df["minutes_available"]
    df["gap"] = df["user_level_rank"] - df["exercise_level_rank"]
    df["difficulty"] = df["exercise_level_rank"] - 1

    time_penalty = params["time_penalty"]
    goal_bonus = params["goal_bonus"]
    too_easy = params["too_easy"]
    equipment_penalty = params["equipment_penalty"]
    difficulty_penalty = params["difficulty_penalty"]
    df["signal"] = (
        params["baseline"]
        - time_penalty * (df["time_share"] - 0.5).clip(lower=0)
        + goal_bonus * df["goal_match"]
        - too_easy * df["gap"].clip(lower=0)
        - equipment_penalty * df["needs_equipment"]
        - difficulty_penalty * df["difficulty"]
        - df["taste_time"] * (df["default_minutes"] / 15 - 1)
        - df["taste_equip"] * df["needs_equipment"]
        + df["taste_challenge"] * df["difficulty"]
    )
    df["p_signal"] = sigmoid(df["signal"])
    noisy = df["signal"] + params["noise_sd"] * rng.normal(size=len(df))
    df["completed"] = (rng.random(len(df)) < sigmoid(noisy)).astype(int)

    return _add_history_features(df)


def summarize(out):
    final_history = out.sort_values(["user_id", "t"]).groupby("user_id").tail(1)
    user_correlation = final_history["hist_rate_equip"].corr(
        final_history["taste_equip"]
    )

    by_taste = final_history.sort_values("taste_equip")
    group_size = max(1, int(np.ceil(len(by_taste) * 0.1)))
    bottom_users = set(by_taste.head(group_size)["user_id"])
    top_users = set(by_taste.tail(group_size)["user_id"])
    equipment_rows = out[out["needs_equipment"] == 1]
    bottom_rate = equipment_rows[
        equipment_rows["user_id"].isin(bottom_users)
    ]["completed"].mean()
    top_rate = equipment_rows[
        equipment_rows["user_id"].isin(top_users)
    ]["completed"].mean()

    print(
        f"rows: {len(out)}, requests: {out['req_key'].nunique()}, "
        f"completion rate: {out['completed'].mean():.3f}"
    )
    print(
        "correlation(final hist_rate_equip, taste_equip) across users: "
        f"{user_correlation:.3f}"
    )
    print(
        "needs_equipment completion rate (top 10% vs bottom 10% by taste_equip): "
        f"{top_rate:.3f} vs {bottom_rate:.3f}"
    )


if __name__ == "__main__":
    data_dir = Path(__file__).resolve().parent / "data"
    outcomes = simulate_v2(pd.read_csv(data_dir / "candidates.csv"))
    outcomes.to_csv(data_dir / "outcomes_v2.csv", index=False)
    summarize(outcomes)
