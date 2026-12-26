"""Build local geometry and pit reference values from MultiViewer circuit records."""
import argparse
import json
from pathlib import Path
import time
from urllib.request import urlopen

import numpy as np
import pandas as pd

from sim.model import DATA
from tools.import_sessions import LAYOUTS

KEYS = {
    "sakhir": 63,
    "jeddah": 149,
    "melbourne": 10,
    "suzuka": 46,
    "shanghai": 49,
    "miami": 151,
    "imola": 6,
    "monaco": 22,
    "montreal": 23,
    "barcelona": 15,
    "spielberg": 19,
    "silverstone": 2,
    "budapest": 4,
    "spa": 7,
    "zandvoort": 55,
    "monza": 39,
    "baku": 144,
    "singapore": 61,
    "austin": 9,
    "mexico": 65,
    "interlagos": 14,
    "vegas": 152,
    "lusail": 150,
    "yas": 70
}


def convert(record, circuit):
    assert record["circuitKey"] == KEYS[circuit]
    folder = DATA / "circuits"
    folder.mkdir(exist_ok=True)
    points = np.array([record["x"], record["y"]], dtype=float).T
    angle = np.deg2rad(record["rotation"])
    # Positive angle rotates the overhead map clockwise with +y pointing up.
    rotate = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    points = points @ rotate
    distance = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))] / 10
    assert 3000 < distance[-1] < 7500 and np.isfinite(points).all()
    corners = []
    for corner in record["corners"]:
        raw = corner["trackPosition"]
        xy = np.array([raw["x"], raw["y"]]) @ rotate
        d = distance[np.argmin(np.linalg.norm(points - xy, axis=1))]
        a = np.deg2rad(corner["angle"])
        label = xy + np.array([np.cos(a), np.sin(a)]) @ rotate * 460
        corners.append((corner["number"], d, *xy, *label))
    if circuit not in LAYOUTS and circuit != "silverstone":
        pd.DataFrame(dict(x=points[:, 0], y=points[:, 1], distance=distance)).to_csv(
            folder / f"{circuit}_track.csv", index=False, float_format="%.3f")
        pd.DataFrame(corners, columns=["number", "distance", "x", "y", "label_x", "label_y"]).to_csv(
            folder / f"{circuit}_corners.csv", index=False, float_format="%.3f")
    loss = {k: float(v) for k, v in record["pitLoss"].items() if k in ("normal", "sc", "vsc")}
    assert 0 < loss["sc"] < loss["normal"] and 0 < loss["vsc"] < loss["normal"]
    return dict(key=record["circuitKey"], layout=record["year"], **loss)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    args.cache.mkdir(exist_ok=True, parents=True)
    profiles = {}
    for circuit, key in KEYS.items():
        path = args.cache / f"circuit-{key}.json"
        if not path.exists() and args.download:
            time.sleep(1)
            with urlopen(f"https://api.multiviewer.app/api/v1/circuits/{key}/2024", timeout=25) as response:
                path.write_bytes(response.read())
        record = json.loads(path.read_text(encoding="utf-8-sig"))
        profiles[circuit] = convert(record, circuit)
        print(circuit, record["year"])
    (DATA / "pit_reference.json").write_text(json.dumps(profiles, indent=2) + "\n")


if __name__ == "__main__":
    main()
