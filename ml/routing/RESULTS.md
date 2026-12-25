# Routing results

Everything here is simulated: cities, loads and arrival times are random, and distances are straight lines times 1.3.
All methods see only the reports that already arrived. Every run is audited (all reports collected, no truck overloaded, cost recomputed).

**Cost** = km driven + 0.1 x risk points x hours waited. Lower is better.

## Final test: 300 unseen cities per row

Change in cost compared with our route planner, with a 95% margin. These cities (seeds 400000 to 400299) were not used for training or for choosing the model.

| Reports / trucks | Nearest stop | Planner + early unloading | **RL** | RL cheaper than planner in |
|---|---|---|---|---|
| 8 / 2 | 0.0% ± 0.5 | +0.1% ± 0.1 | **-4.1% ± 1.0** | 163 cities (dearer in 110) |
| 12 / 2 | +3.2% ± 1.4 | -1.0% ± 0.6 | **-8.8% ± 1.2** | 238 (61) |
| 20 / 2 | +5.3% ± 1.3 | -1.4% ± 0.7 | **-8.9% ± 1.0** | 255 (45) |
| 20 / 3 | +1.4% ± 1.2 | -2.4% ± 0.6 | **-10.6% ± 1.1** | 260 (40) |
| 30 / 3 | +5.4% ± 1.2 | -0.9% ± 0.4 | **-10.2% ± 0.9** | 269 (31) |

With 20 reports and 2 trucks:

| | Nearest stop | Planner | RL |
|---|---|---|---|
| Distance | 52.1 km | 53.5 km | **47.4 km** |
| Wait for urgent waste (score 70+) | 36.1 min | 23.8 min | **20.9 min** |
| Wait for low-risk waste (below 40) | **34.4 min** | 59.7 min | 56.8 min |

The price of serving urgent waste first is that low-risk waste waits longer than with nearest-stop.

"Planner + early unloading" is the RL before training. It shows that the gain comes from training and not from the extra unloading option.

## The numbers of the home page and the pitch

300 more unseen days around Casablanca (seeds 500000 to 500299), 20 reports, 2 trucks: `python -m ml.routing.casablanca`

| | Nearest stop | RL |
|---|---|---|
| Wait for urgent waste | 36.1 min | **20.5 min** (we say 21) |
| Distance | 52.0 km | **47.6 km** |
| Cost | 117.5 | **102.1** (-13%) |

The RL had the lower cost on 274 of the 300 days. An earlier count on only 60 days gave 19 minutes and 59 of 60: a lucky sample, no longer used.

## What the app does with a company's trucks

The app sends the closest free truck to the most urgent report. When only one truck is free, the RL chooses its next stop. `python -m ml.routing.dispatch` measures that exact code on the same 300 simulated days:

| Method | Cost | km | Urgent wait | Days better than nearest stop |
|---|---|---|---|---|
| Nearest stop | 117.5 | 52.0 | 36.1 min | |
| RL alone | 102.1 | 47.6 | 20.5 min | 274 of 300 |
| **The app: closest truck, then RL** | 102.2 | 47.7 | 20.3 min | 273 of 300 |

## How it was trained

`python -m ml.routing.guided --cities 1500 --rounds 2`, on a laptop, free. The policy starts from our planner's estimates. At each decision of a simulated city, several next stops are played to the end of the day, and the policy learns which one really cost less. 3,000 training cities (46,809 decisions), model chosen on 240 validation cities (-9.3%).

Reproduce the table: `python -m ml.routing.compare --cities 300`

## Why waiting weighs 0.1

120 cities, 20 reports, 2 trucks, our planner:

| Weight | km | Urgent wait | Low-risk wait |
|---|---|---|---|
| 0.02 (before) | 51.5 | 28.1 min | 50.1 min |
| 0.05 | 52.1 | 26.2 | 52.8 |
| **0.1** | 52.2 | 23.2 | 57.1 |
| 0.2 | 53.6 | 21.5 | 61.5 |
| 0.3 | 54.6 | 20.9 | 63.7 |

## Limits

- Not tested with real streets, traffic or real report data. The RL learned this simulator's arrival pattern (new reports during the first 45 minutes).
- The RL drives the trucks in the live demo. The company's "Trucks" screen uses the rule below.
- The first RL version (copy nearest-stop, then REINFORCE) only equaled nearest-stop. Its code is `train.py`.
