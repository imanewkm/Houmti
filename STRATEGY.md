# Houmti: competitive positioning and strategy

Recommendation synthesized from the two external studies (`analyse_concurrentielle_application_proprete_urbaine.pdf` and `Étude Stratégique et Analyse Concurrentielle.pdf`) checked against what Houmti actually built and measured.

## 1. Bottom line

Houmti's real advantage is **closing the loop in one asset-light workflow** — report → detect & score → dispatch → verify cleanup → reward — without dedicated street sensors or truck hardware.

- **Use the 13-page citizen-app analysis as the base narrative.** It is honest about overlap with existing tools and flags unverified competitor claims instead of overpromising.
- **Do not repeat the 4-page B2G study's absolute claims.** Several of its headline selling points directly contradict our measured results and source code (Section 3).
- **Lead with the buyer we actually built for.** The codebase already separates spaces by operator (`city`, `tram`, `bus` in `backend/app/places.py`), routes stops by QR code, and caps reward liabilities (`backend/app/rewards.py`). Sell to **delegated operators and transport companies first**, municipalities second.

## 2. Where the product already goes beyond the studies

Both studies frame the product as a generic citizen-to-municipality reporting app. The implementation has sharper differentiators that neither study covers:

| Capability | Where it lives | Why it matters commercially |
|---|---|---|
| Multi-operator ownership by QR code or 25 m stop radius | `backend/app/places.py` | Automatically assigns responsibility between city, tram, and bus without manual ticket routing |
| Self-funded ride rewards with a hard monthly budget cap | `backend/app/rewards.py` | 90 pts = 1 free ride, capped at 100 tickets / company / 30 days; operators know max cost in advance, and points unlock only after cleanup |
| Fixed-camera mode (report + confirm cleanup, on-device person blur) | `edge/camera.py` | Turns existing station CCTV/webcams into zero-reward automated sensors, while blocking citizen points if a camera spotted the waste first |
| Monthly SLA & verification report per company | `backend/app/summary.py` | Tracks open/cleaned counts, median time to clean, urgent places late (>24 h), hotspots, and AI vs. human proof in a one-page PDF |

## 3. Claims to cut or rewrite (evidence vs. hype)

Never put a claim in a pitch or buyer deck that can be disproven by reading `backend/app/` or `ml/*/RESULTS.md`:

| Claim in the 4-page study | Actual state in Houmti | Say this instead |
|---|---|---|
| AI identifies waste **type** and material | Two-step waste-type model reached 24.7% mAP50 (73% precision on 15% of objects) and was **kept out of the app** (`ml/vision/RESULTS.md`) | AI detects overflowing bins and loose waste (92.5% mAP50 on GBS test photos); citizens can flag dangerous waste |
| Impact measured in **exact kg** | `load_kg = 10 + 140 * amount` (`backend/app/risk.py`) is an area-based heuristic, labelled *"estimate"* in the UI | Estimated load removed (kg), never billed as weighed tonnage |
| AI before/after **certifies** cleanup automatically | `backend/app/verify.py` auto-accepts **46%** of real cleanups, sends **35%** to a person, and auto-accepts **0.2%** of wrong-place photos (`ml/vision/RESULTS.md`) | Surroundings-based AI triage that catches wrong-place photos and escalates doubtful cases to a human reviewer |
| *"No competitor"* has before/after verification | The 13-page study already notes Litterbugs advertises before/after photos; public claims across competitors remain unverified | End-to-end integration from AI triage to surroundings-verified cleanup and gated rewards |
| Urgency score uses schools, drains, and weather | `backend/app/risk.py` uses amount, bin/loose/hazard type, distance to OSM water/green areas (`backend/geo/nature.json`), and wait hours | Nature-risk score (0–100) using transparent weights with full per-factor breakdown |
| Anti-fraud via EXIF inspection and 20 m agent geofencing | Neither exists; uploads strip EXIF for privacy (`backend/app/main.py`) | Privacy-first EXIF stripping, spatial duplicate merging, daily per-wallet and per-stop caps, and surroundings matching on cleanup |
| RL truck routing beats operations in the field | Planner-guided RL saves 4–11% vs. our planner on **simulated** cities (`ml/routing/RESULTS.md`); static Truck route screen still uses `optimize()` (`backend/app/routing.py`) | Live-dispatch RL outperforms our baseline by 4–11% in simulation; field trials with real road networks and traffic are next |

## 4. Competitive landscape and missing local layer

Both studies treat external solutions as pure rivals and miss the local reality. Note that competitor feature tables in both PDFs are public-source syntheses not independently audited here.

- **Citizen mapping apps** (Litterati, TrashOut, Clean Swell, Litterbugs, CleanSpot, SeeClickFix, FixMyStreet): strong on crowdsourced maps or civic 311 tickets, weak on closed-loop contractor accountability. Houmti wins here by tying citizen rewards to verified cleanup rather than report submission.
- **Industrial / IoT platforms** (Rubicon, Sensoneo, Recycleye): Recycleye is sorting-plant robotics (downstream, not a competitor). Rubicon (fleet cameras) and Sensoneo (bin sensors) are hardware-heavy — better treated as **future data sources** feeding Houmti's queue than direct rivals in budget-constrained cities.
- **The real local incumbent (missing from both studies):** informal WhatsApp groups, call centers, and spreadsheet SLA reporting used between municipalities, *gestion déléguée* waste contractors, and transit operators. Zero-friction intake and verifiable SLA dashboards are what displace those channels.

## 5. Recommended go-to-market

1. **Primary buyer — delegated operators & transit networks (B2B):** Transport operators (tram/bus examples already modeled) have concentrated foot traffic, clean stop boundaries (QR codes), existing CCTV/staff, and their own low-marginal-cost reward currency (free rides). Delegated municipal waste contractors have contractual SLA penalties and need proof of service. Both buy faster than city hall.
2. **Secondary buyer — municipalities (B2G):** Use the monthly company report (`backend/app/summary.py`) as an oversight dashboard over delegated cleanups once one operator pilot proves turnaround time.
3. **Citizen distribution — stay mobile-web + QR, add messaging intake:** Do not build native iOS/Android apps yet. A phone scanning a stop QR code already opens `/#/report?place=...`. The single highest-value addition from the 4-page study is a **WhatsApp/Telegram intake bot** feeding the same `/reports` pipeline, because it removes the last adoption friction in Morocco.
4. **Reward economics — operator-funded or local-sponsor-funded, never app-funded:** Keep the `TICKET_POINTS` / `MONTHLY_TICKETS` cap pattern for every reward partner so liability stays bounded.

## 6. Roadmap priorities (keep vs. cut)

| Priority | Action | Why |
|---|---|---|
| **Now (before pilots)** | Validate vision & cleanup verification on 20–30 local photos and 10 real before/after pairs | GBS and SIFT thresholds are only measured on Chinese/web datasets so far |
| **Now (before any public link)** | Create the admin account, set `CAMERA_KEY` and `PUBLIC_URL` | Accounts per employee replaced the shared PINs (`backend/app/accounts.py`); until the admin account exists, every space is open |
| **Next (high-value from studies)** | WhatsApp/Telegram reporting channel + clean-reference small-litter detection (`origin/litter-model`) | Solves citizen adoption friction and the small-litter gap observed in `ml/vision/RESULTS.md` |
| **Later (phase 2)** | Predictive hotspot map from historical reports; optional informal-collector dispatch for high-volume recyclables | Needs real multi-week history first; `backend/app/summary.py` already shows repeat spots |
| **Defer / cut** | Native mobile apps, IoT bin sensors, waste-material sorting in citizen flow, neighborhood leaderboards | High maintenance or low accuracy (24.7% mAP50) without solving the core loop |

## 7. Non-negotiable product rules

Keep this discipline:

- Label every simulated metric, fleet, or seeded report visibly on screen.
- Quote only metrics measured on held-out data or real pilot logs, stating conditions (simulated vs. field, GBS vs. local).
- Keep humans in the loop for doubtful cleanup verifications, moved/blocked cameras, and hazardous waste.
