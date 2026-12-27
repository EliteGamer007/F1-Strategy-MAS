"""Check projected versus observed order across real green-flag pit cycles.

At the aligned end of lap N, a trailing rival is G seconds behind. Price a
stop on N+1 plus an out-lap. Test against the timing line after N+2, not a
GPS pit-exit point. Eligibility uses the stop that took place. Forecast
features freeze once both cars finish lap N, partway through the leader's
in-lap and before its pit stop. No counterfactual race outcomes.
"""
import json
import math
from statistics import mean, median

from sim.model import DATA, TYRES
from sim.pace import project
from tools.confirm_pace import EVENTS
from tools.validate_events import load, priors

LOSS = 21.0  # shared prior, never fit to the evaluation races


def predict(ours, theirs, gap, loss, our_trend, their_trend):
    lap = ours[-1][0] + 1
    if theirs[-1][0] + 1 != lap:
        raise ValueError("Compare the same completed lap")
    relative = project(theirs, their_trend, lap) - project(ours, our_trend, lap)
    return gap - loss + 2 * relative


def dry(row):
    return (row is not None and row.green and row.tyre in TYRES
            and math.isfinite(row.time) and math.isfinite(row.start_s))


def clean(row):
    return dry(row) and row.accurate and not row.inlap and not row.outlap


def history(index, code, lap):
    values = []
    latest = index.get((code, lap))
    for i in range(lap, max(1, lap - 10), -1):
        row = index.get((code, i))
        if not clean(row) or row.stint != latest.stint:
            break
        values.append((i, row.time))
    return values[::-1]


def replay(event, slopes):
    frame = load(event)
    index = {(r.driver, r.lap): r for r in frame.itertuples()}
    for entry in index.values():
        car, lap = entry.driver, entry.lap
        out = index.get((car, lap + 1))
        if not (dry(entry) and entry.accurate and entry.inlap and not entry.outlap
                and dry(out) and out.accurate and out.outlap and not out.inlap):
            continue
        us = history(index, car, lap - 1)
        if len(us) < 3:
            continue
        last = index[car, lap - 1]
        for rival in frame.driver.unique():
            other = history(index, rival, lap - 1)
            if car == rival or len(other) < 3:
                continue
            prev = index[rival, lap - 1]
            gap = (prev.start_s + prev.time) - (last.start_s + last.time)
            if not 0 < gap <= 40:
                continue
            margin = predict(us, other, gap, LOSS, slopes.get(last.tyre, 0), slopes.get(prev.tyre, 0))
            # Only score actual clean stay-outs. Do not use future times as inputs.
            a, b = index.get((rival, lap)), index.get((rival, lap + 1))
            if not (clean(a) and clean(b) and prev.stint == a.stint == b.stint):
                continue
            observed = (b.start_s + b.time) - (out.start_s + out.time)
            yield dict(event=event, car=int(car), lap=int(lap), rival=int(rival),
                       gap=gap, static=gap - LOSS, last=gap - LOSS + 2 * (prev.time - last.time),
                       forecast=margin, actual=observed)


def metrics(rows):
    result = {"pairs": len(rows), "stops": len({(x["event"], x["car"], x["lap"]) for x in rows})}
    if not rows:
        return result
    for field, key in (("forecast", "correct"), ("static", "baseline"), ("last", "persistence")):
        errors = [abs(row[field] - row["actual"]) for row in rows]
        result[key] = sum((x[field] > 0) == (x["actual"] > 0) for x in rows)
        result[field + "_mae"] = round(mean(errors), 3)
        result[field + "_median"] = round(median(errors), 3)
    return result


def evaluate():
    slopes = priors()
    groups = {key: list(replay(key, slopes)) for key in EVENTS}
    rows = [x for group in groups.values() for x in group]
    return {"events": {k: metrics(v) for k, v in groups.items()}, "all": metrics(rows),
            "near": metrics([x for x in rows if abs(x["static"]) <= 5]),
            "loss": LOSS, "records": [{k: round(v, 3) if isinstance(v, float) else v for k, v in x.items()}
                                      for x in rows]}


if __name__ == "__main__":
    report = evaluate()
    (DATA / "rejoin_validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print({k: v for k, v in report.items() if k != "records"})
