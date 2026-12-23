"""Hostile input for every path of the API; every answer has to be a deliberate one.

The app is started in this process with real data, every parameter and body field gets every
value of a list that has broken programs before, and random combinations of them. A 5xx, an
answer without `error_code`, or an answer that is no valid JSON is a mistake.

    python scripts/fuzz_api.py [ROUNDS] [SEED]            SQLite
    PHANTOM_TEST_POSTGRES=... python scripts/fuzz_api.py   PostgreSQL
"""

# ruff: noqa: E501  - lists of values read better in long lines
from __future__ import annotations

import json
import logging
import os
import random
import re
import sys
import tempfile
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

import yaml
from fastapi.testclient import TestClient

from phantom_core.api.app import create_app
from phantom_core.api.auth import KeyStore, Role

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "data" / "samples"

TEXTS = [
    "", " ", "\x00", "a\x00b", "\ud800", "\u202e", "é", "🙂" * 50, "x" * 5000, "../../etc/passwd", "/",
    "/etc/passwd", "C:\\x", "\\\\host\\share", "CON", "~", "'", "' OR 1=1 --", '"', "%", "%00", "%zz", "{}", "[]",
    "null", "NaN", "-1", "0", "1e999", "99999999999999999999999", "<script>", "\r\nX: y", "data", ".",
    "data/samples", "data/samples/demo.json/x", "data/samples/demo.json", "2026-01-01T00:00:00",
    "2026-01-01T00:00:00Z", "0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-14:00", "+03:00", "+99:99",
]  # fmt: skip
VALUES: list[Any] = [
    *TEXTS, None, True, 0, -1, 1, 3, 2**31, 2**63, 2**70, -(2**70), 0.5, 1e308, [], {}, [[]],
    {"a": 1}, ["x"], [None] * 50,
]  # fmt: skip
QUERY = {
    "/api/v1/runs": ["limit"],
    "/api/v1/runs/diff": ["a", "b"],
    "/api/v1/analyses/{run_id}/findings": ["min_score", "level"],
    "/api/v1/analyses/{run_id}/findings/{finding_id}/evidence": ["limit"],
    "/api/v1/analyses/{run_id}/report": ["format"],
    "/api/v1/audit": ["limit", "before", "action"],
    "/api/v1/audit/verify": ["anchor"],
}


class Fuzzer:
    def __init__(self, client: TestClient, run_id: str, finding_id: str) -> None:
        self.client = client
        self.ids = {"run_id": run_id, "finding_id": finding_id}
        self.seen: Counter[int] = Counter()
        self.problems: dict[str, str] = {}

    def send(self, method: str, url: str, body: Any = None, raw: bytes | None = None) -> None:
        content = raw
        if raw is None and body is not None:
            content = json.dumps(body).encode()  # lone surrogates and NaN pass as they are
        try:
            answer = self.client.request(
                method, url, content=content, headers={"content-type": "application/json"}
            )
        except Exception as exc:  # noqa: BLE001 - the app let something through
            self.note(method, url, content, f"{type(exc).__name__}: {exc}"[:160])
            return
        self.seen[answer.status_code] += 1
        kind = answer.headers.get("content-type", "")
        if answer.status_code >= 500:
            self.note(method, url, content, f"{answer.status_code} {answer.text[:120]}")
        elif "json" in kind:
            try:
                data = json.loads(answer.content, parse_constant=lambda _: 1 / 0)
            except (ValueError, ZeroDivisionError):
                self.note(method, url, content, "the answer is no valid JSON")
                return
            if answer.status_code >= 400 and not (isinstance(data, dict) and data.get("error_code")):
                self.note(method, url, content, f"{answer.status_code} without error_code: {data}"[:160])
        elif answer.status_code >= 400 and "/api/" in url:
            self.note(method, url, content, f"{answer.status_code} is {kind}, not JSON")

    def note(self, method: str, url: str, content: bytes | None, what: str) -> None:
        example = f"{method} {url[:150]} {(content or b'')[:150]!r}\n      {what}"
        # One example for each way of going wrong on each path.
        last = re.sub(r"[^/]*[0-9%][^/]*", "?", url.split("?")[0])
        self.problems.setdefault(f"{method} {last} {what[:30]}", example)

    # ---- what is sent ------------------------------------------------------

    def paths(self) -> list[tuple[str, str]]:
        found = []
        for path, item in self.client.get("/openapi.json").json()["paths"].items():
            found += [(method.upper(), path) for method in item]
        return [*found, ("GET", "/metrics"), ("GET", "/dashboard"), ("GET", "/nothing")]

    def systematically(self) -> None:
        for method, path in self.paths():
            good = path.format(**self.ids)
            self.send(method, good)
            for name in self.ids:
                if "{" + name + "}" in path:
                    for text in TEXTS:
                        ids = {**self.ids, name: quote(text, safe="", errors="surrogatepass")}
                        self.send(method, path.format(**ids))
            for name in QUERY.get(path, []):
                for text in TEXTS:
                    self.send(method, f"{good}?{name}={quote(text, errors='surrogatepass')}")
        for value in VALUES:
            self.send("POST", "/api/v1/analyses", value)
            for field in ("type", "path", "year", "tz"):
                base = {"type": "sshd", "path": "data/samples/auth_rfc3164.log", "year": 2025, "tz": "UTC"}
                self.send("POST", "/api/v1/analyses", {"source": {**base, field: value}})
            for name in ("reference_time", "config_overrides", "unknown"):
                self.analysis({name: value})
            for key in ("correlation.window_seconds", "risk.levels.low", "assets.criticality.x"):
                self.analysis({"config_overrides": {key: value}})
            self.decision({"verdict": value})
            self.decision({"verdict": "open", "note": value})
        for key in TEXTS:
            self.analysis({"config_overrides": {key: 5}})
            self.analysis({"config_overrides": {f"risk.rule_priors.{key}": 5}})
        for raw in (b"", b"{", b"\xff\xfe", b"NaN", b'{"a":' * 3000, b"[" * 100_000, b'"' + b"x" * 3_000_000):
            self.send("POST", "/api/v1/analyses", raw=raw)

    def analysis(self, extra: dict[str, Any]) -> None:
        source = {"type": "csv", "path": "data/samples/acceptance.csv"}
        self.send("POST", "/api/v1/analyses", {"source": source, **extra})

    def decision(self, body: dict[str, Any]) -> None:
        path = "/api/v1/analyses/{run_id}/findings/{finding_id}/decisions"
        self.send("POST", path.format(**self.ids), body)

    def randomly(self, rounds: int, rng: random.Random) -> None:
        paths = self.paths()
        for _ in range(rounds):
            method, path = rng.choice(paths)
            ids = {
                name: value if rng.random() < 0.8
                else quote(rng.choice(TEXTS), safe="", errors="surrogatepass")
                for name, value in self.ids.items()
            }  # fmt: skip
            names = [n for n in QUERY.get(path, ["x"]) if rng.random() < 0.7]
            query = "&".join(f"{n}={quote(rng.choice(TEXTS), errors='surrogatepass')}" for n in names)
            body: Any = None
            if method == "POST":
                body = {
                    "source": {
                        "type": rng.choice(["csv", "json", "sshd"]), "path": rng.choice(TEXTS),
                        "year": rng.choice(VALUES), "tz": rng.choice(VALUES),
                    },
                    "reference_time": rng.choice(TEXTS), "verdict": "open", "note": rng.choice(TEXTS),
                }  # fmt: skip
            self.send(method, path.format(**ids) + (f"?{query}" if query else ""), body)


    def accepted_jobs(self) -> None:
        """A 202 is a promise: every job has to end, and not by an unexpected error."""
        for _ in range(600):
            runs = self.client.get("/api/v1/runs?limit=500").json()["runs"]
            if all(run["status"] in ("completed", "failed") for run in runs):
                break
            time.sleep(0.1)
        for run in runs:
            if run["status"] not in ("completed", "failed"):
                self.problems[run["run_id"]] = f"job {run['run_id']} never ended: {run['status']}"
            elif run.get("error_code") == "INTERNAL_ERROR":
                what = run.get("error_message")
                self.problems[f"job {what}"] = f"job {run['run_id']} ended with {what}"


def database(folder: str) -> str:
    server = os.environ.get("PHANTOM_TEST_POSTGRES")
    if not server:
        return f"{folder}/fuzz.db"
    import psycopg

    name = f"phantom_fuzz_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
    return urlunsplit(urlsplit(server)._replace(path=f"/{name}"))


def main() -> None:
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 2026)
    logging.disable(logging.CRITICAL)
    os.chdir(ROOT)
    settings = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    problems = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for keys in (False, True):
            store = database(folder)
            app = create_app(settings, store, auth_enabled=keys)
            headers = {}
            if keys:
                headers = {"Authorization": f"Bearer {KeyStore(store).create('fuzz', Role.ADMIN)[1]}"}
            with TestClient(
                app, base_url="http://127.0.0.1", headers=headers, raise_server_exceptions=False
            ) as client:
                source = {"type": "json", "path": "data/samples/demo.json"}
                run_id = client.post("/api/v1/analyses", json={"source": source}).json()["run_id"]
                url = f"/api/v1/analyses/{run_id}/findings"
                while not (found := client.get(url).json().get("findings")):
                    time.sleep(0.05)
                fuzzer = Fuzzer(client, run_id, found[0]["finding_id"])
                fuzzer.systematically()
                fuzzer.randomly(rounds, rng)
                fuzzer.accepted_jobs()
                assert client.get("/api/v1/health").status_code == 200, "the service is gone"
            print(f"keys {'on' if keys else 'off'}: {sum(fuzzer.seen.values())} answers, "
                  + ", ".join(f"{n} x {code}" for code, n in sorted(fuzzer.seen.items())))
            for example in fuzzer.problems.values():
                print(f"  - {example}")
            problems += len(fuzzer.problems)
    print(f"{problems} kinds of mistakes")
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
