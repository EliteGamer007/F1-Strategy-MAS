"""A small probability distribution for wetness. No future race RNG draws."""
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Band:
    samples: tuple  # (water level, probability), sorted by increasing wetness
    mean: float
    low: float
    high: float
    inter_distance: float

    @property
    def wet_chance(self):
        return sum(p for w, p in self.samples if w >= 0.55)


def band(samples):
    pairs = tuple(sorted(samples))
    def quantile(q):
        cumulative = 0.0
        for water, probability in pairs:
            cumulative += probability
            if cumulative >= q:
                return water
        return pairs[-1][0]

    return Band(pairs, sum(w * p for w, p in pairs), quantile(0.1), quantile(0.9),
                sum(abs(w - 0.35) * p for w, p in pairs))


@lru_cache(maxsize=512)
def outlook(level, steps):
    """Propagate the public radar target through a discretised uniform ±0.2 drift.

    Nine 0.05 bins with half mass on the two endpoints mirror the race's
    continuous uniform samples. Clipped branches combine at the water limits.
    """
    if steps < 1:
        return band(((level, 1.0),))
    previous = outlook(level, steps - 1)
    weights = {}
    for water, probability in previous.samples:
        for tick in range(-4, 5):
            w = round(min(1.0, max(0.15, water + tick / 20)), 4)
            weights[w] = weights.get(w, 0) + probability * (1 if abs(tick) == 4 else 2) / 16
    return band(weights.items())


def forecast(race, lap):
    if not race.raining or race.drizzle or lap <= race.lap:
        return race.rain_forecast(lap)
    target = round(race.rain_target, 1)
    distribution = outlook(target, lap - race.lap)
    if lap == race.lap + 1:
        return band((0.25 * race.rain + 0.75 * w, p) for w, p in distribution.samples)
    return distribution
