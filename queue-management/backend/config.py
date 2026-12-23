"""Settings, read from environment variables or a .env file next to run.py."""
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
except ImportError:
    pass

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
USING_DEFAULT_PASSWORD = ADMIN_PASSWORD == "admin123"
TOKEN_TTL_SECONDS = 12 * 3600

CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]

DATA_DIR = os.path.join(PROJECT_ROOT, "data")
FRONTEND_DIST = os.path.join(PROJECT_ROOT, "frontend", "dist")
HOSTED = os.environ.get("HOSTED", "") == "1"  # running on a server on the internet
CAMERA_KEY = os.environ.get("CAMERA_KEY", "")
KEEP_DAYS = int(os.environ.get("KEEP_DAYS", "90"))
MAX_VIEWERS = 300

ZONES_PATH = os.environ.get("ZONES_PATH", os.path.join(PROJECT_ROOT, "roi_config.json"))
AUTO_SIMULATE = os.environ.get("AUTO_SIMULATE", "") == "1"

if HOSTED and (USING_DEFAULT_PASSWORD or len(ADMIN_PASSWORD) < 10):
    raise SystemExit("Set ADMIN_PASSWORD to your own password of at least 10 characters before putting this online.")
