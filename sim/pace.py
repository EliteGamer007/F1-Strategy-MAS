"""Short-horizon pace from public timing, with a bounded compound trend."""
from statistics import median


def smooth(samples, slope, next_lap):
    """Forecast from strictly earlier (lap, seconds) observations in ONE clean stint.

    Project the last five times to the requested lap. Winsorise outliers about
    their median. Older samples have less weight, so a change in pace persists.
    """
    recent = samples[-5:]
    if not recent or recent[-1][0] >= next_lap:
        raise ValueError("Provide prior laps from one stint")
    projected = [time + slope * (next_lap - lap) for lap, time in recent]
    center = median(projected)
    bound = max(0.2, 2 * median(abs(x - center) for x in projected))
    weights = [0.72 ** (recent[-1][0] - lap) for lap, _ in recent]
    total = sum(w * min(center + bound, max(center - bound, x)) for w, x in zip(weights, projected))
    return total / sum(weights)


def project(samples, slope, next_lap):
    """Switch between persistence, robust pace and short momentum using only past errors."""
    if (not samples or samples[-1][0] >= next_lap
            or any(b[0] <= a[0] for a, b in zip(samples, samples[1:]))):
        raise ValueError("Forecasts require prior timing only")

    def candidates(history, lap):
        recent = history[-4:]
        times = [t for _, t in recent]
        drift = median(b - a for a, b in zip(times, times[1:])) if len(times) >= 3 else slope
        drift = max(-0.65, min(0.65, drift))
        return (smooth(recent, slope, lap), times[-1], times[-1] + drift)

    # Give stable pace the initial lead. Recent misses raise the weight of
    # faster-reacting estimates, particularly through a drying wet stint.
    losses = [0.0, 0.16, 0.28]
    for i in range(max(2, len(samples) - 6), len(samples)):
        lap, y = samples[i]
        predictions = candidates(samples[:i], lap)
        losses = [0.8 * loss + min(2.0, abs(y - pred)) for loss, pred in zip(losses, predictions)]
    weights = [2 ** (-2 * (loss - min(losses))) for loss in losses]
    return sum(w * estimate for w, estimate in zip(weights, candidates(samples, next_lap))) / sum(weights)


def public_pace(car, model):
    """Neutral wear prior. No access to another driver's private pace or true wear."""
    laps = []
    for entry in reversed(car.history):
        if entry["stops"] != car.stops or not entry["clean"]:
            break
        laps.append((entry["lap"], entry["time"]))
        if len(laps) == 10:
            break
    if not laps:
        return None
    return project(laps[::-1], model.fuel + model.tyres[car.tyre].wear, car.laps_done + 1)
