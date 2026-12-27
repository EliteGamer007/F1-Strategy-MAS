"""Strategist agent: plans tyre stops with A*, estimates rival tyre wear with Bayes' rule, decides close fights with minimax."""
import math

import mesa
import numpy as np

from sim.driver import tyre_word
from sim.model import ALL_TYRES, RAIN_TYRES, WEAR_LEVELS
from sim.pitwall import Rejoin, position_cost
from sim.pace import public_pace
from sim.search import PitState, bayes_update, minimax_duel, plan_stops

ROUTINE_GAIN_S = 1.0    # a plan change without a new message or event must save at least this much time
TRIGGERED_GAIN_S = 0.05
DUEL_GAP_S = 3.0        # a rival this close makes the stop timing a two-player game
SHARE_CONFIDENCE = 0.8  # tell our drivers once we are this sure a rival's tyres wear unusually
UNIFORM = {level: 1 / len(WEAR_LEVELS) for level in WEAR_LEVELS}


def describe(plan):
    return "no more tyre stops" if plan is None else f"change to {tyre_word(plan[1])} tyres at the end of lap {plan[0]}"


def wear_log_likelihood(model, laps, level):
    """Log-likelihood of a stint's lap times if the driver's tyre wear is `level`.

    Lap time = unknown constant (the driver's pace) + the model's tyre-wear and fuel effect + noise.
    The constant is fitted out with the mean residual, so only the lap-time trend over the stint counts.
    The noise is the race model's lap-to-lap noise (Gaussian).
    """
    residuals = np.array([lap["time"] - model.lap_time(lap["tyre"], lap["age"], lap["lap"], WEAR_LEVELS[level]) for lap in laps])
    return -float(np.sum((residuals - residuals.mean()) ** 2)) / (2 * model.noise ** 2)


class StrategistAgent(mesa.Agent):
    def __init__(self, model, team, cars):
        super().__init__(model)
        self.team = team
        self.pace_model = model.team_models[team]
        self.cars = cars
        self.name = f"{team} strategist"
        model.board.join(self.name, team)
        self.wear = {c.code: 1.0 for c in cars}             # own cars: NORMAL until a driver reports otherwise
        self.plan = {}                                      # next stop (lap, tyre) or None
        self.grid_plan = {}
        self.reference = {}
        self.planned_lap = {}                               # (code, stops) -> first planned stop lap of that stint
        self.called_in = {}                                 # code -> lap we told the driver to come in
        self.skipped_for_box = {}                           # code -> lap we chose not to stop on (teammate in the box)
        self.stops_seen = {c.code: 0 for c in cars}
        self.laps_seen = {c.code: 0 for c in cars}
        self.belief = {}                                    # rival code -> {wear level: probability}
        self.stint_prior = {}                               # rival code -> belief at the start of the current stint
        self.rival_stint = {}
        self.rival_laps_seen = {}
        self.shared = set()
        self.moves = {}                                     # code -> undercut / overcut waiting for its result
        self.announced = False
        for car in cars:
            self.set_plan(car, self.best_plan(car).stops)
            self.grid_plan[car.code] = self.plan[car.code]
            self.reference[car.code] = model.reference_plan(car)

    # ------------------------------------------------------------------ planning
    def forecast(self, lap):
        return self.model.planning_weather(lap)

    def locked(self, car):
        return car.in_pit or (car.dist >= 0 and car.dist % self.model.track.length >= self.model.pit_entry_m - 50)

    def start_state(self, car):
        """Laps that can no longer change: the current one, and the next if the pit entry is already behind us."""
        race = self.model
        committed = car.laps_done + 1
        if not car.in_pit and self.locked(car):
            committed += 1
        committed = min(committed, race.total_laps)
        return PitState(committed, car.tyre, car.age + committed - car.laps_done, frozenset(car.used),
                        tuple(car.stock[t] for t in ALL_TYRES))

    def rejoin(self, car, lap):
        """Project the next two exit windows using shared timing lines, assuming others stay out."""
        race = self.model
        ahead = lap - car.laps_done - 1
        if ahead not in (0, 1) or race.flag != "GREEN":
            return Rejoin()
        loss = race.stop_loss(lap, car)
        closest = Rejoin()
        for other in race.cars.values():
            if other is car or other.state != "RUNNING":
                continue
            gap = race.gap_between(car, other)
            if gap is None or gap <= 0:
                continue
            if ahead and car.history and other.history and car.history[-1]["clean"] and other.history[-1]["clean"]:
                ours, theirs = public_pace(car, self.pace_model), public_pace(other, race.model)
                if ours is not None and theirs is not None:
                    gap += theirs - ours
            separation = loss - gap
            if 0 <= separation <= race.model.traffic_window and (closest.gap is None or separation < closest.gap):
                closest = Rejoin(other.code, separation, race.model.traffic_penalty)
        return closest

    def best_plan(self, car, use_heuristic=True, *, first="auto", forecast=None):
        race = self.model
        start = self.start_state(car)
        traffic = {lap: self.rejoin(car, lap).penalty for lap in (start.lap, start.lap + 1)}
        return plan_stops(self.pace_model, start, race.total_laps, lambda lap: race.stop_loss(lap, car),
                          self.wear[car.code], car.pace, use_heuristic, forecast or self.forecast,
                          first=first, rejoin=traffic)

    def cost_keeping(self, car, stop):
        """Force this first stop (or stay out to the flag), then optimise the remaining stints."""
        try:
            return self.best_plan(car, first=stop).cost
        except ValueError:
            return math.inf

    def readout(self, car):
        race = self.model
        lap = car.laps_done + 1
        plan = self.plan[car.code]
        available = car.state == "RUNNING" and lap < race.total_laps and not self.locked(car)
        traffic = self.rejoin(car, lap) if available else Rejoin()
        wait = self.box_wait(car) if available else 0
        estimate = public_pace(car, self.pace_model)
        return {
            "pace": round(estimate, 2) if estimate is not None else None,
            "reference": self.reference[car.code], "grid": self.grid_plan[car.code],
            "stops": [(p["lap"], p["tyre"]) for p in car.pit_log[:car.stops]],
            "lap": min(lap, race.total_laps), "stock": dict(car.stock), "service": self.pace_model.setup.service,
            "wear": round(self.pace_model.wear_pct(car.tyre, car.age, self.wear[car.code]) * 100),
            "warmup": round(self.pace_model.warmup(plan[1]), 2) if plan and available else None,
            "loss": round(race.stop_loss(lap, car) + wait, 1) if available else None,
            "queue": round(wait, 1), "traffic": traffic.behind, "penalty": traffic.penalty,
            "forecast": round(race.rain_forecast(min(lap + 1, race.total_laps)) * 100),
        }

    def set_plan(self, car, stops):
        self.plan[car.code] = stops[0] if stops else None
        self.planned_lap.setdefault((car.code, car.stops), stops[0][0] if stops else None)

    def replan(self, car, because, cause, gain=TRIGGERED_GAIN_S):
        if car.state != "RUNNING" or self.model.flag == "CHEQUERED" or (car.pit_tyre and self.locked(car)):
            return
        try:
            best = self.best_plan(car)
        except ValueError:
            return
        new = best.stops[0] if best.stops else None
        old = self.plan[car.code]
        if new == old:
            return
        saving = self.cost_keeping(car, old) - best.cost
        if new and self.skipped_for_box.get(car.code) == new[0]:
            # Reopen an earlier queue decision only if the updated forecast pays for the wait.
            wait = self.box_wait(car)
            if wait and self.cost_keeping(car, (new[0] + 1, new[1])) <= best.cost + wait:
                return
            saving -= wait
        # Ignore marginal changes between two future stops during a shifting shower.
        if cause == "weather" and old and new and min(old[0], new[0]) > car.laps_done + 1:
            gain = max(gain, 1.0)
        if saving < gain:
            return
        reason = f"Forecast gain {saving:.2f} s." if math.isfinite(saving) else "Previous stop no longer available."
        detail = f"A* checked {best.expanded} states. {reason}"
        traffic = self.rejoin(car, car.laps_done + 1)
        if traffic.behind:
            detail += f" Rejoining behind {traffic.behind} costs an estimated {traffic.penalty:.1f} s."
        self.change_plan(car, new, because, cause, detail)

    def change_plan(self, car, new, because, cause, detail):
        race = self.model
        old = self.plan[car.code]
        move = self.moves.get(car.code)
        if move and car.stops == move["stops"] and move["intended"] != new:
            self.cancel_move(car, cause)
        if car.pit_tyre or self.called_in.get(car.code) == car.laps_done + 1:
            self.called_in.pop(car.code, None)
            car.pit_tyre = None
            if not new or new[0] > car.laps_done + 1:
                self.radio(car, "Cancel the stop. Stay out.", action="stay")
        self.plan[car.code] = new
        self.planned_lap.setdefault((car.code, car.stops), new[0] if new else None)
        race.board.record(race.lap, self.team, car.name, describe(old), describe(new), because, cause, detail)
        car.plan_changed_at = race.clock
        if new is None or new[0] > car.laps_done + 1:
            self.radio(car, f"Change of plan: {describe(new)}. {because}", action="plan")

    def radio(self, car, text, **data):
        self.model.board.post(self.model.lap, self.name, car.name, "INSTRUCTION", text, self.team, **data)

    # ------------------------------------------------------------------ each step
    def step(self):
        race = self.model
        if not self.announced:
            self.announced = True
            for car in self.cars:
                self.radio(car, f"Race plan: starting on {tyre_word(car.tyre)} tyres, then {describe(self.plan[car.code])}.", action="plan")
        for msg in race.board.take(self.name):
            self.read(msg)
        for car in self.cars:
            if car.state in ("OUT", "FINISHED"):
                continue
            if car.stops != self.stops_seen[car.code]:
                self.stops_seen[car.code] = car.stops
                self.after_stop(car)
            if car.laps_done != self.laps_seen[car.code]:
                self.laps_seen[car.code] = car.laps_done
                self.lap_done(car)
            self.call_in(car)
        self.watch_rivals()
        self.report_moves()

    def after_stop(self, car):
        try:
            self.set_plan(car, self.best_plan(car).stops)
        except ValueError:
            return
        self.radio(car, f"Good stop. New plan: {describe(self.plan[car.code])}.", action="plan")

    def lap_done(self, car):
        self.replan(car, "New lap times show a faster plan.", "laps", ROUTINE_GAIN_S)
        for rival in (self.model.car_ahead(car), self.model.car_behind(car)):
            if rival:
                self.duel(car, rival, rival_pitted=False,
                          because=f"{rival.name} is close, so the timing of our stop decides who stays ahead.")

    def call_in(self, car):
        """Tell the driver to come in when the planned stop is at the end of the current lap."""
        race = self.model
        plan = self.plan[car.code]
        if (plan is None or plan[0] != car.laps_done + 1 or car.pit_tyre or car.in_pit
                or self.called_in.get(car.code) == plan[0] or self.locked(car)):
            return
        note = ""
        wait = self.box_wait(car)
        if wait > 0:
            # Both cars want the one pit box this lap: wait behind the teammate, or stay out one more lap?
            mate = self.teammate(car)
            one_more_lap = self.cost_keeping(car, (plan[0] + 1, plan[1])) - self.cost_keeping(car, plan)
            detail = (f"Waiting in the box behind {mate.name}: about {wait:.1f} s. "
                      f"Staying out one more lap instead: about {one_more_lap:+.1f} s.")
            if math.isfinite(one_more_lap) and one_more_lap < wait:
                self.skipped_for_box[car.code] = plan[0]
                self.change_plan(car, (plan[0] + 1, plan[1]), f"{mate.name} stops just ahead of us in the same pit box, "
                                 "and one more lap costs less than waiting behind him.", "team", detail)
                return
            note = f" Double stack: you come in right behind {mate.name} (about {wait:.0f} s wait), still better than another lap out."
        self.called_in[car.code] = plan[0]
        first = self.planned_lap.get((car.code, car.stops))
        early = first is not None and first - plan[0] >= 2
        self.radio(car, f"Box this lap! Come in for {tyre_word(plan[1])} tyres at the end of lap {plan[0]}.{note}",
                   action="pit", tyre=plan[1], early=early)

    def teammate(self, car):
        return next(c for c in self.cars if c is not car)

    def box_wait(self, car):
        """Seconds `car` would wait in the shared pit box if its teammate, just ahead, stops on the same lap."""
        race = self.model
        mate = self.teammate(car)
        mate_plan = self.plan.get(mate.code)
        leaving_box = mate.in_pit and mate.stopped_in_box and mate.stop_left <= 0
        stopping = mate.state in ("RUNNING", "PIT") and not leaving_box and (
            mate.in_pit or mate.pit_tyre or (mate_plan is not None and mate_plan[0] == car.laps_done + 1))
        gap = race.gap_between(mate, car) if stopping else None
        if gap is None or gap < 0 or mate.dist <= car.dist:
            return 0.0
        return max(0.0, race.box_turnaround_s + self.pace_model.setup.service - race.model.setup.service - gap)

    # ------------------------------------------------------------------ reading messages
    def read(self, msg):
        race = self.model
        car = next((c for c in self.cars if c.name == msg.sender), None)
        if car is not None:
            self.read_driver(car, msg)
        elif msg.data.get("pit_entry"):
            rival = race.cars[msg.data["pit_entry"]]
            if rival.team != self.team:
                for own in self.cars:
                    self.duel(own, rival, rival_pitted=True, because=f"{rival.name} just came in for new tyres.")
        elif msg.data.get("safety_car") is not None:
            flag = "The virtual safety car" if msg.data.get("virtual") else "The safety car"
            because = (f"{flag} makes a tyre stop cheaper." if msg.data["safety_car"]
                       else "Green flag. Tyre stops cost the normal time again.")
            for own in self.cars:
                self.replan(own, because, "incident")
        elif "rain" in msg.data:
            for own in self.cars:
                self.replan(own, f"Weather: {msg.text}", "weather")

    def read_driver(self, car, msg):
        race = self.model
        if msg.kind == "INFO" and "wear" in msg.data:
            self.learn_wear(car, msg.data)
            self.replan(car, f"{car.name} said his tyres are {msg.data['wear']:.0%} worn.", "driver")
        elif msg.kind == "INFO" and msg.data.get("drying"):
            self.replan(car, f"{car.name} said the track is drying.", "driver")
        elif msg.kind == "INFO" and "rival" in msg.data:
            self.duel(car, race.cars[msg.data["rival"]], rival_pitted=False,
                      because=f"{car.name} is stuck behind {race.cars[msg.data['rival']].name}.")
        elif msg.kind == "REQUEST" and not car.pit_tyre:
            before = self.plan[car.code]
            self.replan(car, f"{car.name} asked to come in for new tyres.", "driver")
            plan = self.plan[car.code]
            if plan != before:
                return  # the change of plan was already radioed
            if plan is None:
                self.radio(car, "Stay out: no more stops needed - bring it home.", action="stay")
            elif plan[0] > car.laps_done + 1 and race.rain_label != "dry" and car.tyre not in RAIN_TYRES:
                self.radio(car, f"Hold position. Rain is {race.rain_label} and {race.rain_trend()} - "
                                f"dry tyres are still faster for now. Plan: {describe(plan)}.", action="stay")
            elif plan[0] > car.laps_done + 1:
                self.radio(car, f"Not yet - stay out. Planned stop: {describe(plan)}.", action="stay")
        elif msg.kind == "REPLY" and msg.data.get("push_back"):
            self.learn_wear(car, msg.data)
            self.called_in.pop(car.code, None)
            self.replan(car, f"{car.name} said his tyres still feel good.", "driver")
            plan = self.plan[car.code]
            if plan is not None and plan[0] == car.laps_done + 1:
                self.called_in[car.code] = plan[0]
                self.radio(car, "Understood, but box now anyway - stopping this lap is still the fastest option.",
                           action="pit", tyre=plan[1], final=True)

    def learn_wear(self, car, data):
        if data["age"] > 0:
            measured = data["wear"] * self.pace_model.tyres[data["tyre"]].life / (data["age"] * self.pace_model.wear_factor(data["tyre"]))
            self.wear[car.code] = min(WEAR_LEVELS.values(), key=lambda level: abs(level - measured))

    # ------------------------------------------------------------------ rivals
    def watch_rivals(self):
        """Bayesian estimate of each rival's hidden tyre wear from the public lap times.

        Prior: every wear level equally likely. After each lap: posterior = prior x likelihood of the clean laps
        in the rival's current stint. When the rival stops, the posterior becomes the prior for the next stint.
        """
        for rival in self.model.cars.values():
            if rival.team == self.team or len(rival.history) == self.rival_laps_seen.get(rival.code, 0):
                continue
            self.rival_laps_seen[rival.code] = len(rival.history)
            if rival.stops != self.rival_stint.get(rival.code, 0):
                self.rival_stint[rival.code] = rival.stops
                self.stint_prior[rival.code] = self.wear_belief(rival)
            stint = [lap for lap in rival.history if lap["stops"] == rival.stops and lap["clean"]]
            if len(stint) < 3:
                continue
            likelihood = {level: wear_log_likelihood(self.model.model, stint, level) for level in WEAR_LEVELS}
            self.belief[rival.code] = bayes_update(self.stint_prior.get(rival.code, UNIFORM), likelihood)
            self.share_estimate(rival)

    def wear_belief(self, rival):
        return self.belief.get(rival.code, UNIFORM)

    def believed_wear(self, rival):
        """Expected wear multiplier under our current probabilities."""
        return sum(p * WEAR_LEVELS[level] for level, p in self.wear_belief(rival).items())

    def share_estimate(self, rival):
        """Tell the nearest of our drivers once we are fairly sure a rival's tyres wear faster or slower than normal."""
        level, p = max(self.wear_belief(rival).items(), key=lambda item: item[1])
        running = [car for car in self.cars if car.state == "RUNNING"]
        if level == "NORMAL" or p < SHARE_CONFIDENCE or (rival.code, rival.stops) in self.shared or not running:
            return
        self.shared.add((rival.code, rival.stops))
        car = min(running, key=lambda c: abs(c.dist - rival.dist))
        faster = level == "HIGH"
        self.model.board.post(
            self.model.lap, self.name, car.name, "INFO",
            f"Tyre estimate from the timing screen: {rival.name}'s tyres are wearing {'faster' if faster else 'slower'} "
            f"than normal ({p:.0%} likely). Expect him to stop {'early' if faster else 'late'}.", self.team)

    def duel(self, car, rival, rival_pitted, because):
        """Minimise full-race regret plus a bounded cost for losing track position."""
        race = self.model
        plan = self.plan[car.code]
        now = car.laps_done + 1
        if (car.state != "RUNNING" or car.pit_tyre or self.locked(car) or not plan or race.flag != "GREEN"
                or plan[0] not in (now, now + 1) or now + 1 >= race.total_laps
                or rival.team == self.team or rival.state not in ("RUNNING", "PIT")
                or self.skipped_for_box.get(car.code) == now or car.code in self.moves):
            return
        gap = race.gap_between(car, rival)
        if gap is None or abs(gap) > DUEL_GAP_S or (not rival_pitted and len(rival.used) >= 2):
            return
        if rival_pitted and rival.laps_done + 1 != now:
            return
        # Use an inferred rival compound and public pace, never their actual instructions or wear.
        rival_wear = self.believed_wear(rival)
        assumed = PitState(now, rival.tyre, rival.age + now - rival.laps_done,
                           frozenset(rival.used), (1, 2, 1, 1, 2))
        prediction = plan_stops(race.model, assumed, race.total_laps, race.stop_loss,
                                rival_wear, rain=self.forecast)
        if not rival_pitted and (not prediction.stops or prediction.stops[0][0] > now + 2):
            return  # their public timing suggests a different pit window
        rival_next = prediction.stops[0][1] if prediction.stops else "MEDIUM"
        rival_pace = 0.0
        recent = [h for h in rival.history if h["clean"]][-3:]
        if recent:
            rival_pace = sum(h["time"] - race.model.lap_time(h["tyre"], h["age"], h["lap"], rival_wear)
                             for h in recent) / len(recent)

        def window(driver, move, tyre, wear, pace, own):
            stop = now if move == "PIT" else now + 1
            model = self.pace_model if own else race.model
            total = race.stop_loss(stop, driver if own else None)
            if own:
                total += self.rejoin(car, stop).penalty
                if stop == now:
                    total += wait
            for lap in range(now + 1, min(race.total_laps, now + 3) + 1):
                compound = tyre if lap > stop else driver.tyre
                age = lap - stop if lap > stop else driver.age + lap - driver.laps_done
                total += model.lap_time(compound, age, lap, wear, pace, self.forecast(lap))
            return total

        wait = self.box_wait(car)
        costs = {"PIT": self.cost_keeping(car, (now, plan[1])) + wait,
                 "STAY": self.cost_keeping(car, (now + 1, plan[1]))}
        if not all(math.isfinite(c) for c in costs.values()):
            return
        reference = min(costs.values())
        our_times = {m: window(car, m, plan[1], self.wear[car.code], car.pace, True) for m in costs}
        replies = ("PIT",) if rival_pitted else ("PIT", "STAY")
        their_times = {m: window(rival, m, rival_next, rival_wear, rival_pace, False) for m in replies}

        def evaluate(ours, theirs):
            projected_gap = gap + their_times[theirs] - our_times[ours]
            return -(costs[ours] - reference + position_cost(projected_gap))

        move, value, leaves, pruned = minimax_duel(evaluate, rival_moves=replies)
        current = "PIT" if plan[0] == now else "STAY"
        if move == current:
            return
        # Complete the losing branch before displaying a numeric margin.
        previous = min(leaves[(current, m)] if (current, m) in leaves else evaluate(current, m) for m in replies)
        if value - previous < TRIGGERED_GAIN_S:
            return
        new = (now if move == "PIT" else now + 1, plan[1])
        if costs[move] - self.best_plan(car).cost > 1.25:
            return
        kind = ("undercut" if gap < 0 else "cover") if move == "PIT" else "overcut"
        detail = (f"Minimax against {rival.code}, gap {gap:+.1f} s, estimated wear ×{rival_wear:.2f}. "
                  f"Boxing now costs {costs['PIT'] - costs['STAY']:+.2f} s vs next lap over the race. "
                  f"Including position risk, {move.lower()} improves the worst case by {value - previous:.2f} s. "
                  f"Alpha-beta pruned {pruned} replies before the margin check.")
        self.change_plan(car, new, f"{because} {kind.capitalize()} on {rival.name} to protect track position.",
                         "rival", detail)
        self.moves[car.code] = {"rival": rival.code, "kind": kind, "stops": car.stops,
                                "rival_stops": rival.stops, "lap": race.lap, "intended": new,
                                "rank": race.racing_order().index(car) + 1}

    def cancel_move(self, car, cause):
        move = self.moves.pop(car.code)
        self.model.board.post(self.model.lap, self.name, car.name, "INFO",
                              f"The {move['kind']} on {move['rival']} was superseded ({cause}).", self.team)

    def report_moves(self):
        """Once both cars have stopped, tell our driver whether the undercut, cover or overcut worked."""
        race = self.model
        for code, move in list(self.moves.items()):
            car, rival = race.cars[code], race.cars[move["rival"]]
            if car.stops > move["stops"]:
                fitted = car.pit_log[move["stops"]]
                if (fitted["lap"], fitted["tyre"]) != move["intended"]:
                    self.cancel_move(car, "different stop")
                    continue
            if car.state in ("OUT", "FINISHED") or rival.state in ("OUT", "FINISHED"):
                self.model.board.post(race.lap, self.name, car.name, "INFO",
                                      f"The {move['kind']} on {rival.name} could not be assessed before retirement or finish.",
                                      self.team)
                del self.moves[code]
                continue
            if car.stops <= move["stops"] or rival.stops <= move["rival_stops"] or car.in_pit or rival.in_pit:
                continue
            del self.moves[code]
            ahead = car.dist > rival.dist
            if move["kind"] == "cover":
                verdict = f"it worked, you stayed ahead of {rival.name}" if ahead else f"it did not work, {rival.name} got ahead"
                text = f"Covering {rival.name}'s undercut: {verdict}."
            else:
                verdict = f"you are now ahead of {rival.name}" if ahead else f"{rival.name} is still ahead"
                text = f"The {move['kind']} {'worked' if ahead else 'did not work'}: {verdict}."
            rank = race.racing_order().index(car) + 1
            text += f" P{move['rank']} at the call, P{rank} after both stops."
            race.board.post(race.lap, self.name, car.name, "INFO", text, self.team)
