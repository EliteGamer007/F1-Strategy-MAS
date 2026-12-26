"""The algorithms the agents use (AIMA): A* / uniform-cost search, minimax with alpha-beta, and Bayes' rule."""
import heapq
import itertools
import math
import time
from dataclasses import dataclass

from sim.forecast import Band
from sim.model import ALL_TYRES, RAIN_TYRES, TYRES


@dataclass(frozen=True)
class PitState:
    lap: int          # laps already covered
    tyre: str         # tyre on the car
    age: int          # laps done on this tyre
    used: frozenset   # tyre types used so far in the race
    stock: tuple | None = None  # spares in ALL_TYRES order, None for the classroom example


@dataclass
class Plan:
    stops: list       # [(lap, tyre)]: come in at the end of `lap`, leave on `tyre`
    cost: float       # predicted time for the remaining laps (seconds)
    expanded: int     # nodes taken off the frontier
    ms: float


def tyre_rule_met(used):
    """Two different dry tyres, or wet tyres at some point in the race."""
    return any(t in used for t in RAIN_TYRES) or len(used & set(TYRES)) >= 2


def plan_stops(model, start, total_laps, pit_loss, wear=1.0, pace=0.0, use_heuristic=True, rain=None,
               *, first="auto", rejoin=None):
    """Cheapest pit-stop plan from `start` to the finish.

    `pit_loss` is seconds per stop, or a function of the lap the stop happens at (stops are cheaper
    under the safety car). `rain` is a forecast: a function from lap to rain level (0 dry, 1 heaviest);
    wet tyres are only considered when some rain is forecast. A* when use_heuristic is True, uniform-cost
    search when False. The heuristic is the cost of a relaxed problem (no tyre wear, fastest tyre for the
    forecast weather, one cheapest stop only if the tyre rule still needs it), so it never overestimates
    and A* returns the same cost as UCS.
    """
    began = time.perf_counter()
    # First-stop constraints let us compare legal full-distance alternatives.
    forced = isinstance(first, tuple)
    if forced and not start.lap <= first[0] < total_laps:
        raise ValueError("pit window closed")
    if first == "box" and start.lap >= total_laps:
        raise ValueError("no lap after stop")
    stop_cost = pit_loss if callable(pit_loss) else (lambda lap: pit_loss)
    rain = rain or (lambda lap: 0.0)
    forecast = {lap: rain(lap) for lap in range(1, total_laps + 1)}
    times = {}
    def lap_cost(tyre, age, lap):
        key = (tyre, age, lap)
        if key not in times:
            times[key] = model.lap_time(tyre, age, lap, wear, pace, forecast[lap])
        return times[key]

    cheapest_stop = min(stop_cost(lap) for lap in range(start.lap, total_laps + 1))
    tyres = ALL_TYRES if start.tyre in RAIN_TYRES or any(forecast.values()) else TYRES
    # fastest_rest[k] = sum of the fastest possible laps from lap k+1 to the finish
    fastest_rest = [0.0] * (total_laps + 2)
    for lap in range(total_laps, 0, -1):
        fastest_rest[lap - 1] = fastest_rest[lap] + model.fastest_lap(lap, pace, forecast[lap], tyres)

    def h(s):
        if not use_heuristic:
            return 0.0
        return fastest_rest[s.lap] + (cheapest_stop if not tyre_rule_met(s.used) and s.lap < total_laps else 0.0)

    counter = itertools.count()
    frontier = [(h(start), 0.0, next(counter), start)]
    best_g = {start: 0.0}
    parent = {start: None}
    expanded = 0
    while frontier:
        _, g, _, state = heapq.heappop(frontier)
        if g > best_g[state]:
            continue
        expanded += 1
        if state.lap == total_laps:
            if tyre_rule_met(state.used):
                return Plan(_stops(parent, state), g, expanded, (time.perf_counter() - began) * 1000)
            continue
        lap = state.lap + 1
        moves = []
        required = (forced and state.lap == first[0]) or (first == "box" and state.lap == start.lap)
        if not required:
            moves.append((PitState(lap, state.tyre, state.age + 1, state.used, state.stock),
                          lap_cost(state.tyre, state.age + 1, lap), False))
        allow = first is not None and not (first == "hold" and state.lap == start.lap)
        if allow and (not forced or state.lap >= first[0]):
            weather = forecast[lap]
            water = weather.mean if isinstance(weather, Band) else weather
            options = ALL_TYRES if water > 0 else TYRES
            for index, tyre in enumerate(options):
                if forced and required and tyre != first[1]:
                    continue
                stock = state.stock
                if stock is not None:
                    if not stock[index]:
                        continue
                    stock = stock[:index] + (stock[index] - 1,) + stock[index + 1:]
                extra = rejoin.get(state.lap, 0.0) if rejoin and state.stock == start.stock else 0.0
                moves.append((PitState(lap, tyre, 1, state.used | {tyre}, stock),
                              stop_cost(state.lap) + extra + lap_cost(tyre, 1, lap), True))
        for child, step_cost, pitted in moves:
            g_child = g + step_cost
            if g_child < best_g.get(child, float("inf")):
                best_g[child] = g_child
                parent[child] = (state, pitted)
                heapq.heappush(frontier, (g_child + h(child), g_child, next(counter), child))
    raise ValueError("no plan satisfies the tyre rule")


def _stops(parent, state):
    stops = []
    while parent[state] is not None:
        previous, pitted = parent[state]
        if pitted:
            stops.append((previous.lap, state.tyre))
        state = previous
    return stops[::-1]


def minimax_duel(evaluate, our_moves=("PIT", "STAY"), rival_moves=("PIT", "STAY")):
    """Depth-2 minimax with alpha-beta pruning.

    We (MAX) choose first, the rival (MIN) replies. evaluate(ours, theirs) returns our utility, where a higher value is better. Returns (best move, its value, leaf values, leaves pruned).
    """
    alpha, best_move, leaves, pruned = float("-inf"), None, {}, 0
    for ours in our_moves:
        worst = float("inf")
        for i, theirs in enumerate(rival_moves):
            leaves[(ours, theirs)] = evaluate(ours, theirs)
            worst = min(worst, leaves[(ours, theirs)])
            if worst <= alpha:  # the rival can already make this branch no better than one we have
                pruned += len(rival_moves) - i - 1
                break
        if worst > alpha:
            alpha, best_move = worst, ours
    return best_move, alpha, leaves, pruned


def bayes_update(prior, log_likelihood):
    """Bayes' rule over a few hypotheses: posterior is proportional to prior x likelihood.

    Likelihoods are passed as logarithms and shifted by their maximum so tiny numbers do not underflow.
    """
    best = max(log_likelihood.values())
    weights = {h: prior[h] * math.exp(log_likelihood[h] - best) for h in prior}
    total = sum(weights.values())
    return {h: w / total for h, w in weights.items()}
