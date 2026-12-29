import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

env_path = BASE_DIR / '.env'
load_dotenv(dotenv_path=env_path)

home_env_path = Path.home() / ".aether" / ".env"
if home_env_path.exists():
    load_dotenv(dotenv_path=home_env_path, override=True)

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_TEXT_MODEL = "openai/gpt-oss-20b"
GROQ_COMMAND_MODEL = "openai/gpt-oss-120b"

GROQ_PRICES = {
    GROQ_TEXT_MODEL: (0.17, 0.36),
    GROQ_COMMAND_MODEL: (0.33, 0.71),
}

DB_PATH = Path.home() / ".aether" / "history.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

ASSETS_DIR = BASE_DIR / "ui" / "assets"
SOUNDS_DIR = ASSETS_DIR / "sounds"
AETHER_ICON_ICO = ASSETS_DIR / "aether_icon.ico"

AETHER_IDLE_MP4 = ASSETS_DIR / "Ideal Ani.mp4"
AETHER_READY_MP4 = ASSETS_DIR / "Ready Ani.mp4"
AETHER_PROCESSING_MP4 = ASSETS_DIR / "Processing Ani.mp4"
AETHER_ERROR_MP4 = ASSETS_DIR / "Error Ani.mp4"
