"""Lap-time rules. Race calibration plus optional team and track assumptions."""
import json
from dataclasses import dataclass
from pathlib import Path

from sim.pitwall import WARMUP
from sim.circuits import circuit_info
from sim.forecast import Band

DATA = Path(__file__).resolve().parents[1] / "data"
TYRES = ("SOFT", "MEDIUM", "HARD")          # dry tyres
RAIN_TYRES = ("INTER", "WET")
ALL_TYRES = TYRES + RAIN_TYRES
WEAR_LEVELS = {"LOW": 0.75, "NORMAL": 1.0, "HIGH": 1.5}
PACE_SPREAD = 0.25         # real pace differences are quartered so the cars stay close enough to race each other
WORN_OUT_S_PER_LAP = 1.0  # extra time for every lap a tyre is used past its life


@dataclass(frozen=True)
class Tyre:
    offset: float  # seconds faster (-) or slower (+) than Medium
    wear: float    # seconds lost per lap of age
    life: int      # laps before the tyre is worn out (normal wear)


class LapModel:
    def __init__(self, path=DATA / "race_model.json", *, track_c=32, setup=None, circuit="silverstone"):
        self.track_c = track_c
        self.setup = setup
        self.heat = (track_c - 32) / 20 if setup else 0
        m = json.loads(Path(path).read_text())
        self.laps = m["race"]["laps"]
        self.base = m["base_lap_s"]["value"]
        self.fuel = m["fuel_s_per_lap"]["value"]
        self.tyres = {t: Tyre(m["tyres"][t]["offset_s"], m["tyres"][t]["wear_s_per_lap"], m["tyres"][t]["life_laps"]) for t in ALL_TYRES}
        self.dry_in_rain = m["rain"]["dry_tyre_s_at_full_rain"]
        self.wet_when_dry = m["rain"]["wet_tyre_s_when_dry"]
        self.wet_in_rain = m["rain"]["wet_tyre_s_at_full_rain"]
        self.pit_loss = m["pit_loss_s"]["value"]
        self.safety_car_pit_loss = m["safety_car"]["pit_loss_s"]
        self.vsc_pit_loss = circuit_info(circuit)["vsc"]
        self.safety_car_laps = m["safety_car"]["laps"]
        self.safety_car_factor = m["safety_car"]["lap_time_factor"]
        self.overtake_advantage = m["traffic"]["overtake_min_advantage_s"]
        self.traffic_window = m["traffic"]["within_s"]
        self.traffic_penalty = m["traffic"]["penalty_s"]
        self.noise = m["lap_noise_s"]["value"]
        self.driver_offsets = m["driver_pace_offset_s"]["value"]
        if circuit != "silverstone":
            profile = circuit_info(circuit)
            self.base, self.pit_loss, self.fuel = profile["pace"], profile["pit"], profile["fuel"]
            self.safety_car_pit_loss = profile["sc"]
            self.overtake_advantage, self.traffic_penalty = profile["passing"], profile["traffic"]
            for name, slope in profile["wear"].items():
                t = self.tyres[name]
                self.tyres[name] = Tyre(t.offset, slope, t.life)

    def rain_penalty(self, tyre, rain):
        """Seconds lost for the weather: rain 0 is dry, 1 is the heaviest rain."""
        if isinstance(rain, Band):
            # Integrate nonlinear intermediate losses over all paths, not just mean wetness.
            if tyre == "INTER":
                return 1.45 + 5.0 * rain.inter_distance
            rain = rain.mean
        if tyre == "INTER":
            return 1.45 + 5.0 * abs(rain - 0.35)
        if tyre == "WET":
            return self.wet_when_dry * (1 - rain) + self.wet_in_rain * rain
        return self.dry_in_rain * rain

    def warmup(self, tyre):
        if self.setup is None:
            return 0.0
        return WARMUP[tyre] * self.setup.warmup * max(0.35, 1 - self.heat * 0.65)

    def wear_factor(self, tyre):
        if self.setup is None:
            return 1.0
        sensitivity = {"SOFT": 0.36, "MEDIUM": 0.23, "HARD": 0.12}.get(tyre, 0.08)
        return self.setup.wear * (1 + self.heat * sensitivity)

    def lap_time(self, tyre, age, lap, wear=1.0, pace=0.0, rain=0.0):
        """Predicted time for lap number `lap` on a tyre that is `age` laps old (counting this lap)."""
        t = self.tyres[tyre]
        worn_laps = age * wear * self.wear_factor(tyre)
        past_life = max(0.0, worn_laps - t.life)
        return (self.base + pace + t.offset + t.wear * worn_laps + self.fuel * lap
                + (self.warmup(tyre) if age == 1 and lap > 1 else 0)
                + WORN_OUT_S_PER_LAP * past_life + self.rain_penalty(tyre, rain))

    def fastest_lap(self, lap, pace=0.0, rain=0.0, tyres=TYRES):
        """Lower bound for any lap: best of `tyres`, no wear. Used by the A* heuristic."""
        return self.base + pace + self.fuel * lap + min(self.tyres[t].offset + self.rain_penalty(t, rain) for t in tyres)

    def wear_pct(self, tyre, age, wear=1.0):
        return age * wear * self.wear_factor(tyre) / self.tyres[tyre].life
