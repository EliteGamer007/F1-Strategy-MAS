"""Build retrospective sprint settings from local green laps. Separate from pace validation."""
import json
from statistics import median

import pandas as pd

from sim.model import DATA, TYRES
from tools.validate_events import clean, load, runs, stint_trend

# Circuit, race sample, layout source, passing threshold and traffic charge (illustrative).
META = {
    "monaco": ("Monaco", "monaco-2023", 2024, 0.85, 0.90),
    "yas": ("Yas Marina", "yas-2025", 2023, 0.26, 0.36),
    "melbourne": ("Albert Park", "melbourne-2026", 2025, 0.32, 0.42),
    "mexico": ("Mexico City", "mexico-2025", 2025, 0.24, 0.40),
    "shanghai": ("Shanghai", "shanghai-2026", 2026, 0.18, 0.32),
    "miami": ("Miami", "miami-2026", 2026, 0.26, 0.40),
    "spa": ("Spa-Francorchamps", "spa-2026", 2026, 0.12, 0.24),
}


EXTRA = {
    "sakhir": ("Bahrain", "sakhir-2024", 0.17, 0.32),
    "jeddah": ("Jeddah", "jeddah-2024", 0.23, 0.36),
    "suzuka": ("Suzuka", "suzuka-2024", 0.45, 0.55),
    "imola": ("Imola", "imola-2024", 0.55, 0.66),
    "montreal": ("Montréal", "montreal-2026", 0.21, 0.31),
    "barcelona": ("Barcelona", "barcelona-2024", 0.38, 0.5),
    "spielberg": ("Red Bull Ring", "spielberg-2024", 0.16, 0.27),
    "budapest": ("Hungaroring", "budapest-2024", 0.6, 0.7),
    "zandvoort": ("Zandvoort", "zandvoort-2024", 0.58, 0.71),
    "monza": ("Monza", "monza-2023", 0.14, 0.28),
    "baku": ("Baku", "baku-2024", 0.18, 0.32),
    "singapore": ("Singapore", "singapore-2024", 0.56, 0.67),
    "austin": ("Austin", "austin-2024", 0.23, 0.36),
    "interlagos": ("Interlagos", "interlagos-2023", 0.21, 0.35),
    "vegas": ("Las Vegas", "vegas-2024", 0.13, 0.29),
    "lusail": ("Lusail", "lusail-2024", 0.39, 0.52),
}


def pit_losses(frame, dry):
    values = []
    for code, laps in frame.groupby("driver"):
        good = dry[dry.driver == code]
        rows = list(laps.itertuples())
        for a, b in zip(rows, rows[1:]):
            if not (a.inlap and b.outlap and b.lap == a.lap + 1 and a.green and b.green
                    and a.tyre in TYRES and b.tyre in TYRES):
                continue
            nearby = good[(good.lap - a.lap).abs() <= 7]
            if len(nearby) < 4:
                continue
            loss = a.time + b.time - 2 * nearby.time.median()
            if 12 <= loss <= 35:
                values.append(loss)
    return values


def settings(name, event, year, passing, traffic):
    frame = load(event)
    dry = clean(frame[frame.tyre.isin(TYRES)])
    losses = pit_losses(frame, dry)
    # A fuel prior is needed to turn observed combined slopes into wear estimates.
    # Retain Silverstone's ratios where the data do not identify a compound reliably.
    fuel = -0.064
    base = float((dry.time - fuel * dry.lap).median())
    scale = int(frame.lap.max()) / 20
    wear, counts = {}, {}
    for tyre, prior in zip(TYRES, (0.264, 0.132, 0.079)):
        samples = [stint_trend(points) for t, points in runs(frame) if t == tyre and len(points) >= 6]
        counts[tyre] = len(samples)
        estimate = (median(samples) - fuel) * scale if samples else prior
        weight = len(samples) / (len(samples) + 12)
        estimate = max(0.55 * prior, min(1.65 * prior, estimate))
        wear[tyre] = round(weight * estimate + (1 - weight) * prior, 4)
    return dict(name=name, event=event, layout=year, pace=round(base, 2), dry_laps=len(dry),
                pit=round(median(losses), 2) if len(losses) >= 4 else 21.0,
                stops=len(losses), fuel=round(fuel * scale, 4), wear=wear, stints=counts,
                passing=passing, traffic=traffic)


def main():
    profiles = {"silverstone": dict(name="Silverstone", event="silverstone-2026", layout=2026,
                                    pace=94.97, pit=21.0, stops=24, passing=0.1, traffic=0.3)}
    refs = json.loads((DATA / "pit_reference.json").read_text())
    inputs = dict(META)
    for circuit, (name, race, passing, traffic) in EXTRA.items():
        inputs[circuit] = (name, race, refs[circuit]["layout"], passing, traffic)
    for circuit, meta in inputs.items():
        profile = settings(*meta)
        if profile["dry_laps"] < 80:
            raise ValueError(f"Too few dry laps for {circuit}")
        if profile["stops"] < 4:
            profile["pit"] = refs[circuit]["normal"]
        print(circuit, profile["pace"], profile["pit"], profile["stops"], profile["wear"])
        profiles[circuit] = profile
    for circuit, profile in profiles.items():
        ref = refs[circuit]
        scale = profile["pit"] / ref["normal"]
        profile["vsc"] = round(ref["vsc"] * scale, 2) if circuit != "silverstone" else 14.0
        profile["sc"] = round(ref["sc"] * scale, 2) if circuit != "silverstone" else json.loads(
            (DATA / "race_model.json").read_text())["safety_car"]["pit_loss_s"]
        stem = DATA / "silverstone_2026" if circuit == "silverstone" else DATA / "circuits" / circuit
        track = pd.read_csv(f"{stem}_track.csv")
        profile["length"] = int(round(track.distance.max()))
        profile["turns"] = int(pd.read_csv(f"{stem}_corners.csv").number.max())
        # Small, aspect-preserving outline for the circuit picker.
        points = track[["x", "y"]].iloc[::max(1, len(track) // 125)]
        span = points.max() - points.min()
        scale = min(144 / span.x, 76 / span.y)
        points = (points - points.min() - span / 2) * scale
        profile["outline"] = " ".join(f"{80 + p.x:.1f},{44 - p.y:.1f}" for p in points.itertuples())
    (DATA / "circuits.json").write_text(json.dumps(profiles, indent=2) + "\n")


if __name__ == "__main__":
    main()
