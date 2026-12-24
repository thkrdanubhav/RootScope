# Lesson 1 — Follow a request

**Goal** — Explain how typing a URL in a browser runs a Python function. By the end, you should be able to predict what happens if you change the URL or the returned data.

## 1. Start with the environment

From the RootScope folder, run the following.

```sh
uv run python -c "import sys; print(sys.executable)"
```

Look for `.venv/bin/python` at the end. This interpreter uses the packages installed for RootScope. A different project can use different versions of the same packages.

| File | What it controls |
| --- | --- |
| `.python-version` | The Python version uv should look for |
| `pyproject.toml` | The packages we need, development tools and their settings |
| `uv.lock` | The exact versions uv resolved, including packages our dependencies use |
| `.gitignore` | Local files, caches and secrets that Git should leave out |

Keep the lockfile in Git. If you delete the local environment, `uv sync --locked` rebuilds it from the recorded versions.

## 2. Trace the request

Open [main.py](../backend/app/main.py). The command in the [README](../README.md) starts Uvicorn, a server that listens for HTTP requests. In `backend.app.main:app`, the part before the colon identifies the Python module. The part after it names the FastAPI object inside that module.

1. Your browser sends a GET request to [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health). The address points back to your computer. The port is 8000 and the path is `/health`.
2. Uvicorn receives the request and hands it to FastAPI.
3. The line `@app.get("/health")` registers the function below it for this method and path.
4. FastAPI calls `health()`. The return annotation `dict[str, str]` describes a dictionary whose keys and values are strings.
5. FastAPI converts the dictionary to JSON and sends it back with HTTP status 200, which means the request succeeded.

This check only proves the API can respond. The workspace at the site root is served by the static file mount at the bottom of the same Python file.

## 3. Test a prediction

With the server running, try both requests in another terminal.

```sh
curl -i http://127.0.0.1:8000/health
curl -i http://127.0.0.1:8000/heal
```

The first should return 200. The second should return 404 because the app has no route for `/heal`. A 404 means the server answered. A connection error means the client could not reach the server at all.

## 4. Make a test fail on purpose

Read [test_health.py](../backend/tests/test_health.py). TestClient sends a request straight to the app in memory, so the test can run even when Uvicorn is stopped. The two assertions check the HTTP status and the exact JSON body.

1. Run `uv run python -m pytest -q` and confirm the test passes.
2. Temporarily change the returned status in `main.py` from `"ok"` to `"ready"`. Save the file.
3. Restart the launcher and refresh the browser. Predict which assertion will fail and run the test again.
4. Restore `"ok"` and confirm the test passes again.

**Why this matters for evidence** — A request can succeed while its answer is wrong. Later we will test whether the investigator found the correct cause and whether the cited evidence supports it.

## Next

Open the [fictional payment incident](examples/payment-incident.json) and follow citation 2. What can you still conclude if those payment logs disappear? Explore that question in [Lesson 2](02-evidence.md).
