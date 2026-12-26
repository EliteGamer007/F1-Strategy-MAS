# Silverstone pit wall · archived experiment

The figures here describe the initial single-track version. Use **Silverstone archive** on the Silverstone grid to inspect those saved runs. The current [circuit guide](CIRCUITS.md) covers the revised timing, forecasts and tests.

An offline strategy experiment with eight cars, four strategists and 20 laps. Teams use the same decision rules. Driver starting tyres, pace offsets, wear, race position, team setup and messages create different decisions. Team names identify the simulated entrants. Their private telemetry, tyre allocations and strategy parameters are unknown.

## A two-minute walkthrough

1. Pick **RUS** in the timing tower or driver selector. Open **Silverstone archive**. On seed 42, find the standard, hot and hot with no Mercedes hard spares rows. The executed stops are L8 Medium, L5 Hard and L7 Medium respectively. Compare the same rows for Verstappen. He also starts on softs, but the stock change only applies to Mercedes.
2. Use **New race** to set 52°C. Select **No spare hard** for Mercedes and reset. The opening call is shown alongside the dry 32°C reference. **View plan** compares boxing at the first open entry with staying out at least one more lap. Both branches optimise the rest of the race. Queue time is estimated separately.
3. Start at ×4. In the radio filter choose your team or **Plan changes**. Trigger a virtual safety car to see the pit price drop. Choose **Drizzle** for a sustained intermediate-tyre window, or **Start rain** for a variable shower. **Stop rain** lets the track dry. During rain, **View plan** also shows what the strategist would choose with 15 points more or less track wetness.
4. Compare **VER**, seed 7, standard and Red Bull duels disabled. The earlier stop produced P2 versus P4. Then compare **HAD**, seed 42. The later stop produced P7 versus P5. A pit call can be plausible and still fail.

The comparison window uses saved simulations and leaves the live race running. Pause for close reading. Connected tabs share a race. Reset replaces the current local grid and radio log.

## Model inputs and limits

| Decision input | How it affects a call | What the simulator assumes |
|---|---|---|
| Track temperature | Changes wear and first-lap tyre warm-up in search and execution | Fixed 15–55°C. Soft wear is most sensitive. Warm-up costs at 32°C range from 0.18 s on softs to 0.95 s on hards. |
| Fuel, pace, stints | Lap time includes fuel trend, driver offset, compound, tyre age and a penalty beyond useful life | Pace offsets are quartered. Fuel and wear slopes are accelerated by 52/20. The fixed stop price gives a sprint different incentives from a 52-lap race. |
| Inventory and rules | A* carries stock in every node. Service consumes a set. Unavailable tyres cannot be selected. | Spares after the starting set are S1 M2 H1 I1 W2. Using two dry compounds or one rain compound satisfies the simplified rule. No used-set refitting. |
| Rain and drying | Surface water changes every 0.2 s. Strategies use a rounded radar target, blended with present wetness for the next lap. | One wetness level for the circuit. No knowledge of future random changes. Intermediate and wet curves are illustrative. |
| Pit lane and crew | A stop costs 21 s under green, 14 s under VSC, 10 s under SC plus the crew adjustment. The second teammate compares waiting with extending. | A standard crew works for 2.5 s and needs 3 s to reset. Motion uses discrete steps. A slow crew adds 2 s to both planning and service. |
| Traffic | Shared 100 m timing lines estimate who will be immediately ahead after a stop. A projected rejoin within 1 s costs 0.3 s. The track model charges only an actual close exit. | Two candidate pit laps, latest clean lap difference for the second, other cars assumed to stay out. Rejoin estimates exclude pit-lane cars and caution periods. |
| Rival response | Clean-lap trends update low, normal and high wear probabilities. Close rivals trigger pit-now vs pit-next-lap minimax with an inferred rival window. | Public timing and assumed rival spares. A three-lap maximum projection, bounded by the flag. Track position costs at most 1.25 s. Each alternative must be legal through the finish. |
| Race control | Yellow zones, SC bunching, VSC reduced speed, no passing under caution, optional incidents | The two Ferrari retirements belong only to the scripted demo. Green is the default. |
| Execution and feedback | Drivers report tyre wear, may push back, and broadcast attack/defence decisions. The strategist can cancel before pit entry. | The call locks 50 m before pit entry. A superseded duel is cancelled. The radio records position at the call and once both cars have stopped. |

These decisions draw on public explanations of [pit timing and temperature from Red Bull](https://www.redbullracing.com/int-en/pit-stops-explained), [pit-exit traffic from McLaren](https://www.mclaren.com/racing/formula-1/2024/singapore-grand-prix/how-does-strategy-change-when-youre-leading-the-pack/), [tyre stock and damage from McLaren](https://www.mclaren.com/racing/formula-1/2020/bahrain-grand-prix/strategy-debrief/) and [safety car strategy from Mercedes](https://www.mercedesamgf1.com/news/insight-understanding-f1-safety-cars). The numerical assumptions above are local to this model.

### Team controls

All teams start on **Standard**. Assign one profile to each team, applying it to both drivers. Tyre saving trades 0.16 s per lap for 14% lower wear. Push pace gains 0.15 s per lap before 16% extra wear. Slow warm-up doubles the cold tyre cost. Slow crew adds 2 s. No spare hard removes the unused hard set. The terminal takes teams in McLaren, Ferrari, Red Bull, Mercedes order.

```text
restart 42 standard 52 standard standard standard scrubbed
plan RUS
start
speed 4
vsc
rain damp
why RUS
rain stop
```

## Experiments

Run from the standalone repository root. Restart the server after regenerating the cached comparisons.

```powershell
python -m pytest -q
python -m tools.pitwall_benchmark
python -m tools.validate_pace
```

[Raw results](pitwall-results.json) contain 51 runs, 402 classified finishes and six scripted retirements. Each row includes initial calls, revisions, fitted tyres, times and positions. Three seeds (1, 7, 42) cover eleven scenarios. Nine more seeds add standard and Red Bull duels disabled pairs. The simulation separates seeded weather, lap noise by car, incident scheduling and attack draws. Comparisons share random inputs where the same event exists. Divergent strategies can change the encounters themselves.

### Do changes reach the tyres?

Counts compare the first **fitted** lap and compound against the same seed's standard race. The hot spare-set comparison uses 52°C with full stock as its control. Each group has eight cars over three seeds. An opponent can react even when only one team changes setup.

| Run | Different first stops | Russell’s actual first stop |
|---|---:|---|
| Standard, 32°C | Reference | L7–8 Medium |
| Cool, 15°C | 23/24 | L9 Medium |
| Hot, 52°C | 21/24 | L5 Hard |
| Hot with no Mercedes spare hards | 10/24 | L7 Medium |
| Mercedes push pace | 10/24 | L6 Hard |
| Steady drizzle | 24/24 | L5–6 Intermediate |
| Shower then drying | 24/24 | L4–5 Wet, then L11 Medium |
| VSC | 18/24 | L5 Hard |
| Safety car | 15/24 | L5 Hard |

The separate weather and caution trials start at 330 simulated seconds. The variable shower ends at 1,020 seconds. The incident demo uses its own seed-dependent schedule. Wetness and shared-box decisions account for 24–29 revisions across the entire field in the shower races.

### Do tactics help?

The paired experiment disables only Red Bull’s duel policy while preserving the physics, A* planning, other teams and race conditions. The 12 pairs cover seeds 1 through 11 and 42. Of 24 Red Bull driver comparisons, six changed their fitted schedule. Four improved their position, four lost positions and 16 stayed unchanged. Net gain was one position. Seed 7’s two places for Verstappen came from a difference of about 0.16 s, smaller than one 0.2 s simulation step. Finish times use interpolated line crossings. Small margins are sensitive to model error.

A separate fixed-state regression holds Russell one second behind Verstappen approaching lap 7. Changing only the estimated rival wear from normal to high moves the Mercedes stop from lap 8 to lap 7. The original gap-only payoff cancelled the rival term when comparing moves. The new decision weighs time to the finish against the cost of emerging behind the rival.

### Pace check against the bundled race

The validator refits fuel and wear leaving one driver out at a time. For each held-out stint with six or more eligible laps, the first three clean laps set its pace level. Later clean laps are predicted without looking at their times. The test covers 48 stints and 671 later laps in one dry event. It checks the unaccelerated linear trend only.

| Mean absolute error in seconds | Flat first-three mean | Fuel only | Fuel and assumed wear ratios |
|---|---:|---:|---:|
| All 671 laps | 0.497 | 0.861 | 0.570 |
| Medium, 361 | 0.374 | 0.733 | 0.389 |
| Hard, 303 | 0.633 | 1.005 | 0.780 |
| Soft, 7 | 0.966 | 1.287 | 0.793 |

The simple flat estimate wins overall. The largest gap is on hards. The seven soft observations come from just one stint. No second event was reserved, and the compound ratios were already chosen for this circuit. These results support demonstrating decision sensitivity. They do not validate real pit windows, wet conditions or team performance.

## Where the simulation stops

No proprietary tyre core temperatures, brake and power-unit state, ERS deployment, damage models, local weather radar, aerodynamic wake model, red flags, penalties or live team telemetry. The agents optimise predicted elapsed time with bounded local tactics. They do not optimise championship points or jointly search every car’s full policy. The next validation step is a second dry event and a separate wet event with predeclared baselines, especially for hard-tyre degradation and wet crossovers.
