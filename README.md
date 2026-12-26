# F1 Strategy Agents

Run a 20-lap race at any of 24 circuits. Eight drivers and four strategists react to rain, traffic, tyre wear, teammate stops and race control. This standalone experiment extends the original AI Search Methods project. All race data is bundled locally.

[**Circuit guide and validation**](docs/CIRCUITS.md) · [Original Silverstone study](docs/PITWALL.md) · [Course case study](docs/DOCUMENTATION.md)

**Try it in a minute** — Select **New race**, choose Suzuka, pick **Changing shower**, set seed 42 and reset the grid. Start at ×4. Around lap 4, pause and open **View plan** for Russell. Check the weather range and the alternative first stop. In **Strategy lab**, compare all circuits for the same driver or inspect real timing under **Real pace** and **Pit cycles**.

## Objectives

1. **Show the problem as an AI problem**: PEAS, and an environment that is partially observable, stochastic, dynamic and multi-agent.
2. **Show search algorithms doing real work** (AI: A Modern Approach):
   - **A\*** plans each car's tyre stops (uniform-cost search is shown alongside for comparison).
   - A **Bayesian estimator** (Bayes' rule) works out the hidden tyre wear of rival cars from their lap times.
   - **Minimax with alpha-beta pruning** decides "stop now or wait a lap" when a rival is close (undercut / overcut).
   - **Condition-action rules** drive each driver agent.
3. **Show agents changing each other's decisions**: every message appears on screen, and every changed plan says which agent or event caused it.

## Running it

```bash
pip install -r requirements.txt
python run.py                    # race server + terminal for commands
```

In a second terminal:

```bash
cd web
npm install                      # first time only
npm run dev                      # open http://localhost:3000
```

Press **Start race** on the page. The terminal also accepts `start`.

- **Timing tower**: position, tyres and their age, gap to the leader, stops, next planned stop. Cars in the pit lane are highlighted in amber, crashed cars in red.
- **Track map**: cars move on the selected circuit. A white ring marks the selected car. The pit lane is schematic.
- **Team radio & decisions**: a scrolling list of every message and every plan change (before, after and why).
- **Play / pause button** to freeze the race and read the decisions, and **×0.5 / ×1 / ×2 / ×4 buttons** for race speed.
- **Weather chip**: dry, or light / medium / heavy rain and whether it is getting heavier or lighter.

Tests:

```bash
python -m pytest -q                # race, API, search and stress tests
python -m tools.validate_events    # pace model development scores
python -m tools.confirm_pace       # separate race sessions
python -m tools.replay_windows     # real pit-cycle comparisons
python -m tools.circuit_trials     # offline, 504 complete races
python -m tools.team_trials        # fixed-clock Mercedes comparisons
```

## Browser controls

Use **New race** to pick a circuit, scenario, seed, grid order, driver tyres and team setups. Resetting replaces the current local race and radio feed. **View plan** compares A* and uniform-cost search. **Why change?** explains the selected driver’s last revision. Start or stop rain and confirm a retirement to exercise the safety car. Every connected tab shares this local race.

To run alongside telemetry, choose a distinct server port with `python run.py --port 8176` and set `NEXT_PUBLIC_RACE_API=http://127.0.0.1:8176` before starting Next. Set `CORS_ORIGINS` on the Python process to the browser origin. See the [walkthrough](docs/CIRCUITS.md).

## Terminal commands

| Command | What it does |
|---|---|
| `start` | Start the race |
| `pause` / `resume` | Freeze or continue the race |
| `speed 0.5`, `speed 1`, `speed 2`, `speed 4` | Race speed (same as the buttons on the page) |
| `rain start` / `rain stop` | Start or stop rain; how heavy it gets is random (set by the seed) |
| `crash <driver>` | Crash a car out of the race; the safety car comes out automatically |
| `status` | Running order, tyres, gaps and each car's next tyre stop |
| `plan <driver>` | The strategist's plan for that car, how many plans A* and UCS checked, and the team's guesses of rival tyre wear |
| `why <driver>` | Why that car's plan last changed (with the minimax numbers for close fights) |
| `rain mixed` | Changing shower starting from a 40% radar target |
| `rain damp` | Steady drizzle for intermediate tyres |
| `vsc` | Virtual safety car with reduced speed and pit cost |
| `restart` | Reset the race. Omitted values keep current settings. See [full examples](docs/CIRCUITS.md). |
| `help` / `quit` | Show the commands / close the app |

Drivers can be named by code or surname, e.g. `crash VER` or `plan piastri`.

## What happens in a race

- In this sprint, a car must use two dry compounds or fit intermediates or wets. Strategists announce a plan at the start and change it when something happens.
- **Driver reports change plans**: when a driver says his tyres are worn, or that they still feel good, the strategist re-plans with A*.
- **Rival teams change plans**: when a rival is within 3 seconds, or stops for tyres, the strategist runs minimax to decide whether to stop now or wait. The message names the move: **undercut** (stop first to get ahead), **cover** (stop to stay ahead of a rival's undercut) or **overcut** (stay out while the rival is in the pits). A few laps later the strategist tells the driver whether it worked.
- **Overtakes are decided by the drivers**: a driver attacks on a long straight only if clearly faster and the tyres are not worn out, and says so on the radio. The driver ahead defends (costs a little lap time), lets a teammate through, or does not fight on worn-out tyres. The timing screen reports the result.
- **Rain** (`rain start`): the rain level drifts towards a random target. Dry tyres get slower as it rains harder; wet tyres are faster above light rain. Teams decide to stop for wet tyres now, or wait a lap if the rain is light and not getting heavier, and switch back to dry tyres when it dries.
- **Double stack or stay out**: if both cars of a team want to stop on the same lap, the second car would wait in the pit box. The strategist compares that wait with the time lost by staying out one more lap and picks the cheaper one (also under the safety car).
- **Crashes**: the standard race has no scripted retirements. The optional **Incident demo** schedules two Ferrari crashes. The first crash brings a yellow flag (drivers slow down near it); the second brings out the **safety car**. `crash <driver>` always brings out the safety car. Behind the safety car nobody can overtake and a tyre stop is much cheaper, so every strategist re-plans at once.
- The race ends with a summary of how many plans were changed by drivers, rivals, incidents, the weather and the pit box.

## Documentation

| Document | What is in it |
|---|---|
| **[docs/DOCUMENTATION.md](docs/DOCUMENTATION.md)** | The full case study: the problem, PEAS for both agent types, the environment analysis, the four algorithms with the reasoning behind each choice, how the agents interact, the tools, the data, the tests and the limitations. |

## Project structure

```
run.py              starts the race server and the terminal
sim/                the race and the agents (no web code)
  race.py           the environment (Mesa model): cars, pit stops, crashes, safety car
  driver.py         driver agent: condition-action rules
  strategist.py     strategist agent: A* plans, Bayesian tyre estimates, minimax duels
  search.py         A* / UCS, minimax with alpha-beta, Bayes rule
  messages.py       team radio (private) and public announcements, plan-change records
  model.py          lap-time rules read from data/race_model.json
  track.py          circuit geometry, overtaking straights, pit lane
server/             FastAPI + WebSocket server, commands, terminal
web/                Next.js page: timing tower, track map, radio feed
data/               race data (see below)
tools/              data preparation, paired benchmarks and pace validation
tests/              python -m pytest  (including fuzz and stress tests)
docs/               DOCUMENTATION.md
```

## Local data

The [circuit guide](docs/CIRCUITS.md) describes the new data files, sources and limitations. The following are the original Silverstone inputs.

| File | What it holds |
|---|---|
| `data/silverstone_2026_track.csv` | Racing line x, y, distance (5,817 m), from the fastest race lap |
| `data/silverstone_2026_corners.csv` | 18 corners with label positions |
| `data/silverstone_2026_laps.csv` | Every lap of the real 2026 British GP: driver, team, lap time, tyre, tyre age, pit in/out, flag status |
| `data/silverstone_2026_summary.json` | Race facts: 52 laps, dry, 24.8 °C air, safety car and VSC laps |
| `data/teams.json` | McLaren (NOR, PIA), Ferrari (LEC, HAM), Red Bull (HAD, VER), Mercedes (ANT, RUS): 2026 colours, real grid, demo settings |
| `data/race_model.json` | Lap-time numbers used by the simulator, each marked `data` (measured) or `hand` (set by us) |

The app reads local files in `data/` and the precomputed comparisons in `docs/pitwall-results.json`. It does not use FastF1, the internet, or the F1-Telemetry-Analysis project.

Silverstone compresses 52 laps of tyre wear and fuel effect into 20. Other profiles scale to their own race distance. Starting compounds, the illustrative higher wear for Piastri and reduced driver pace gaps keep the sprint competitive.

### Original Silverstone extraction

```bash
pip install -r tools/requirements.txt
python tools/extract_race_data.py   # downloads the race through FastF1 and writes the CSV/JSON files
python tools/fit_model.py           # fits tyre wear, fuel effect, pit loss and driver pace into race_model.json
```

`extract_race_data.py` reuses `../F1-Telemetry-Analysis/cache` if it exists, otherwise it creates `.fastf1_cache/`.
If the MultiViewer circuit API is unreachable, it lines up the lap with a saved Silverstone layout to place the corners.
