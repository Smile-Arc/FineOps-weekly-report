"""Default unittest discovery never touches the user's production data directory."""
import atexit
import os
import tempfile

_state = tempfile.TemporaryDirectory(prefix="FineOps-tests-")
os.environ["FINEOPS_DATA_DIR"] = _state.name
for name in ("FINOPS_HOST", "FINOPS_USERNAME", "FINOPS_PASSWORD"):
    os.environ.pop(name, None)
atexit.register(_state.cleanup)
