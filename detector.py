"""Negative-change detector (Milestone 3 AI component, Week 7: anomaly detection).

For each day, every signal is compared with the user's OWN recent history:
    robust z = (today - median of previous 56 days) / (1.4826 x MAD of previous 56 days)
The MAD never goes below a small minimum spread per signal (MIN_SPREAD), so a user whose
values barely move (e.g. the same sleep typed in every day) does not get alerts for tiny changes.
Only the unhealthy direction counts (higher resting HR or stress; lower sleep, steps,
exercise or nutrition). The daily score is the mean of these one-sided z-scores,
smoothed over 3 days. An alert is raised when the score exceeds THRESHOLD, which was
chosen on validation users as the lowest value giving <= 1 false alarm per user-month.
"""
import numpy as np
import pandas as pd

SIGNALS = {  # +1: higher is worse, -1: lower is worse
    "resting_hr": +1,
    "sleep_hours": -1,
    "steps": -1,
    "stress": +1,
    "exercise_min": -1,
    "nutrition_score": -1,
}
WINDOW = 56        # days of personal history
MIN_DAYS = 14      # minimum valid days before a signal is scored
SMOOTH = 3         # days in the rolling mean of the score
THRESHOLD = 0.68   # chosen on validation users (see notebook, section 4)
CLIP = 6.0
MIN_SPREAD = {     # smallest MAD used per signal: below the 1st percentile seen in the data
    "resting_hr": 1.0,       # bpm
    "sleep_hours": 0.25,     # h
    "steps": 300.0,
    "stress": 3.0,           # points of 100
    "exercise_min": 5.0,     # min
    "nutrition_score": 3.0,  # points of 100
}

LABELS = {
    "resting_hr": "resting heart rate",
    "sleep_hours": "sleep",
    "steps": "steps",
    "stress": "stress",
    "exercise_min": "exercise",
    "nutrition_score": "nutrition score",
}


def _robust_z(values: pd.Series, col: str) -> pd.Series:
    prev = values.shift(1)                      # only days BEFORE today
    med = prev.rolling(WINDOW, min_periods=MIN_DAYS).median()
    mad = (prev - med).abs().rolling(WINDOW, min_periods=MIN_DAYS).median()
    mad = mad.clip(lower=MIN_SPREAD[col])
    return (values - med) / (1.4826 * mad)


def score_user(history: pd.DataFrame) -> pd.DataFrame:
    """Score one user's daily history (sorted by date, one row per day).

    Returns the input with one column per signal (`bad_<signal>`: how far today is
    in the unhealthy direction, in robust SDs, 0 if healthy or missing), plus
    `score`, `alert` and `top_reasons`.
    """
    h = history.sort_values("date").reset_index(drop=True).copy()
    bad = pd.DataFrame(index=h.index)
    for col, direction in SIGNALS.items():
        z = (direction * _robust_z(h[col], col)).clip(-CLIP, CLIP)
        bad[col] = z.clip(lower=0).fillna(0)
    h["score_raw"] = bad.mean(axis=1)
    h["score"] = h["score_raw"].rolling(SMOOTH, min_periods=1).mean()
    h["alert"] = h["score"] > THRESHOLD
    for col in SIGNALS:
        h["bad_" + col] = bad[col]
    cols = np.array(list(SIGNALS))
    vals = bad[list(SIGNALS)].to_numpy()
    order = np.argsort(-vals, axis=1, kind="stable")[:, :3]
    h["top_reasons"] = [
        [str(cols[j]) for j in order[i] if vals[i, j] >= 1.0] for i in range(len(h))
    ]
    return h


def score_all(daily: pd.DataFrame) -> pd.DataFrame:
    """Score every user in a daily_metrics table."""
    parts = [score_user(d) for _, d in daily.groupby("user_id", sort=True)]
    return pd.concat(parts, ignore_index=True)


def explain(row: pd.Series, history: pd.DataFrame) -> list:
    """Plain-language reasons for one scored day, compared with the user's own median."""
    prev = history[history.date < row["date"]].tail(WINDOW)
    out = []
    for col in row["top_reasons"]:
        usual = prev[col].median()
        today = row[col]
        if pd.isna(today) or pd.isna(usual):
            continue
        unit = {"resting_hr": " bpm", "sleep_hours": " h", "steps": "", "stress": "/100",
                "exercise_min": " min", "nutrition_score": "/100"}[col]
        fmt = (lambda v: f"{v:,.0f}") if col in ("steps", "exercise_min") else (lambda v: f"{v:.1f}")
        word = "higher" if SIGNALS[col] > 0 else "lower"
        verb = "are" if col == "steps" else "is"
        out.append(f"Your {LABELS[col]} {verb} {word} than usual for you: {fmt(today)}{unit} "
                   f"vs your usual {fmt(usual)}{unit}.")
    return out