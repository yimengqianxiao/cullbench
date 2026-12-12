import sys
from pathlib import Path

# 让 `pytest tests/` 在仓库根目录之外也能 import cull
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
