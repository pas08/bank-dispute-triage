from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
for folder in ("app", "ml", "pipeline", "scripts"):
    sys.path.insert(0, str(ROOT / folder))
