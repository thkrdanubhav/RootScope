"""Prepare project-local resources and serve RootScope on loopback."""

import argparse
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.request import urlopen

from data.collect import OUTPUT, collect
from investigator.generation import HOST, MODEL, ready
from investigator.index import LOCAL, build
from investigator.metrics import TABLES

ROOT = Path(__file__).resolve().parent
URL = "http://127.0.0.1:8000"


def online(url):
    try:
        with urlopen(url, timeout=1) as response:
            return response.status == 200
    except OSError:
        return False


def start():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prepare", action="store_true", help="Build and verify assets, then exit"
    )
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    os.chdir(ROOT)
    if not (OUTPUT / "profile.json").exists() or any(
        not (OUTPUT / f"{table}.parquet").exists() for table in TABLES.split()
    ):
        collect()
    print("Review index", build(), flush=True)
    env = dict(
        os.environ,
        OLLAMA_MODELS=str(LOCAL / "models"),
        OLLAMA_HOST=HOST.split("//")[1],
        OLLAMA_NO_CLOUD="1",
        OLLAMA_NUM_PARALLEL="1",
    )
    engine = None
    web = None
    try:
        if not online(HOST + "/api/tags"):
            if not shutil.which("ollama"):
                raise SystemExit(
                    "Install Ollama to run the local investigation engine."
                )
            engine = subprocess.Popen(
                ["ollama", "serve"],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            for _ in range(90):
                if online(HOST + "/api/tags"):
                    break
                if engine.poll() is not None:
                    raise RuntimeError("The local model service could not start.")
                time.sleep(0.5)
        if not ready():
            for _ in range(3):
                if (
                    subprocess.run(
                        ["ollama", "pull", MODEL], check=False, env=env
                    ).returncode
                    == 0
                    and ready()
                ):
                    break
            if not ready():
                raise SystemExit(
                    "Could not prepare the local model. Check the network and rerun."
                )
        print("Local investigation engine ready.", flush=True)
        if args.prepare:
            return
        if not online(URL + "/health"):
            web = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "backend.app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8000",
                ]
            )
            for _ in range(80):
                if online(URL + "/health"):
                    break
                if web.poll() is not None:
                    raise RuntimeError("Could not bind the web server to port 8000.")
                time.sleep(0.25)
        if not online(URL + "/health"):
            raise RuntimeError("The web server did not start.")
        print(f"Open {URL} • Press Control+C to stop.", flush=True)
        if not args.no_browser:
            webbrowser.open(URL)
        if web:
            web.wait()
        elif engine:
            engine.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for child in (web, engine):
            if child and child.poll() is None:
                child.terminate()
                child.wait(timeout=15)


if __name__ == "__main__":
    start()
