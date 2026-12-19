import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from musedashcustom.demo import synthesize as synthesize

if __name__ == "__main__":
    synthesize(Path("Orbit.wav"))
