# Houmti

**From a photo of waste to a verified cleanup.**

*Houmti* (حومتي) means "my neighbourhood" in Darija.

Houmti brings places back to clean through a full cycle: report, analyze, prioritize, collect, verify.

- A citizen photographs waste or an overflowing bin.
- AI detects it and scores how urgent it is for nature.
- The city sees it on a live map and the trucks get an optimized route.
- AI compares before and after photos to confirm the cleanup.

**Status:** the app works from report to verified cleanup with our own YOLO model, which reaches 92.5% mAP50 on 325 test photos ([results](ml/vision/RESULTS.md)). The bin photos are mostly from China: it is not measured in Casablanca yet.

**Origin:** this started, under another name, as a team project at a hackathon. This is a separate continuation by Imane Wakrim, who also made the routing simulator, the first routing policy, the strategy document and the WhatsApp bot. The vision AI, the final routing policy and most of the first app were made by the team.

| Read this | For |
|---|---|
| [ml/vision/RESULTS.md](ml/vision/RESULTS.md) | What the vision AI was measured on, and its limits |
| [ml/routing/RESULTS.md](ml/routing/RESULTS.md) | What the routing AI was measured on, and its limits |
| [STRATEGY.md](STRATEGY.md) | Competitive positioning, buyer focus and roadmap |

## Run it

You need Python 3.10+ and Node 20+. Run these from the project folder:

```
pip install -r backend/requirements.txt
cd frontend
npm install
npm run build
cd ..
cd backend
python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000. The app starts empty: only real reports appear. For a full map in a **separate** test database, set `HOUMTI_DATA=data/demo`, run `python backend/seed.py`, and start the server with the same variable.

While working on the frontend, keep the server running and use `npm run dev` in `frontend/` for live reload. To open it from a phone on the same network, add `-- --host`: spaces stay open to that network until the admin account exists.

## One app, several companies

Every report has one owner: the tram company, the bus company or the city. The QR code of a stop decides, or the position when it is within 25 m of a stop. Stops come from OpenStreetMap (`backend/geo/fetch_places.py`). Casatramway, Alsa and the City of Casablanca are **examples, not partners**. The company menu only switches the view: create an admin account to close the spaces (see below).

A stop's QR code must open `/#/report?place=tram-la-resistance`. The ids are in `backend/geo/places.json`.

## The three sides of the app

| Side | Address | Screens |
|---|---|---|
| Citizen | `/#/report` | Camera, my reports with before and after, free rides |
| Company | `/#/city` | Map, trucks, cleaning, cameras, results, QR signs. The menu switches between City, Casatramway and Alsa |
| Admin | `/#/admin` | All companies, every report (decide, or give it to another company), cameras, rewards, team |

The start page is `/`. Libraries: React, Motion (animation), Lucide (icons), NumberFlow (moving numbers), canvas-confetti, Leaflet (maps). Animations stop for people who turned motion off on their phone.

## Trucks with GPS

Each company adds its own trucks on the "Trucks" screen. The closest free truck is sent to a new report by itself (`backend/app/trucks.py`). When one truck is free and several places wait, the trained policy chooses its next stop. A truck is free again only when its place is accepted as clean.

A position comes from the driver's phone ("Cleaning", "Share this phone's GPS", which needs HTTPS or localhost), or from a GPS device:

```
POST /api/trucks/3/gps
X-Truck-Key: the key shown once when the truck was added
{"lat": 33.57, "lon": -7.62}
```

A position older than 30 minutes is not trusted, and that truck is not sent. Without a fleet, "Add two mock trucks" gives two trucks with an **invented GPS**, always labeled, that drive in straight lines 10 times faster than real ones. Every company uses the same example depot for now.

## Monthly results

The "Results" screen shows one month of one company: reported and cleaned places, time to clean, late urgent places, places reported most often, and who confirmed the cleanups. "Print or save as PDF" gives a one-page report. Simulated reports are counted, and the page says how many there are. "Late" means urgent (risk 60 or more) for more than 24 hours, which is our assumption (`backend/app/summary.py`).

## QR codes and free rides

- **QR codes:** Company side, choose Casatramway or Alsa, then "QR signs". Open the app with its public address first, or set `PUBLIC_URL`, because a phone cannot open `localhost`.
- **Points:** 30 for a report and 2 for confirming one, counted only when the place is clean. No points when a camera found it first. At most 5 rewarded reports per day, and one per stop per day.
- **Free ride:** 90 points give a one-use ticket with a QR code for the inspector. At most 100 tickets per company every 30 days. These numbers are examples, in `backend/app/rewards.py`, and the tickets are not valid on real vehicles.
- **Limits:** 10 reports per phone and per hour, and 60 photos per address every 10 minutes (`backend/app/limits.py`).
- **Dangerous waste:** when the AI sees no waste, a person decides before a truck leaves, also when "dangerous" is ticked.
- Points belong to a secret kept on the phone, not to a nickname. Anyone holding a ticket's code can use it up, unless an admin account exists.

## Camera mode

A camera reports waste by itself and confirms when it is gone. Keep the server running, then:

```
python edge/camera.py --place tram-la-resistance --demo --show
```

`--demo` checks every second and waits 10 seconds to be sure. Without it, the camera checks once per minute and waits 10 minutes. `--source` accepts a webcam number, a video, an `rtsp://` address or a folder of photos.

- Images are analyzed on the device. A photo is sent only when waste is confirmed or gone, with the people found by the AI blurred. Blurring can miss someone, so it does not replace a legal check (Law 09-08, CNDP).
- A blocked or moved camera never counts as a cleanup: a person must check.
- Set the same `CAMERA_KEY` on the server and the camera before using the app on a network or a public link. Without it, only a camera on the server's own computer is accepted.
- Not measured yet: cameras looking from above, night images, the inside of vehicles, and small computers such as a Raspberry Pi.

## WhatsApp

Citizens can report without installing anything (`backend/app/whatsapp.py`, in French): send a photo, then the position or the name of a stop, then *OUI* (or *DANGER* for dangerous waste). *statut* shows the person's own reports, *points* their points, *billet tram* a free ride.

It works through Twilio:

1. Put the server on a public https address and set `PUBLIC_URL` to it.
2. Set `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN` from the Twilio console. Until all three are set, the bot is closed.
3. In Twilio's WhatsApp sandbox, set "When a message comes in" to `https://your-address/api/whatsapp`, method POST.

- Every message must carry Twilio's signature, so nobody can write in another person's name.
- Phone numbers are not stored, only a fingerprint made with the key in `whatsapp.key` (in the data folder). Losing that file separates people from their points.
- Photos are fetched from our own Twilio account only. Twilio keeps its own copy of messages and photos.
- **Tested with simulated Twilio messages, not yet with a real Twilio account.**

## Before a public link

Set these on the server, then start it. Keep the values out of git.

- **Create the admin account first.** Open `/#/admin` on the server's own computer. Until it exists, every space is open, which is only right for a demo on your own computer. After it, the admin invites employees from the "Team" screen. Each one gets a link that works once, for 7 days, and only opens their own company.
- `CAMERA_KEY`, for the cameras.
- `PUBLIC_URL`, for the QR codes and WhatsApp.

People found by the AI are blurred in every photo before it is kept. It can miss someone. If the blurring does not work, the photo is refused.

Citizens can report without an account. Registering keeps their points when they change phones. Passwords are stored as scrypt hashes. Not there yet: a "forgot password" email and a check that an email address is real, because both need an email service.

Run the tests with `python -m pytest backend/tests`.

Training on Modal needs your own login: `pip install modal`, then `modal setup`. Copy `.env.example` to `.env` only if you need the Modal proxy keys. Never commit `.env`.

## Routing AI (track B)

The offline experiment is separate from the web app. Run commands from the repository root:

```
pip install -r ml/routing/requirements.txt
python -m ml.routing.train --episodes 1024 --jobs 12 --trucks 2 --batch-size 32 --learning-rate 0.003 --validation-cities 8 --validation-every 64 --imitation-episodes 256 --imitation-epochs 3 --entropy 0.01 --curriculum --output data/routing/policy.pt
python -m ml.routing.evaluate --checkpoint data/routing/policy.pt --cities 20 --jobs 8 --trucks 2 --output data/routing/results_j8.json
python -m ml.routing.evaluate --checkpoint data/routing/policy.pt --cities 20 --jobs 12 --trucks 2 --output data/routing/results_j12.json
python -m pytest ml/routing/tests -q
```

The event-driven simulator releases new reports while trucks travel. Dispatch decisions use only released, unassigned jobs; an in-progress trip cannot be changed. Each job must fit an empty truck, capacity is enforced, and all jobs must be collected. Empty queues wait for new reports. Trucks return to the depot to unload and at the end. Depot unloading takes zero additional time in this simulation; collection time and truck speed use the backend configuration.

All methods share the measured objective: distance in kilometres plus `WAIT_WEIGHT` times urgency-weighted hours from report release to arrival. Distances are straight lines multiplied by the backend road factor, not real road routes; loads and cities are simulated. The comparison evaluates nearest-stop, the current planner's rolling-horizon adaptation, OR-Tools, and a trained attention policy. Per-method planning objectives and assumptions are included in the evaluation output; do not equate a surrogate solver objective with the final common simulator cost.

Training first behavior-clones the nearest-stop expert on released jobs only, then fine-tunes with REINFORCE using per-step return-to-go advantages (sampled suffix cost minus greedy suffix cost), a decaying entropy bonus, and cosine LR decay. `--curriculum` samples 6–12 jobs and 1–2 trucks per episode (capped by `--jobs`/`--trucks`); validation and checkpoint selection always use the fixed `--jobs`/`--trucks` regime. The action features include explicit travel time, immediate objective delta, remaining capacity after the action, and unload-delay risk.

Training and evaluation use disjoint scenario seeds. Checkpoints (format v2; retrain older checkpoints) and raw per-city evaluation results go under ignored `data/routing/`; share those artifacts separately if teammates need to reproduce a trained policy. The "Truck route" screen keeps the existing planner.

**First version.** The policy above only reached parity with nearest-stop (on 900 unseen cities, between +0.1% and +0.5% cost).

**Current version.** `ml/routing/guided.py` starts from our planner and learns by playing several next stops to the end of the day. On 300 unseen simulated cities per setting it costs 4 to 11% less than our planner. It drives the "Live demo" screen, and the weights are in `ml/weights/routing.pt`. Full numbers and limits: [ml/routing/RESULTS.md](ml/routing/RESULTS.md).

```
python -m ml.routing.guided --cities 1500 --rounds 2
python -m ml.routing.compare --cities 300
```

## License and credits

The code is here to read; it has no open-source license yet. These parts keep their own licenses:

- Ultralytics YOLO, including `ml/weights/people.pt` (their standard YOLOv8n): AGPL-3.0, or a paid license. This matters if the app is ever distributed as closed source.
- GBS dataset by Liwen Yang, [Zenodo 14711706](https://zenodo.org/records/14711706): CC BY 4.0.
- Map data: OpenStreetMap contributors, ODbL.
