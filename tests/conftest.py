import os, sys, pathlib, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
os.environ["REPLAY_DELAY"] = "0"
os.environ["RUNS_DIR"] = tempfile.mkdtemp(prefix="ms_runs_")      # tests never touch the real runs/ folder
