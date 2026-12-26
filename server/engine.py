"""Runs the race in real time and handles commands from the terminal and the page's buttons."""
import asyncio
import json
import queue
from functools import lru_cache
from pathlib import Path

from sim.driver import tyre_word
from sim.messages import DecisionChange, to_json
from sim.race import DT, GRIDS, SCENARIOS, Race
from sim.pitwall import PROFILES
from sim.circuits import circuits
from sim.forecast import Band, band
from sim.strategist import describe

REAL_TIME_SCALE = 8   # at speed x1, 8 race seconds pass every real second (a lap takes about 12 s)
TICK_S = 0.1
SPEEDS = ("0.5", "1", "2", "4")

HELP = """Commands:
  start             start the race
  pause / resume    freeze or continue the race
  speed 0.5|1|2|4   race speed (same as the buttons on the page)
  crash <driver>    crash a car out of the race: the safety car comes out
  rain start|mixed|damp|stop   variable shower, steady drizzle or drying track
  status            running order, tyres, gaps and each car's next tyre stop
  plan <driver>     the strategist's plan for that car, and how A* and UCS found it
  why <driver>      why that car's plan last changed
  vsc               deploy a two-lap virtual safety car
  restart [seed] [standard|incidents|mixed|shower|vsc] [15-55] [McLaren Ferrari RedBull Mercedes] [circuit] [normal|reverse|shuffle] [default|8 tyres SMH by code]
                    optional setups: standard, protect, attack, cold, slow, scrubbed
  help              this list
  quit              close the app"""


@lru_cache(maxsize=1)
def recorded_studies():
    """Small read-only comparison for the browser. No simulation in the live update loop."""
    path = Path(__file__).resolve().parents[1] / "docs" / "pitwall-results.json"
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [
        {"seed": run["seed"], "case": run["case"],
         "results": {code: {"position": car["position"], "fitted": car["fitted"]}
                     for code, car in run["results"].items()}}
        for run in rows
    ]


@lru_cache(maxsize=1)
def laboratory():
    data = Path(__file__).resolve().parents[1] / "data"
    result = {}
    for key in ("confirmation", "pace_validation", "circuit_trials", "rejoin_validation", "team_trials"):
        path = data / f"{key}.json"
        if path.exists():
            result[key] = json.loads(path.read_text())
    if "team_trials" in result:
        result["team_trials"].pop("records", None)
    if "rejoin_validation" in result:
        result["rejoin_validation"].pop("records", None)
    if "circuit_trials" in result:
        for trial in result["circuit_trials"]:
            trial.pop("changes", None)
            for car in trial["results"].values():
                car.pop("time", None)
                car.pop("laps", None)
    return result


class Engine:
    def __init__(self, seed=42):
        self.clients = set()            # one asyncio queue per open page
        self.console = queue.Queue()    # messages for the terminal (read from another thread)
        self.loop = None
        self.restart(seed)

    def restart(self, seed, scenario="standard", track_c=32, profiles=None, circuit="silverstone",
                grid="normal", starters=None):
        self.seed = seed
        self.race = Race(seed, scenario=scenario, track_c=track_c, profiles=profiles, circuit=circuit,
                         grid=grid, starters=starters)
        self.running = False
        self.speed = 1
        self.sent = 0
        for client in self.clients:
            client.put_nowait(self.hello())

    # ------------------------------------------------------------------ real-time loop and updates
    async def run(self):
        while True:
            await asyncio.sleep(TICK_S)
            if self.running:
                for _ in range(round(TICK_S * REAL_TIME_SCALE * self.speed / DT)):
                    self.race.step()
                    if self.race.over:
                        self.running = False
                        break
            self.publish()

    def publish(self):
        new = self.race.board.feed[self.sent:]
        self.sent = len(self.race.board.feed)
        for item in new:
            self.console.put(item)
        update = {"type": "update", "state": self.state(), "feed": [to_json(item) for item in new]}
        for client in self.clients:
            client.put_nowait(update)

    def hello(self):
        return {"type": "reset", "lab": laboratory(), "circuit_info": circuits(), "studies": recorded_studies(), "track": self.race.track.to_json(), "state": self.state(),
                "feed": [to_json(item) for item in self.race.board.feed[:self.sent]]}

    def state(self):
        race = self.race
        water = race.planning_weather(min(race.total_laps, race.lap + 1))
        if not isinstance(water, Band):
            water = band(((water, 1.0),))
        return {"circuit": race.circuit, "grid": race.grid, "starters": race.starters,
                "outlook": {"low": round(water.low * 100), "high": round(water.high * 100),
                            "mean": round(water.mean * 100), "heavy": round(water.wet_chance * 100)},
                "lap": race.lap, "total_laps": race.total_laps, "flag": race.flag, "started": race.started,
                "running": self.running, "over": race.over, "speed": self.speed, "seed": self.seed, "scenario": race.scenario_name,
                "rain": {"level": round(race.rain, 2), "label": race.rain_label, "trend": race.rain_trend()},
                "track_c": race.track_c, "profiles": race.profiles,
                "pitwall": {c.code: race.strategists[c.team].readout(c) for c in race.cars.values()},
                "cars": race.standings(), "crashes": race.crash_marks, "safety_car": race.safety_car_xy()}

    # ------------------------------------------------------------------ commands
    async def run_command(self, text):
        return self.command(text)

    def command(self, text):
        words = text.split()
        if not words:
            return ""
        name, args = words[0].lower(), words[1:]
        if name == "help":
            return HELP
        if name == "start":
            if self.race.started:
                return "The race has already started."
            self.race.start()
            self.running = True
            return "Lights out! The race has started."
        if name in ("pause", "resume"):
            if not self.race.started or self.race.over:
                return "The race is not running. Type 'start' or 'restart'."
            self.running = name == "resume"
            return "Race paused." if name == "pause" else "Race resumed."
        if name == "speed":
            value = args[0].lower().lstrip("x") if len(args) == 1 else ""
            if value not in SPEEDS:
                return "Usage: speed 0.5, speed 1, speed 2 or speed 4"
            self.speed = float(value)
            return f"Race speed is now x{value}."
        if name == "vsc":
            return self.race.deploy_vsc()
        if name == "restart":
            scenario = args[1].lower() if len(args) >= 2 else self.race.scenario_name
            seed = args[0] if args else str(self.seed)
            temp = args[2] if len(args) >= 3 else str(self.race.track_c)
            circuit = args[7] if len(args) >= 8 else self.race.circuit
            grid = args[8] if len(args) >= 9 else self.race.grid
            compound = {"S": "SOFT", "M": "MEDIUM", "H": "HARD"}
            codes = sorted(self.race.cars)
            tyres = args[9] if len(args) >= 10 else "".join(self.race.starters[k][0] for k in codes)
            if (len(args) not in (0, 1, 2, 3, 7, 8, 9, 10) or circuit not in circuits() or scenario not in SCENARIOS
                    or grid not in GRIDS
                    or (tyres != "default" and (len(tyres) != len(codes) or any(t not in compound for t in tyres)))
                    or not seed.isascii() or not seed.isdecimal() or len(seed) > 9
                    or not temp.isascii() or not temp.isdecimal() or len(temp) > 2 or not 15 <= int(temp) <= 55
                    or any(key not in PROFILES for key in args[3:7])):
                return "Usage: restart [seed 0-999999999] [standard|incidents|mixed|shower|vsc] [15-55 °C] [four team setups] [circuit] [normal|reverse|shuffle] [default|8 tyres SMH by code]"
            teams = ("McLaren", "Ferrari", "Red Bull", "Mercedes")
            profiles = dict(zip(teams, args[3:7])) if len(args) >= 7 else self.race.profiles
            starters = None if tyres == "default" else {code: compound[t] for code, t in zip(codes, tyres)}
            self.restart(int(seed), scenario, int(temp), profiles, circuit, grid, starters)
            return f"New race on the grid (seed {self.seed}). Press Start when ready."
        if name == "status":
            return self.status()
        if name == "rain":
            if len(args) != 1 or args[0].lower() not in ("start", "stop", "damp", "mixed"):
                return "Usage: rain start, rain mixed, rain damp or rain stop"
            if not self.race.started or self.race.over:
                return "The race is not running. Type 'start' first."
            if args[0].lower() == "stop":
                return self.race.stop_rain()
            return self.race.start_rain(drizzle=args[0].lower() == "damp", mixed=args[0].lower() == "mixed")
        if name in ("crash", "plan", "why"):
            car = self.find_car(args)
            if isinstance(car, str):
                return car
            return getattr(self, name)(car)
        return f"Unknown command '{name}'. Type 'help' to see the commands."

    def find_car(self, args):
        codes = ", ".join(self.race.cars)
        if len(args) != 1:
            return f"Name one driver, for example: plan NOR. Drivers: {codes}"
        word = args[0].lower()
        for car in self.race.cars.values():
            if word == car.code.lower() or (len(word) >= 3 and car.name.lower().startswith(word)):
                return car
        return f"No driver called '{args[0]}'. Drivers: {codes}"

    def crash(self, car):
        if not self.race.started or self.race.over:
            return "The race is not running. Type 'start' first."
        return self.race.crash(car.code, manual=True)

    def status(self):
        race = self.race
        lines = [f"Lap {race.lap}/{race.total_laps}  flag: {race.flag.replace('_', ' ').lower()}  weather: {race.rain_label}  speed: x{self.speed:g}",
                 f"{'Pos':<4}{'Driver':<12}{'Team':<10}{'Tyre':<19}{'Stops':<7}{'Gap':<10}Next tyre stop"]
        for row in race.standings():
            tyre = f"{tyre_word(row['tyre'])} ({row['tyre_age']} lap{'' if row['tyre_age'] == 1 else 's'})"
            where = " IN PIT" if row["in_pit"] else ""
            lines.append(f"{row['position']:<4}{row['name']:<12}{row['team']:<10}{tyre:<19}{row['stops']:<7}"
                         f"{row['gap']:<10}{row['plan'] or '-'}{where}")
        return "\n".join(lines)

    def plan(self, car):
        if car.state in ("OUT", "FINISHED"):
            return f"{car.name} is not racing."
        strategist = self.race.strategists[car.team]
        if car.in_pit:
            return f"{car.name} is in the pit lane. The crew has committed to this stop."
        try:
            astar = strategist.best_plan(car)
        except ValueError:
            return "No remaining legal pit window."
        view = strategist.readout(car)
        margin = "Pit entry is closed for this lap."
        if view["loss"] is not None:
            try:
                box = strategist.best_plan(car, first="box")
            except ValueError:
                margin = "No available compound for a legal stop this lap."
            else:
                try:
                    hold = strategist.best_plan(car, first="hold")
                except ValueError:
                    margin = "Box this lap to meet the compound rule."
                else:
                    delta = box.cost + view["queue"] - hold.cost
                    margin = (f"Box now on {tyre_word(box.stops[0][1])} vs stay out this lap, then optimise both to the finish. "
                              f"Box now is {abs(delta):.2f} s {'slower' if delta > 0 else 'faster'} including estimated queue.")
        if self.race.raining or self.race.rain > 0:
            cases = []
            for label, shift in (("Drier", -0.15), ("Wetter", 0.15)):
                def forecast(lap):
                    return min(1.0, max(0.0, self.race.rain_forecast(lap) + shift))
                option = strategist.best_plan(car, forecast=forecast)
                cases.append(f"{label} by 15 points → {describe(option.stops[0] if option.stops else None)}")
            single = strategist.best_plan(car, forecast=self.race.rain_forecast)
            margin += f"\nSingle path · {describe(single.stops[0] if single.stops else None)}."
            forecast_view = self.state()["outlook"]
            margin += (f"\nNext-lap wetness forecast {forecast_view['mean']}%, "
                       f"10th–90th percentile {forecast_view['low']}–{forecast_view['high']}%.")
            margin += "\nWetness sensitivity · " + " · ".join(cases)
        ucs = strategist.best_plan(car, use_heuristic=False)
        stops = " then ".join(describe(stop) for stop in astar.stops) or describe(None)
        minutes, seconds = divmod(astar.cost, 60)
        beliefs = "; ".join(f"{code}: " + ", ".join(f"{level.lower()} {p:.0%}" for level, p in belief.items())
                            for code, belief in sorted(strategist.belief.items())) or "not enough clean laps yet"
        return "\n".join([
            f"{car.name} ({car.team}) on lap {self.race.lap}: {tyre_word(car.tyre)} tyres, {car.age} laps old, {car.stops} stop(s) so far.",
            f"Current plan: {describe(strategist.plan[car.code])}.",
            margin,
            f"A* best plan before queue and duels: {stops}. Time after committed laps: {int(minutes)}:{seconds:04.1f}.",
            f"A* checked {astar.expanded} states in {astar.ms:.1f} ms. Uniform-cost search checked {ucs.expanded} states "
            f"in {ucs.ms:.1f} ms. Cost difference {abs(ucs.cost - astar.cost):.3f} s.",
            f"{car.team}'s Bayesian estimate of rival tyre wear: {beliefs}.",
        ])

    def why(self, car):
        changes = [i for i in self.race.board.feed if isinstance(i, DecisionChange) and i.driver == car.name]
        if not changes:
            return f"{car.name}'s plan has not changed yet."
        c = changes[-1]
        return "\n".join([f"Lap {c.lap}: the {c.team} strategist changed {c.driver}'s plan.",
                          f"  before:  {c.before}", f"  after:   {c.after}", f"  because: {c.because}", f"  how:     {c.detail}"])
