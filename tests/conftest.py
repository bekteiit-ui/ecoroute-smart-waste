import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TEST_DB = ROOT / "test_ecoroute.db"
if TEST_DB.exists():
    TEST_DB.unlink()

# Testler internete çıkmaz: Overpass/OSRM yerine yedek veri ve yedek rota kullanılır
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["DISABLE_OVERPASS"] = "1"
os.environ["DISABLE_OSRM"] = "1"
os.environ["SECRET_KEY"] = "test-secret"
os.environ["PUBLIC_BASE_URL"] = "https://ecoroute.test"
os.environ["QR_RATE_LIMIT"] = "1000"
os.environ["LOGIN_RATE_LIMIT"] = "1000"
os.environ["SENSOR_API_KEY"] = "test-sensor-key"
