import sys
from pathlib import Path
root = Path(sys.argv[1])
sys.path.insert(0, str(root))
import app_engine
app_engine.start_server(int(sys.argv[2]), root, {"title": "Bobby's Case File"})
