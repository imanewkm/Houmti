# Bin model results

YOLO11s, trained on 2,592 original photos from GBS. Training stopped by itself at epoch 75 of 80, when it was no longer improving.

Measured on 325 test photos that were never used for training or for choosing the model:

| Class | AP50 | Precision | Recall |
|---|---|---|---|
| Overflowing bin | 94.7% | 92.3% | 89.7% |
| Normal bin | 96.9% | 94.4% | 90.9% |
| Loose waste | 85.9% | 84.1% | 82.0% |
| **All** | **92.5%** | **90.3%** | **87.5%** |

mAP50-95 is 72.9%.

## Limits

- The photos we looked at are mostly from China. Local bins may look different, so accuracy here is not measured yet.
- Near-identical photos never cross splits, but the same place from another angle can be in both train and test. Real-world accuracy may be a bit lower.
- The model does not tell plastic from metal or glass, and it does not recognize dangerous waste.

To reproduce: `ml/vision/prepare_gbs.py`, then `ml/vision/train.py`.

# Cleanup check results

Measured with `ml/vision/eval_cleanup.py` on before/after halves cut from collages in GBS.

| Photo sent | Accepted by the AI | Sent to a person | Still dirty | Refused |
|---|---|---|---|---|
| Same place, cleaned (243) | 46% | 35% | 3% | 16% |
| Another place (1,458) | 0.2% (3) | 1.3% (19) | 0.1% (2) | 98.4% |

The first version accepted 6% of photos of another place, because bins of the same model carry the same stickers. The check now ignores the bins and compares the surroundings.

## Limits

- A simple matcher picked the pairs, so a few may not be true pairs, and the rules were tuned on the same photos.
- Most of these photos were also used to train the bin model.
- The photos are small (often 480 x 320). Phone photos are not measured yet.

# Waste-type model results (not used in the app)

Two steps, `ml/vision/train_types.py`: model 1 (YOLO11s, 1280 px) finds waste, model 2 (YOLO11s-cls) names the material of each crop. Settings were chosen on the validation photos. Measured on 230 TACO test photos (834 objects) that were never used for training:

| Find and name, AP50 | First model | Two steps |
|---|---|---|
| Plastic | 45.6% | 45.4% |
| Metal | 25.3% | 28.6% |
| Glass | 10.9% | 9.8% |
| Paper | 26.6% | 37.8% |
| Cigarette | 17.9% | 20.5% |
| Other | 3.7% | 6.4% |
| **All (mAP50)** | **21.7%** | **24.7%** |

In its strictest tested setting (found at 0.5 or more, named at 0.8 or more), it names 176 objects and 128 are right (73%). So it names only 15% of the 834 objects correctly.

Decision: not added to the app. The gain is 3 points, mostly from paper, and about one name in four would still be wrong.

## Limits

- The two columns do not use exactly the same code. Our own matching code gives the first model 19.6%, but it counts one name per box for that model and all six for the two steps, so the official 21.7% is the fairer comparison.
- There is little outdoor litter to learn from (about 1,050 training photos). Glass has only 47 objects in the test.
- The extra datasets show household and studio objects. A few of their labels are wrong. MRS "metal" was mostly cables, so it was left out.

# Transport test: stops, stations and vehicles

70 openly licensed photos found on Wikimedia Commons and Openverse on 17 December 2026. They were sorted by eye before running the AI, and every box was then checked by eye. "Found" means a box on real waste.

| Photos | App model (bins) | Small-waste finder, confidence 0.5 |
|---|---|---|
| Big waste in streets and stations (14) | 12 found | 13 raised an alarm |
| Small litter at stops (7) | 2 found | 4 raised an alarm |
| Litter inside vehicles (6) | 2 found | 3 raised an alarm |
| Clean stops and stations (35) | **0 false alarms** | 15 false alarms |
| Clean vehicles inside (8) | 1 false alarm | 5 false alarms |

- **Stops and stations:** the app model is usable for piles, bags and overflowing bins. It misses small litter.
- **Inside vehicles:** not usable yet.
- **Small-waste finder:** too many false alarms (signs, seats, lights) to use alone. These objects never move, so a fixed camera could ignore whatever was already there when the place was clean. Not tested yet.
- **Limits:** few photos, mostly from the United Kingdom and the United States, taken by hand and not by a fixed camera. Only 2 or 3 look down from above. The finder's alarms were counted without checking each box.
