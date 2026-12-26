"""Confirm frozen next-lap estimators on 2024 OpenF1 historical records.

Local use only. Refresh input data explicitly with --download. The browser
only reads the compact report. Unlabelled, pit, caution and incomplete laps
are excluded before the same contiguous-stint scoring as validate_events.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import time
from urllib.request import urlopen

import pandas as pd

from sim.model import DATA
from tools.validate_events import errors, priors, score

EVENTS = {"montreal-2024": 9531, "silverstone-2024": 9558, "monza-2024": 9590,
          "sakhir-2024": 9472, "barcelona-2024": 9539, "budapest-2024": 9566}

PROFILE_EVENTS = {"suzuka-2024": 9496, "baku-2024": 9598, "imola-2024": 9515,
                  "jeddah-2024": 9480, "spielberg-2024": 9550, "zandvoort-2024": 9582,
                  "singapore-2024": 9606, "austin-2024": 9617, "interlagos-2023": 9205, "interlagos-2024": 9636,
                  "vegas-2024": 9644, "lusail-2024": 9655}


def read(folder, kind, session, download):
    path = folder / f"{kind}-{session}.json"
    if not path.exists() and download:
        print("Fetching", session, kind, flush=True)
        time.sleep(1)
        with urlopen(f"https://api.openf1.org/v1/{kind}?session_key={session}", timeout=25) as response:
            payload = json.load(response)
        if not isinstance(payload, list) or not payload:
            raise ValueError("Missing public timing records")
        path.write_text(json.dumps(payload))
    return json.loads(path.read_text())


def import_event(folder, session, name, download):
    laps, stints, flags, weather = (read(folder, kind, session, download)
                                    for kind in ("laps", "stints", "race_control", "weather"))
    excluded = set()
    start = None
    for record in flags:
        lap = record.get("lap_number")
        if not lap:
            continue
        if record.get("flag") in ("YELLOW", "DOUBLE YELLOW", "RED"):
            excluded.update((lap - 1, lap, lap + 1))
        if "SAFETY CAR DEPLOYED" in record["message"] or "VSC DEPLOYED" in record["message"]:
            start = lap
        if ("SAFETY CAR IN THIS LAP" in record["message"] or "VIRTUAL SAFETY CAR ENDING" in record["message"]
                or "VSC ENDING" in record["message"] or "CHEQUERED FLAG" in record["message"]
                or record.get("flag") == "RED") and start:
            excluded.update(range(start - 1, lap + 2))
            start = None
    if start:
        # Some races finish under a safety car without an explicit end signal.
        excluded.update(range(start - 1, max(x["lap_number"] for x in laps) + 1))
    compounds = {}
    for s in stints:
        for lap in range(s["lap_start"], s["lap_end"] + 1):
            compounds[s["driver_number"], lap] = s
    outs = {(l["driver_number"], l["lap_number"]) for l in laps if l["is_pit_out_lap"]}
    result = []
    for row in laps:
        code, lap = row["driver_number"], row["lap_number"]
        s = compounds.get((code, lap))
        seconds = row["lap_duration"]
        if not s or not seconds or not s["compound"]:
            continue
        sectors = [row[f"duration_sector_{i}"] for i in (1, 2, 3)]
        accurate = all(sectors) and abs(sum(sectors) - seconds) < 0.1
        result.append(dict(driver=code, lap=lap, time=seconds, stint=s["stint_number"],
                           tyre=s["compound"].replace("INTERMEDIATE", "INTER"),
                           age=lap - s["lap_start"] + 1 + (s["tyre_age_at_start"] or 0),
                           inlap=(code, lap+1) in outs, outlap=(code, lap) in outs,
                           green=lap not in excluded, accurate=accurate,
                           start_s=datetime.fromisoformat(row["date_start"]).timestamp()
                           if row.get("date_start") else None))
    frame = pd.DataFrame(result)
    assert len(frame) > 500 and not frame.duplicated(["driver", "lap"]).any()
    (DATA / "history").mkdir(exist_ok=True)
    frame.to_csv(DATA / "history" / f"{name}.csv", index=False)
    return {"session": session, "weather_samples": len(weather),
            "track_c": [min(x["track_temperature"] for x in weather), max(x["track_temperature"] for x in weather)]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if args.cache:
        args.cache.mkdir(exist_ok=True, parents=True)
        meta = {name: import_event(args.cache, key, name, args.download) for name, key in {**EVENTS, **PROFILE_EVENTS}.items()}
        (DATA / "holdout_sources.json").write_text(json.dumps(meta, indent=2) + "\n")
    prior = priors()
    cases = {key: list(errors(key, prior)) for key in EVENTS}
    combined = [row for group in cases.values() for row in group]
    report = {"events": {key: score(values) for key, values in cases.items()}, "all": score(combined),
              "wet": score([row for row in combined if row["surface"] == "wet"]),
              "dry": score([row for row in combined if row["surface"] == "dry"])}
    (DATA / "confirmation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    main()
