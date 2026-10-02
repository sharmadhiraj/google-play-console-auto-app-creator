import os
import tempfile

os.environ["APP_PUBLISHING_RUNS_DIR"] = tempfile.mkdtemp(prefix="app-publishing-test-runs-")
os.environ["APP_PUBLISHING_HOME"] = tempfile.mkdtemp(prefix="app-publishing-test-home-")
