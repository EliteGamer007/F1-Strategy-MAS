# Strategy lab

Run a 20-lap strategy sprint on any of the 24 venues from the 2024 calendar. The grid is an eight-car teaching field from the original Silverstone study. Each car has a driver agent and each team shares one strategist. The simulator runs offline with no connection to the telemetry app or a paid feed.

## Explore the decisions

1. Open **New race**. Pick Suzuka, seed 42, **Changing shower**, 32°C and the original grid. Check the map, pit loss under each flag and estimated tyre wear. Reset the grid, start at ×4 and select RUS.
2. Pause around lap 5. **View plan** compares a stop now with an optimised extension, reports the queue, and shows how a single weather path or a 15-point change in wetness affects the plan. Watch for a new plan in the team radio. **Why change?** explains the last revision. Radio and live timing belong to the race currently running.
3. Open **Strategy lab → Pit calls**. Switch the scenario or seed. The tables use saved standard setups so an experiment is always reproducible. The first row follows the current track. Change the selected driver outside the dialog to see the other seven. The lab compares finished races, independent of your live grid.
4. Try a reverse grid at Monaco and a shuffled grid at Monza. Change one driver’s starting compound, remove a team's spare hard or slow its crew. Opening tyres are already fitted. The spare counts describe the stock left after the start. Try **Virtual safety car** with the same seed to see how reduced speed, restricted passing and cheaper stops affect the strategy.
5. Switch to **Real pace** and **Pit cycles**. These use historical observations. They answer different questions from the simulated finishing order.

The race server shares one race between connected tabs. The browser and terminal use identical controls. A terminal example that resets the race and sets the compounds explicitly follows.

```text
restart 42 mixed 32 standard standard standard standard suzuka normal default
restart 42 vsc 46 standard cold attack protect monza shuffle SSHHMMMS
start
plan RUS
why RUS
```

Team order is McLaren, Ferrari, Red Bull and Mercedes. The eight dry compounds are assigned in alphabetical driver-code order (ANT, HAD, HAM, LEC, NOR, PIA, RUS, VER). S, M and H mean soft, medium and hard. Grid options are normal, reverse and shuffle. The seed fixes the shuffle independently of the weather and driver randomness. Omitted restart arguments retain their previous values. The incident preset schedules two retirements. The VSC preset deploys on lap 4. The mixed and shower presets turn rain on at lap 4 and off at lap 11. Manual overrides can change a scheduled race.

## What changed on track

- Each circuit has a racing line, corners, overtaking straights, estimated baseline, pit loss and passing assumptions. The map length is derived from the sampled line and can differ from the homologated distance. Garage lanes are schematic and crossing order is calculated after following-distance corrections.
- For the 23 new profiles, green-flag stop loss is the median of adjacent in/out laps less two local clean-lap medians. Pairs need four nearby dry laps, both pit laps green and a loss between 12 and 35 seconds. Shanghai has only two usable pairs, so it uses the 22.65 s MultiViewer reference. SC and VSC ratios come from MultiViewer. Silverstone keeps the original 21 / 10 / 14 s green / SC / VSC assumptions.
- A compound’s median within-stint trend is adjusted by a fuel prior of −0.064 s/lap, scaled to 20 laps, bounded and shrunk towards the original wear coefficients. The weight is n / (n + 12) for n eligible clean segments. Fuel, traffic, driver and tyre effects cannot be separated uniquely from public times. Rare compounds lean on priors. Setup, track temperature effects on warm-up, passing thresholds, service and tyre life remain approximations.
- A nine-point discretisation of the simulated ±0.2 radar drift propagates a probability distribution. A* and the rival duel calculation price expected tyre penalties, including nonlinearity near the intermediate crossover. The weather strip shows mean water, the 10th–90th percentile range and probability of reaching 55% wetness. These are conditional on the simulator's weather process. No real weather forecast is implied.
- Public pace combines recent robust timing, persistence and limited momentum using past prediction errors. The live near-term traffic estimate uses a common timing point and an extra lap of projected pace for the next window. The simulation uses sprint-specific trends. A dry, clean sample is required and weather, caution and pit laps break the history.

## Controlled simulation results

The full comparison covers 24 circuits × 3 seeds × 7 scenarios, or 504 races. All 4,032 cars completed 20 laps. Each result passed inventory, tyre-rule, finish-time and winner checks. The seeds are 1, 7 and 42. That gives 576 driver comparisons per condition, with drivers sharing races and weather draws.

| Change | First stop changed | Whole stop sequence changed |
|---|---:|---:|
| 52°C vs 32°C | 488 | 488 |
| VSC on lap 4 vs green | 455 | 455 |
| Changing shower, range vs single forecast | 449 | 483 |
| Heavy shower, range vs single forecast | 1 | 1 |

For example, Russell at Suzuka on seed 42 fitted hards on lap 7 in the dry and lap 5 on the hot track. Under a changing shower the forecast range led to wets on lap 5, while the single forecast led to intermediates. Both finished first, and the single forecast was 1.681 s faster. These comparisons change the policies of the whole field, with rain changes tied to leader laps. They demonstrate sensitivity.

In a separate test, only Mercedes switched between the single forecast and the probability range. Both cars in one team shared that policy. The three rival teams kept the same algorithms. Rain targets changed at identical elapsed times across each pair. The 24 circuits used 24 different seeds, one per circuit. On team mean finishing time the range was faster 7 times, slower 13 and tied 4. It averaged **1.015 s slower per car**. The range changes decisions, but the current intermediate tyre penalty can favour wets too early. More seeds per circuit and better tyre crossover data would help establish which policy is preferable.

## Real race checks

The historical pace estimator learned compound trends from Monaco and Monza 2023 and Yas Marina 2024. Eight separate development sessions informed model design. Six previously unused OpenF1 races checked the frozen estimate in two batches. Scoring begins after three clean laps in one uninterrupted stint. No future lap times enter the estimate. Scores weight each eligible lap equally. Real timings and the loop that runs the sprint use different priors.

| Sample | Laps | Model MAE | Last lap | Previous three average |
|---|---:|---:|---:|---:|
| Eight development races | 4,531 | 0.3817 s | 0.3954 s | 0.4365 s |
| Six confirmation races | 4,565 | 0.5192 s | 0.5311 s | 0.6043 s |
| Confirmation on wet compounds | 490 | 0.8939 s | 0.9096 s | 1.2899 s |

The estimate beat last-lap persistence in five of the six confirmation races. At Silverstone the model missed by 1.1620 s versus 1.1267 s. The original Silverstone study used another task and filtering method. Comparing absolute scores between studies would be misleading.

The pit-cycle analysis pairs a driver who actually stopped with each eligible rival that stayed out, using the most recent common lap once both drivers have crossed the line. That information can arrive partway through the leader’s in-lap. Only accurate, dry stop pairs and clean stay-outs are scored. The reference gap is 0–40 s behind. Each rule subtracts the same 21 s, then optionally adds two laps of relative pace. Actual order is measured after the out-lap. The close subset begins within 5 s of the 21 s threshold.

| Method | Correct order, 665 pairs | Close calls, 135 pairs | Mean absolute gap error |
|---|---:|---:|---:|
| Fixed loss only | 635 | 105 | 2.677 s |
| Last-lap difference | 650 | 120 | 2.364 s |
| Adaptive pace | 647 | 117 | 2.338 s |

These 665 pairs cover 130 stops. Some stops have several rivals, so the observations are correlated. Canada had no eligible dry pairs. The last-lap difference won on order, the adaptive method on gap error. This is a check of timing after real stops, distinct from GPS at pit exit or proof that pitting on another lap would have been better.

## Reproduce locally

From the simulator root, install the ordinary project dependencies. All commands below work offline with the bundled inputs. Restart the backend after regenerating results. Only the offline batch tools use worker processes.

```bash
python -m tools.calibrate_circuits
python -m tools.validate_events
python -m tools.confirm_pace
python -m tools.replay_windows
python -m tools.circuit_trials
python -m tools.team_trials
python -m pytest -q
```

Reports live in `data/`. The API sends compact results with a reset and omits them from live updates. `data/history/` stores normalised race observations. `data/circuits/` holds the extra layouts. Indexed session and map identifiers are in `holdout_sources.json`, `pit_reference.json`, `tools/import_sessions.py` and `tools/confirm_pace.py`.

## Sources and limits

- [FastF1](https://docs.fastf1.dev/) supplied the local timing archive. The optional `tools.import_sessions` importer needs an existing offline FastF1 cache and the seven original layout CSV pairs. The ordinary simulator needs neither.
- [OpenF1 historical data](https://openf1.org/docs/) supplied laps, stints, race control and weather. `tools.confirm_pace --cache PATH --download` explicitly refreshes missing data. The six confirmation events are distinct from the training and development samples for the pace estimator. Barcelona, Bahrain and Budapest are also used for retrospective circuit setup. Those profiles are excluded from the historical scoring logic.
- [MultiViewer circuit data](https://api.multiviewer.app/api/v1/circuits/39/2024) supplied 16 map outlines and reference pit losses. `tools.import_maps --cache PATH --download` imports the 2024 calendar records. The layout year shown is the source metadata, which can differ from the race year. Silverstone and seven earlier layouts use saved racing lines.
- Race samples span several seasons. The field, starting pace offsets and sprint rules are shared. The simulator omits private team telemetry, full-grid lapping, engineering-level energy and tyre physics, detailed pit geometry and venue-specific regulations. It is suitable for explaining and testing decisions under explicit assumptions. A real race outcome or competitive advantage requires further evidence.

## Exporting the telemetry app's pit wall

From this repository, run `python -m tools.export_playback ../F1-Telemetry-Analysis/frontend/public/pit-wall/v1 --workers 3`. Use a temporary output directory when changing the simulator. Publish the complete set together after the checks pass. The simulator remains a separate, local tool. The telemetry site needs only the exported static files.

The exporter runs 24 layouts × 3 seeds × 5 conditions, checks each car’s position, time and fitted tyres against `data/circuit_trials.json`, then writes a summary and one compressed recording per race. Time is measured in 0.2-second ticks. Each recording includes the grid plan, distance samples, pit lane, finish order, radio and timestamped plan changes. Positions between samples are interpolated. Run `python -m pytest tests/test_playback.py` to verify the recording contract. The telemetry repository handles the separate 2026 and 2025 timing comparison.

Historical timing adapted from [OpenF1](https://openf1.org/) is provided under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Processing includes normalization, filtering and aggregation. This attribution covers the OpenF1-derived data. Other sources retain their own terms.
