"""The race environment (a Mesa model): cars moving around the chosen circuit, pit stops, crashes, the safety car, and the 12 agents."""
import json
import math
from random import Random
from dataclasses import dataclass, field

import mesa

from sim.driver import DriverAgent, tyre_word
from sim.messages import EVERYONE, MessageBoard
from sim.model import ALL_TYRES, DATA, PACE_SPREAD, WEAR_LEVELS, LapModel
from sim.pitwall import BASE_SERVICE, PROFILES
from sim.search import PitState, plan_stops
from sim.strategist import StrategistAgent
from sim.track import Track
from sim.forecast import forecast

GRIDS = ("normal", "reverse", "shuffle")
SCENARIOS = ("standard", "incidents", "mixed", "shower", "vsc")
DT = 0.2                  # simulated seconds per step
GRID_GAP_M = 8.0
FOLLOW_GAP_M = 8.0        # closest a car can follow another when it cannot pass
SAFETY_CAR_GAP_M = 40.0   # cars line up this far apart behind the safety car
BOX_RESET_S = 3.0         # the crew needs this long to get ready for the second car in the same box
FIRST_LAP_EXTRA_S = 3.0   # standing start
CHECKPOINT_M = 100.0      # timing points used for the gaps
YELLOW_ZONE_M = 400.0
PLAN_HIGHLIGHT_S = 30.0   # how long a car is highlighted after its plan changed
RAIN_CHANGE_PER_S = 0.012 # how quickly the track gets wetter or drier (rain level 0 dry .. 1 heaviest)
RAIN_DRIFT = 0.2          # each lap the rain may get this much heavier or lighter (random)
SLIPSTREAM = 1.15         # speed boost while completing an overtake on a straight
OVERTAKE_ROOM_M = 150.0   # an attack needs at least this much straight left
DEFEND_COST_S = 0.3       # lap time lost by a driver who defends


@dataclass
class Car:
    code: str
    name: str
    team: str
    color: str
    pace: float               # seconds per lap compared with the average car (hidden from rivals)
    wear: float                # tyre wear multiplier (hidden from rivals)
    tyre: str
    dist: float                # metres from the start line, over the whole race
    used: set = field(default_factory=set)
    stock: dict = field(default_factory=dict)
    pit_log: list = field(default_factory=list)
    traffic_loss: float = 0.0
    age: int = 0               # laps done on the current tyres
    stops: int = 0
    laps_done: int = 0
    state: str = "RUNNING"     # RUNNING, PIT, OUT or FINISHED
    in_pit: bool = False
    pit_tyre: str | None = None
    pit_speed: float = 0.0
    stop_left: float = 0.0
    stopped_in_box: bool = False
    lap_target: float = 0.0
    lap_start: float = 0.0
    lap_clean: bool = True
    last_lap: float | None = None
    finish_time: float | None = None
    stuck_s: float = 0.0
    passing: dict | None = None  # overtake being completed: {'rival': code, 'corner': n}
    crash_at: float | None = None
    plan_changed_at: float = -1e9
    history: list = field(default_factory=list)   # public lap times (the timing screen)
    checkpoints: dict = field(default_factory=dict)


class Race(mesa.Model):
    def __init__(self, seed=42, *, scenario="standard", track_c=32, profiles=None, circuit="silverstone",
                 grid="normal", starters=None):
        if scenario not in SCENARIOS:
            raise ValueError("Unknown race scenario")
        self.scenario_name = scenario
        self.schedule = {4: scenario, 11: "dry"} if scenario in ("mixed", "shower") else {}
        if scenario == "vsc":
            self.schedule[4] = scenario
        super().__init__(rng=seed)
        self.seed = seed
        if type(track_c) is not int or not 15 <= track_c <= 55:
            raise ValueError("Track temperature must be 15 to 55 degrees C")
        self.circuit = circuit
        self.track_c = track_c
        self.model = LapModel(circuit=circuit, track_c=track_c, setup=PROFILES["standard"])
        self.weather_rng = Random(f"{seed}:weather")
        self.lap_noise = {}
        self.reference_model = LapModel(circuit=circuit, track_c=32, setup=PROFILES["standard"])
        self.track = Track(circuit)
        self.board = MessageBoard()
        self.total_laps = self.model.laps
        self.pit_entry_m = self.track.pit_entry
        self.box_turnaround_s = BASE_SERVICE + BOX_RESET_S
        self.clock = 0.0
        self.started = False
        self.over = False
        self.flag = "GREEN"          # GREEN, YELLOW, VSC, SAFETY_CAR or CHEQUERED
        self.yellow = None
        self.safety_car_until = 0
        self.safety_car_count = 0
        self.vsc_count = 0
        self.crash_marks = []
        self.box_free_at = {}
        self.first_checkpoint = {}
        self.pass_attempts = set()
        self.raining = False
        self.drizzle = False
        self.rain = 0.0
        self.rain_target = 0.0
        self.rain_label = "dry"
        self.rain_lap = 0

        teams = json.loads((DATA / "teams.json").read_text())
        self.profiles = {team["name"]: "standard" for team in teams}
        if profiles:
            if set(profiles) - self.profiles.keys() or not all(p in PROFILES for p in profiles.values()):
                raise ValueError("Unknown team or setup")
            self.profiles.update(profiles)
        self.team_models = {team: LapModel(circuit=circuit, track_c=track_c, setup=PROFILES[p]) for team, p in self.profiles.items()}
        drivers = [(team, d) for team in teams for d in team["drivers"]]
        mean_offset = sum(self.model.driver_offsets[d["code"]] for _, d in drivers) / len(drivers)
        if grid not in GRIDS:
            raise ValueError("Unknown grid")
        self.grid = grid
        drivers.sort(key=lambda td: td[1]["real_grid"], reverse=grid == "reverse")
        if grid == "shuffle":
            Random(f"{seed}:grid").shuffle(drivers)
        self.starters = {d["code"]: d["start_tyre"] for _, d in drivers}
        if starters:
            if set(starters) - self.starters.keys() or set(starters.values()) - {"SOFT", "MEDIUM", "HARD"}:
                raise ValueError("Choose a dry starting compound for a driver on the grid")
            self.starters.update(starters)
        self.cars = {}
        for team, d in drivers:
            start_tyre = self.starters[d["code"]]
            car = Car(d["code"], d["name"], team["name"], team["color"],
                      pace=PACE_SPREAD * (self.model.driver_offsets[d["code"]] - mean_offset),
                      wear=WEAR_LEVELS[d["wear_level"]], tyre=start_tyre,
                      dist=-GRID_GAP_M * (len(self.cars) + 1), used={start_tyre})
            setup = self.team_models[car.team].setup
            car.pace += setup.pace
            # Available after the starting set has been fitted.
            car.stock = dict(zip(ALL_TYRES, (1, 2, setup.hard_spares, 1, 2)))
            noise = Random(f"{seed}:lap:{car.code}")
            self.lap_noise[car.code] = [noise.gauss(0.0, self.model.noise) for _ in range(self.total_laps + 1)]
            car.lap_target = self.target_lap_time(car, 1)
            self.cars[car.code] = car
        self.drivers = {code: DriverAgent(self, car) for code, car in self.cars.items()}
        self.strategists = {team["name"]: StrategistAgent(self, team["name"], [self.cars[d["code"]] for d in team["drivers"]])
                            for team in teams}

        # Keep the original classroom demonstration as an explicit preset.
        if scenario == "incidents":
            ferraris = [car for car in self.cars.values() if car.team == "Ferrari"]
            self.random.shuffle(ferraris)
            for car, (low, high) in zip(ferraris, [(3, 6), (7, 10)]):
                car.crash_at = (self.random.randint(low, high) - 1 + self.random.uniform(0.15, 0.85)) * self.track.length

    # ------------------------------------------------------------------ helpers used by the agents
    @property
    def lap(self):
        leader = self.leader()
        return min(self.total_laps, leader.laps_done + 1) if leader else self.total_laps

    def leader(self):
        racing = [c for c in self.cars.values() if c.state in ("RUNNING", "PIT")]
        return max(racing, key=lambda c: c.dist, default=None)

    def stop_loss(self, lap, car=None):
        loss = self.model.pit_loss
        if lap < self.safety_car_until:
            if self.flag == "SAFETY_CAR":
                loss = self.model.safety_car_pit_loss
            elif self.flag == "VSC":
                loss = self.model.vsc_pit_loss
        return loss + (self.team_models[car.team].setup.service - BASE_SERVICE if car else 0)

    def reference_plan(self, car):
        """Neutral, 32 °C dry grid. No private car wear is given to the planner."""
        state = PitState(1, car.tyre, 1, frozenset(car.used), (1, 2, 1, 1, 2))
        return plan_stops(self.reference_model, state, self.total_laps, self.model.pit_loss).stops[0]

    def target_lap_time(self, car, lap):
        model = self.team_models[car.team]
        t = model.lap_time(car.tyre, car.age + 1, lap, car.wear, car.pace, self.rain)
        return t + self.lap_noise[car.code][lap] + car.traffic_loss + (FIRST_LAP_EXTRA_S if lap == 1 else 0.0)

    def racing_order(self):
        return sorted((c for c in self.cars.values() if c.state in ("RUNNING", "PIT")), key=lambda c: -c.dist)

    def car_ahead(self, car):
        order = self.racing_order()
        i = order.index(car) if car in order else 0
        return order[i - 1] if i > 0 else None

    def car_behind(self, car):
        order = self.racing_order()
        i = order.index(car) if car in order else len(order)
        return order[i + 1] if i + 1 < len(order) else None

    def gap_to_leader(self, car):
        """Seconds behind the first car to pass the same timing point."""
        if not car.checkpoints:
            return 0.0
        index = max(car.checkpoints)
        return car.checkpoints[index] - self.first_checkpoint[index]

    def gap_between(self, car, rival):
        """Positive when `car` is ahead of `rival`, in seconds."""
        if abs(car.dist - rival.dist) > self.track.length / 2:
            return None
        if not car.checkpoints or not rival.checkpoints:
            return None
        # Both timing histories are continuous. Use the last common timing line.
        point = min(next(reversed(car.checkpoints)), next(reversed(rival.checkpoints)))
        if point not in car.checkpoints or point not in rival.checkpoints:
            return None
        return rival.checkpoints[point] - car.checkpoints[point]

    def post(self, sender, text, **data):
        return self.board.post(self.lap, sender, EVERYONE, "EVENT", text, **data)

    def rain_trend(self):
        if self.rain_target > self.rain + 0.05:
            return "getting heavier"
        if self.rain_target < self.rain - 0.05:
            return "easing off"
        return "steady"

    def planning_weather(self, lap):
        return forecast(self, lap)

    def rain_forecast(self, lap):
        """Public radar estimate, renewed each lap. No access to future drift draws."""
        if lap <= self.lap:
            return self.rain
        intensity = 0.35 if self.drizzle else round(self.rain_target, 1)
        # Estimate average water over the next lap. After that hold today's radar estimate.
        if lap == self.lap + 1:
            return 0.25 * self.rain + 0.75 * intensity
        return intensity

    # ------------------------------------------------------------------ race control
    def start(self):
        self.started = True
        self.post("Race control", "Lights out! The race has started.")

    def crash(self, code, manual):
        car = self.cars[code]
        if car.state in ("OUT", "FINISHED"):
            return f"{car.name} is not racing."
        car.state, car.in_pit, car.pit_tyre, car.crash_at = "OUT", False, None, None
        corner = self.track.nearest_corner(car.dist)
        x, y = self.track.xy(car.dist)
        self.crash_marks.append({"code": code, "x": x, "y": y})
        self.post("Race control", f"{car.name} has crashed near Turn {corner} and is out of the race.")
        self.drivers[code].crashed(corner)
        if self.flag == "CHEQUERED":
            return f"{car.name} crashed after the finish flag."
        if manual or len(self.crash_marks) >= 2:
            self.deploy_safety_car()
            return f"{car.name} crashed. " + ("Safety car deployed." if self.flag == "SAFETY_CAR" else "No cars are left racing.")
        if self.flag in ("VSC", "SAFETY_CAR"):
            return f"{car.name} crashed under caution."
        self.cancel_passes()
        self.flag = "YELLOW"
        self.yellow = {"at": car.dist % self.track.length, "until": self.clock + self.model.base}
        self.post("Race control", f"Yellow flag near Turn {corner}: drivers must slow down there.")
        return f"{car.name} crashed. Yellow flag near Turn {corner}."

    def start_rain(self, *, drizzle=False, mixed=False):
        if self.raining:
            return "It is already raining."
        leader = self.leader()
        self.raining = True
        self.drizzle = drizzle
        self.rain_target = 0.35 if drizzle else 0.4 if mixed else self.weather_rng.uniform(0.6, 1.0)
        self.rain_lap = leader.laps_done if leader else 0
        if drizzle:
            self.post("Race control", "Steady drizzle. Expect damp conditions.", rain="starting")
            return "Steady drizzle started. Track wetness will settle at 35%."
        if mixed:
            self.post("Race control", "Changing shower. Radar starts at 40% wetness and may drift.", rain="starting")
            return "Changing shower started. Compare the probability range with the single path in View plan."
        self.post("Race control", "It has started to rain.", rain="starting")
        return "Rain started. How hard it rains is random and can change every lap."

    def stop_rain(self):
        if not self.raining:
            return "It is not raining."
        self.raining, self.drizzle, self.rain_target = False, False, 0.0
        self.post("Race control", "The rain has stopped. The track will dry over the next lap or so.", rain="stopping")
        return "Rain stopped. The track will dry gradually."

    def update_rain(self):
        leader = self.leader()
        if self.raining and not self.drizzle and leader and leader.laps_done > self.rain_lap:
            self.rain_lap = leader.laps_done
            self.rain_target = min(1.0, max(0.15, self.rain_target + self.weather_rng.uniform(-RAIN_DRIFT, RAIN_DRIFT)))
        previous = self.rain
        step = RAIN_CHANGE_PER_S * DT
        self.rain = min(self.rain_target, self.rain + step) if self.rain < self.rain_target else max(self.rain_target, self.rain - step)
        if previous != self.rain:
            for car in self.cars.values():
                if car.state in ("RUNNING", "PIT"):
                    car.lap_target += (self.model.rain_penalty(car.tyre, self.rain)
                                       - self.model.rain_penalty(car.tyre, previous))
        label = "dry" if self.rain < 0.05 else "light" if self.rain < 0.4 else "medium" if self.rain < 0.7 else "heavy"
        if label == self.rain_label:
            return
        self.rain_label = label
        self.post("Race control", "The track is dry again." if label == "dry" else f"The rain is now {label} and {self.rain_trend()}.", rain=label)

    def cancel_passes(self):
        for car in self.cars.values():
            if car.passing:
                rival = self.cars[car.passing["rival"]]
                self.post("Timing screen", f"{rival.name} holds on as {car.name} ends the attack under caution.")
                car.passing = None

    def deploy_vsc(self):
        if not self.started or self.over or self.flag != "GREEN":
            return "Virtual safety car requires a green race."
        self.cancel_passes()
        self.vsc_count += 1
        self.flag = "VSC"
        self.safety_car_until = self.lap + 2
        self.post("Race control", "Virtual safety car. Hold the gaps, no overtaking.", safety_car=True, virtual=True)
        return "Virtual safety car deployed."

    def deploy_safety_car(self):
        leader = self.leader()
        if leader is None:
            return  # nobody left on track
        self.yellow = None
        self.cancel_passes()
        self.safety_car_count += 1
        self.safety_car_until = leader.laps_done + 1 + self.model.safety_car_laps
        if self.flag != "SAFETY_CAR":
            self.flag = "SAFETY_CAR"
            self.post("Race control", "Safety car is out: everyone slows down and follows in a line. No overtaking.", safety_car=True)

    def race_control(self):
        self.update_rain()
        for car in self.cars.values():
            if car.crash_at is not None and car.state == "RUNNING" and car.dist >= car.crash_at:
                self.crash(car.code, manual=False)
            if self.flag != "GREEN" or self.rain > 0:
                car.lap_clean = False  # lap times under yellow, the safety car or rain say nothing about tyre wear
        if self.flag == "YELLOW" and self.clock > self.yellow["until"]:
            self.flag, self.yellow = "GREEN", None
            self.post("Race control", "Track clear: green flag, racing as normal.")
        leader = self.leader()
        if self.flag in ("SAFETY_CAR", "VSC") and leader and leader.laps_done >= self.safety_car_until - 1:
            self.flag = "GREEN"
            self.post("Race control", "Green flag. Racing starts again!", safety_car=False)
        if not any(c.state in ("RUNNING", "PIT") for c in self.cars.values()):
            self.over = True
            self.post("Race control", self.summary())

    def summary(self):
        winner = min((c for c in self.cars.values() if c.finish_time is not None), key=lambda c: (-c.laps_done, c.finish_time), default=None)
        changes = [item for item in self.board.feed if hasattr(item, "cause")]
        count = {cause: sum(1 for c in changes if c.cause == cause) for cause in ("driver", "rival", "incident", "weather", "team", "laps")}
        return (f"Race over. {winner.name if winner else 'Nobody'} wins! The strategists changed a plan {len(changes)} times: "
                f"{count['driver']} after a driver's message, {count['rival']} because of a rival team, "
                f"{count['incident']} because of the safety car, {count['weather']} because of rain, "
                f"{count['team']} to avoid waiting in the pit box, and {count['laps']} from new lap times.")

    # ------------------------------------------------------------------ physics
    def step(self):
        if not self.started or self.over:
            return
        if self.schedule:
            event = self.schedule.pop(self.lap, None)
            if event == "vsc":
                self.deploy_vsc()
            elif event in ("mixed", "shower"):
                self.start_rain(mixed=event == "mixed")
            elif event == "dry":
                self.stop_rain()
        self.clock += DT
        self.race_control()
        before = {code: car.dist for code, car in self.cars.items()}
        for car in self.cars.values():
            if car.state in ("RUNNING", "PIT"):
                self.move(car)
        self.keep_order(before)
        # Following-distance corrections can pull a car back behind the line.
        # Only count final positions, in crossing order within this tick.
        crossings = []
        for code, car in self.cars.items():
            line = (car.laps_done + 1) * self.track.length
            if before[code] < line <= car.dist:
                crossing = self.clock - DT * (car.dist - line) / (car.dist - before[code])
                crossings.append((crossing, code))
        for crossing, code in sorted(crossings):
            self.complete_lap(self.cars[code], crossing)
        for car in self.cars.values():
            self.record_checkpoints(car, before[car.code])
        self.agents_by_type[DriverAgent].do("step")
        self.agents_by_type[StrategistAgent].do("step")

    def speed(self, car):
        if car.in_pit:
            return car.pit_speed
        d = car.dist % self.track.length
        speed = self.track.lap_integral / car.lap_target * self.track.speed_weight_at(d)
        if self.flag == "VSC":
            return self.track.lap_integral / (self.model.base * 1.3) * self.track.speed_weight_at(d)
        if self.flag == "SAFETY_CAR":
            ahead = self.car_ahead(car)
            catching_up = ahead is not None and not ahead.in_pit and ahead.dist - car.dist > SAFETY_CAR_GAP_M + 20
            return speed if catching_up else speed / self.model.safety_car_factor
        if self.yellow and abs((d - self.yellow["at"] + self.track.length / 2) % self.track.length - self.track.length / 2) < YELLOW_ZONE_M:
            return speed * 0.85
        return speed * SLIPSTREAM if car.passing else speed

    def passes(self, car, before, after, mark):
        L = self.track.length
        return math.floor((after - mark) / L) > math.floor((before - mark) / L)

    def move(self, car):
        if car.in_pit:
            car.lap_clean = False  # in-laps and out-laps include the stop, so they say nothing about tyre wear
        if car.stop_left > 0:
            car.stop_left -= DT
            if car.stop_left <= 0:
                self.change_tyres(car)
            return
        before = car.dist
        after = before + self.speed(car) * DT
        if not car.in_pit and car.pit_tyre and self.passes(car, before, after, self.track.pit_entry):
            car.in_pit, car.state, car.lap_clean = True, "PIT", False
            lap_time = car.lap_target * (self.model.safety_car_factor if self.flag == "SAFETY_CAR" else 1.0)
            if self.flag == "VSC":
                lap_time = self.model.base * 1.3
            normal = self.track.segment_time(self.track.pit_entry, self.track.pit_length, lap_time)
            car.pit_speed = self.track.pit_length / (normal + self.stop_loss(car.laps_done + 1) - BASE_SERVICE)
            self.post("Timing screen", f"{car.name} came into the pit lane for new tyres.", pit_entry=car.code)
        elif car.in_pit and not car.stopped_in_box and self.passes(car, before, after, self.track.pit_box):
            after = math.floor((after - self.track.pit_box) / self.track.length) * self.track.length + self.track.pit_box
            wait = max(0.0, self.box_free_at.get(car.team, 0.0) - self.clock)
            service = self.team_models[car.team].setup.service
            car.stop_left = wait + service
            car.pit_log.append({"lap": car.laps_done, "tyre": car.pit_tyre, "wait": wait, "service": service})
            car.stopped_in_box = True
            self.box_free_at[car.team] = self.clock + car.stop_left + BOX_RESET_S
        elif car.in_pit and car.stopped_in_box and self.passes(car, before, after, self.track.pit_exit):
            car.in_pit, car.state, car.stopped_in_box = False, "RUNNING", False
            # Price dirty air only when the car actually rejoins close behind traffic.
            ahead = self.car_ahead(car)
            if ahead and not ahead.in_pit and self.flag == "GREEN":
                separation = (ahead.dist - after) / max(self.speed(car), 1)
                if 0 <= separation <= self.model.traffic_window:
                    car.traffic_loss = self.model.traffic_penalty
                    car.lap_target += car.traffic_loss
                    self.post("Timing screen", f"{car.name} rejoins behind {ahead.code} in dirty air.")
        car.dist = after

    def change_tyres(self, car):
        old = car.tyre
        if car.stock.get(car.pit_tyre, 0) <= 0:
            raise ValueError("Strategist requested unavailable tyres")
        car.stock[car.pit_tyre] -= 1
        car.tyre, car.age, car.pit_tyre = car.pit_tyre, 0, None
        car.used.add(car.tyre)
        car.stops += 1
        car.lap_target = self.target_lap_time(car, car.laps_done + 1)
        self.post("Timing screen", f"{car.name} changed from {tyre_word(old)} to {tyre_word(car.tyre)} tyres.")

    def complete_lap(self, car, crossing):
        lap_time = crossing - car.lap_start
        car.laps_done += 1
        car.traffic_loss = 0.0
        car.age += 1
        car.history.append({"lap": car.laps_done, "time": lap_time, "tyre": car.tyre, "age": car.age,
                            "stops": car.stops, "clean": car.lap_clean and car.laps_done > 1})
        car.last_lap, car.lap_start, car.lap_clean = lap_time, crossing, True
        if car.laps_done >= self.total_laps and self.flag != "CHEQUERED":
            self.flag, self.yellow = "CHEQUERED", None
            self.post("Race control", "Chequered flag! Final classification follows.")
        if self.flag == "CHEQUERED":
            car.state, car.in_pit, car.finish_time = "FINISHED", False, crossing
        else:
            car.lap_target = self.target_lap_time(car, car.laps_done + 1)

    def keep_order(self, before):
        """No passing through each other: a car stays behind unless it overtakes on a long straight."""
        on_track = sorted((c for c in self.cars.values() if c.state == "RUNNING" and c.stop_left <= 0), key=lambda c: -c.dist)
        safety_car = self.flag == "SAFETY_CAR"
        gap_needed = SAFETY_CAR_GAP_M if safety_car else FOLLOW_GAP_M
        for ahead, car in zip(on_track, on_track[1:]):
            gap = ahead.dist - car.dist
            if car.passing and car.passing["rival"] == ahead.code:
                continue  # the overtake is under way
            if gap >= gap_needed:
                if gap > 3 * FOLLOW_GAP_M:
                    car.stuck_s = 0.0
                continue
            if self.flag == "GREEN" and self.attack(car, ahead):
                continue
            car.dist = max(before[car.code], ahead.dist - gap_needed)
            car.stuck_s += DT
            car.lap_clean = False
        self.finish_overtakes()

    def attack(self, car, ahead):
        """The drivers decide: the car behind chooses whether to attack, the car ahead whether to defend."""
        # Key by half-lap bucket so the same pair can battle again each lap.
        key = (car.code, ahead.code, int(car.dist / (self.track.length / 2)))
        if car.passing or key in self.pass_attempts or self.track.straight_left(car.dist) < OVERTAKE_ROOM_M:
            return False
        corner = self.track.corner_after_straight(car.dist)
        if not self.drivers[car.code].wants_to_attack(ahead, corner):
            return False
        self.pass_attempts.add(key)
        defends = self.drivers[ahead.code].defends_against(car, corner)
        car.lap_clean = ahead.lap_clean = False
        attacker_wear = self.team_models[car.team].wear_pct(car.tyre, car.age, car.wear)
        defender_wear = self.team_models[ahead.team].wear_pct(ahead.tyre, ahead.age, ahead.wear)
        chance = 0.5 + 0.4 * min(1.0, ahead.lap_target - car.lap_target) + 0.3 * (defender_wear - attacker_wear)
        if defends:
            ahead.lap_target += DEFEND_COST_S
            chance -= 0.2
        if car.team == ahead.team or Random(f"{self.seed}:attack:{key}").random() < min(0.9, max(0.05, chance)):
            car.passing = {"rival": ahead.code, "corner": corner}
            return True
        if defends:
            self.post("Timing screen", f"{ahead.name} defends and keeps {car.name} behind into Turn {corner}.")
        else:
            self.post("Timing screen", f"{car.name} could not get past {ahead.name} into Turn {corner}.")
        return False

    def finish_overtakes(self):
        for car in self.cars.values():
            if not car.passing:
                continue
            rival = self.cars[car.passing["rival"]]
            corner = car.passing["corner"]
            if car.dist > rival.dist + FOLLOW_GAP_M:
                car.stuck_s = 0.0
                self.post("Timing screen", f"{car.name} overtakes {rival.name} into Turn {corner}.")
            elif car.state == "RUNNING" and rival.state == "RUNNING" and self.track.straight_at(car.dist) is not None:
                continue
            else:
                self.post("Timing screen", f"{rival.name} holds on and keeps {car.name} behind at Turn {corner}.")
            car.passing = None

    def record_checkpoints(self, car, before):
        for index in range(math.floor(before / CHECKPOINT_M) + 1, math.floor(car.dist / CHECKPOINT_M) + 1):
            car.checkpoints[index] = self.clock
            self.first_checkpoint.setdefault(index, self.clock)

    # ------------------------------------------------------------------ what the screen shows
    def standings(self):
        def key(car):
            if car.state == "OUT":
                return (1, -car.dist)
            return (0, -car.laps_done, car.finish_time if car.state == "FINISHED" else -car.dist)
        order = sorted(self.cars.values(), key=key)
        leader = order[0]
        rows = []
        for position, car in enumerate(order, start=1):
            x, y = self.track.pit_xy(car.dist) if car.in_pit else self.track.xy(car.dist)
            if car.state == "OUT":
                gap = "Out"
            elif position == 1:
                gap = "Leader"
            elif leader.laps_done - car.laps_done >= 1 and (car.state == "FINISHED" or leader.dist - car.dist > self.track.length):
                laps = leader.laps_done - car.laps_done
                gap = f"+{laps} lap" + ("s" if laps > 1 else "")
            elif car.state == "FINISHED":
                gap = f"+{car.finish_time - leader.finish_time:.1f}s"
            else:
                gap = f"+{self.gap_to_leader(car):.1f}s"
            strategist_plan = self.strategists[car.team].plan[car.code]
            rows.append({
                "position": position, "code": car.code, "name": car.name, "team": car.team, "color": car.color,
                "x": round(x, 1), "y": round(y, 1), "state": car.state, "in_pit": car.in_pit,
                "tyre": car.tyre, "tyre_age": car.age, "stops": car.stops, "gap": gap,
                "last_lap": round(car.last_lap, 2) if car.last_lap else None,
                "plan": None if car.state in ("OUT", "FINISHED") else
                        ("No more stops" if strategist_plan is None else f"Lap {strategist_plan[0]}: {tyre_word(strategist_plan[1])}"),
                "plan_changed": self.clock - car.plan_changed_at < PLAN_HIGHLIGHT_S,
            })
        return rows

    def safety_car_xy(self):
        leader = self.leader()
        if self.flag != "SAFETY_CAR" or leader is None:
            return None
        return self.track.xy(leader.dist + 150.0)
