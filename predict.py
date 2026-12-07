"""
Model <-> API sözleşmesi (contract).

API, modelden SADECE bu fonksiyonu çağırır:

    predict(history: list[dict]) -> dict

history : Bir kullanıcının günlük verisi, tarihe göre eskiden yeniye sıralı.
          Her satır: {"date": "YYYY-MM-DD", "sleep_hours": 7.1, "steps": 8000,
                      "exercise_min": 20, "nutrition_score": 60, "resting_hr": 64}
          Eksik değer None olabilir. (API şu an "stress" saklamıyor; yoksa boş sayılır.)

Dönen sözlük (model değişse de bu şekil DEĞİŞMEZ):
    {
      "model":    "detector_v1_robust_z",
      "forecast": {"sleep_hours": 7.0, "steps": 8000.0},   # yarın için tahmin (veya None)
      "alert":    True/False,                              # son gün için uyarı var mı
      "anomalies": [ {"date", "metric_name", "severity", "description"} ],
      "reason":   "kısa açıklama"
    }

Şimdi: uyarıyı Yiğit'in eğittiği detector.py (Milestone 3/4) veriyor.
Yarın tahmini hâlâ M2 baseline'ı (son 7 günün ortalaması).
Eski M2 z-skor baseline'ı kaldırıldı; main.py'ye dokunulmadı.
"""

from statistics import mean

import numpy as np
import pandas as pd

import detector  # Yiğit'in dosyası, aynen kullanılıyor (değiştirilmedi)

MODEL_NAME = "detector_v1_robust_z"
COLUMNS = ["date"] + list(detector.SIGNALS)   # detector'ın beklediği sütunlar


def _forecast(history) -> dict:
    """Yarın için tahmin: son 7 günün ortalaması (7 günlük hareketli ortalama baseline'ı)."""
    out = {}
    for key in ("sleep_hours", "steps"):
        last7 = [r.get(key) for r in history[-7:] if r.get(key) is not None]
        out[key] = round(mean(last7), 2) if len(last7) >= 4 else None
    return out


def _severity(bad_z: float) -> str:
    return "high" if bad_z >= 3 else "medium" if bad_z >= 2.5 else "low"


def _to_frame(history) -> pd.DataFrame:
    """API'nin liste halindeki verisini detector'ın beklediği tabloya çevirir."""
    df = pd.DataFrame(history)
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = np.nan                   # örn. stress: API'de yok -> boş
    df = df[COLUMNS].copy()
    for col in detector.SIGNALS:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def predict(history: list) -> dict:
    if not history:
        return {"model": MODEL_NAME, "forecast": {"sleep_hours": None, "steps": None},
                "alert": False, "anomalies": [], "reason": "No data"}

    scored = detector.score_user(_to_frame(history))
    last = scored.iloc[-1]
    alert = bool(last["alert"])

    anomalies = []
    if alert:
        for col in last["top_reasons"]:
            one = last.copy()
            one["top_reasons"] = [col]
            lines = detector.explain(one, scored)
            if not lines:
                continue
            anomalies.append({
                "date": str(last["date"]),
                "metric_name": col,
                "severity": _severity(float(last["bad_" + col])),
                "description": lines[0],
            })

    score = float(last["score"])
    if alert:
        reason = (f"The last days are unhealthy compared with your own history "
                  f"(score {score:.2f} is above the alert threshold {detector.THRESHOLD}).")
    else:
        reason = (f"Within your usual range, or not enough history yet "
                  f"(score {score:.2f}, alert threshold {detector.THRESHOLD}).")

    return {
        "model": MODEL_NAME,
        "forecast": _forecast(history),
        "alert": alert,
        "anomalies": anomalies,
        "reason": reason,
    }
