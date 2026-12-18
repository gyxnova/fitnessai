"""Simulate user outcomes (completed or skipped) for the safe candidates.

The simulator is the "world" the model has to learn. Each rule below is a
planted effect, written as a change to the logit (log-odds) of completing.
A model trained on this data can only rediscover these rules, so the results
show that the pipeline and method work, not that real people benefit.
"""

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

SEED = 2026
PARAMS = {
    "baseline": 0.6,             # about 65% completion before any rule
    "time_penalty": 1.5,         # per unit of time share above 0.5
    "goal_bonus": 0.5,           # exercise matches the user's own goal
    "too_easy": 0.3,             # per level the exercise is below the user's level
    "equipment_penalty": 0.3,    # exercise needs equipment
    "difficulty_penalty": 0.4,   # per level above beginner
    "noise_sd": 0.5,             # hidden per-row randomness
    "shown_per_request": 5,      # how many candidates are shown per request
}

# Columns the model must never use as features: they contain the answer.
NOT_FEATURES = ["signal", "p_signal", "completed"]


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def simulate(candidates, params=PARAMS, seed=SEED, scale=1.0):
    rng = np.random.default_rng(seed)
    df = candidates.copy()
    time_penalty = params["time_penalty"] * scale
    goal_bonus = params["goal_bonus"] * scale
    too_easy = params["too_easy"] * scale
    equipment_penalty = params["equipment_penalty"] * scale
    difficulty_penalty = params["difficulty_penalty"] * scale

    # 1. Random exposure: show a random subset of each request's candidates,
    #    so the logged data is not biased towards whatever is listed first.
    df["_order"] = rng.random(len(df))
    df = df.sort_values(["request_id", "_order"])
    df = df[df.groupby("request_id").cumcount() < params["shown_per_request"]]
    df = df.drop(columns="_order").reset_index(drop=True)

    # 2. Features used by the rules.
    df["time_share"] = df["default_minutes"] / df["minutes_available"]
    df["gap"] = df["user_level_rank"] - df["exercise_level_rank"]
    df["difficulty"] = df["exercise_level_rank"] - 1

    # 3. The planted rules, without noise.
    df["signal"] = (
        params["baseline"]
        - time_penalty * (df["time_share"] - 0.5).clip(lower=0)
        + goal_bonus * df["goal_match"]
        - too_easy * df["gap"].clip(lower=0)
        - equipment_penalty * df["needs_equipment"]
        - difficulty_penalty * df["difficulty"]
    )

    # 4. Noiseless probability: the best any model could rank with.
    df["p_signal"] = sigmoid(df["signal"])

    # 5. Draw the outcome with hidden noise added.
    noisy = df["signal"] + params["noise_sd"] * rng.normal(size=len(df))
    df["completed"] = (rng.random(len(df)) < sigmoid(noisy)).astype(int)
    return df


def summarize(out):
    """Print completion rates by group. Each should move in the planted direction."""
    print(
        f"rows: {len(out)}, requests: {out['request_id'].nunique()}, "
        f"completion rate: {out['completed'].mean():.3f}"
    )
    print("by exercise level:", out.groupby("exercise_level_rank")["completed"].mean().round(3).to_dict())
    print("by goal_match:", out.groupby("goal_match")["completed"].mean().round(3).to_dict())
    print("by needs_equipment:", out.groupby("needs_equipment")["completed"].mean().round(3).to_dict())
    print("by levels below the user:", out.groupby(out["gap"].clip(lower=0))["completed"].mean().round(3).to_dict())
    share = pd.cut(out["time_share"], [0, 0.5, 1.0, np.inf], labels=["<=0.5", "0.5-1", ">1"])
    print("by time share:", out.groupby(share, observed=True)["completed"].mean().round(3).to_dict())
    print(f"ceiling AUC (rank by p_signal): {roc_auc_score(out['completed'], out['p_signal']):.3f}")


if __name__ == "__main__":
    candidates = pd.read_csv("ml/data/candidates.csv")
    outcomes = simulate(candidates)
    outcomes.to_csv("ml/data/outcomes.csv", index=False)
    summarize(outcomes)