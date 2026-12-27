import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# The example of an owner's project has its own tests. They run inside its sealed container, started by test_project.py.
collect_ignore = ["own_project"]
