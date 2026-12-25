import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.getenv("HOUMTI_DATA", ROOT / "data" / "app"))
PHOTOS = DATA / "photos"
DB = DATA / "houmti.db"
WEIGHTS = Path(os.getenv("HOUMTI_WEIGHTS", ROOT / "ml" / "weights" / "bins.pt"))
PEOPLE_WEIGHTS = ROOT / "ml" / "weights" / "people.pt"
NATURE = ROOT / "backend" / "geo" / "nature.json"
PLACES = ROOT / "backend" / "geo" / "places.json"

# Address printed in QR codes, for example https://houmti.example. Empty: the address used to open the page.
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")

# Cameras send this key. Without one, only a camera on this same computer is accepted.
CAMERA_KEY = os.getenv("CAMERA_KEY", "")

# WhatsApp through Twilio. It stays closed until both are set, and PUBLIC_URL too.
TWILIO_ACCOUNT = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")

# Demo city. To change it, set these and run: python backend/geo/fetch_nature.py
CITY = os.getenv("CITY_NAME", "Casablanca")
CITY_LAT = float(os.getenv("CITY_LAT", "33.5700"))
CITY_LON = float(os.getenv("CITY_LON", "-7.6050"))

TRUCKS = int(os.getenv("TRUCKS", "2"))
TRUCK_CAPACITY_KG = 600
TRUCK_SPEED_KMH = 25
STOP_MINUTES = 6
