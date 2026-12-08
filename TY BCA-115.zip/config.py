import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.environ.get("RSS_READER_DATABASE", BASE_DIR / "database" / "rss_reader.db"))
SECRET_KEY = os.environ.get("RSS_READER_SECRET_KEY", "change-this-development-secret-key")
REQUEST_TIMEOUT = (5, 15)
MAX_REDIRECTS = 0
