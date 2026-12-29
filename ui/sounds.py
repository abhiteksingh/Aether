import winsound

from utils.config import SOUNDS_DIR

def play_sound(name: str):
    try:
        winsound.PlaySound(str(SOUNDS_DIR / f"{name}.wav"), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except RuntimeError as e:
        print(f"Playing a sound failed: {e}")
