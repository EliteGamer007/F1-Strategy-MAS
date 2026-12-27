"""Driver-held-out check of the dry, unaccelerated pace trend. No model files are changed."""
import json

import numpy as np

from tools.fit_model import fit_pace, load_laps


def evaluate():
    laps = load_laps()
    errors = {}
    for driver, held_out in laps.groupby("driver"):
        fit = fit_pace(laps[laps.driver != driver])
        clean = held_out[held_out.clean & held_out.lap.between(2, 46)]
        for (_, tyre), stint in clean.groupby(["stint", "compound"]):
            if len(stint) < 6 or tyre not in ("SOFT", "MEDIUM", "HARD"):
                continue
            # The first three clean laps establish the intercept for this unseen driver/stint.
            # Predict all subsequent clean laps without using any of their lap times.
            start = stint.iloc[:3]
            test = stint.iloc[3:]
            anchor = start.lap_time_s.mean()
            fuel = fit["fuel_s_per_lap"] * (test.lap - start.lap.mean())
            age = test.tyre_age - start.tyre_age.mean()
            slope = fit["wear_s_per_lap"]["MEDIUM"] * {"SOFT": 2, "MEDIUM": 1, "HARD": 0.6}[tyre]
            predictions = {
                "flat": anchor,
                "fuel_only": anchor + fuel,
                "sprint_trend_unscaled": anchor + fuel + slope * age,
            }
            for group in (tyre, "all"):
                result = errors.setdefault(group, {"stints": 0, "errors": {}})
                result["stints"] += 1
                for name, pred in predictions.items():
                    result["errors"].setdefault(name, []).extend(abs(test.lap_time_s - pred))
    return {
        tyre: {"stints": result["stints"], "laps": len(result["errors"]["flat"]),
               "mae_seconds": {name: round(float(np.mean(values)), 3) for name, values in result["errors"].items()}}
        for tyre, result in errors.items()
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
