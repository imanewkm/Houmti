import os
import sys
import tempfile
from pathlib import Path

os.environ["HOUMTI_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "edge"))
