"""Asks a running Prometheus and Grafana whether they really see Phantom Core.

Used in CI after docker-compose.monitoring.yml has started: the target must be
up, every alert loaded, every query of the dashboard must run, and Grafana must
have the dashboard.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

PROMETHEUS = "http://127.0.0.1:9090"
GRAFANA = "http://127.0.0.1:3000"
DASHBOARD = Path("deploy/monitoring/grafana/dashboards/phantom-core.json")


def get(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.load(response)


def query(expression: str) -> list[Any]:
    text = expression.replace("$__rate_interval", "1m")
    answer = get(f"{PROMETHEUS}/api/v1/query?{urllib.parse.urlencode({'query': text})}")
    result: list[Any] = answer["data"]["result"]
    return result


def wait_for(what: str, check: Any) -> None:
    for _ in range(60):
        try:
            if check():
                print("ok  ", what)
                return
        except OSError:
            pass
        time.sleep(2)
    sys.exit(f"FAILED {what}")


def main() -> None:
    wait_for("target is up", lambda: query('up{job="phantom-core"} == 1'))
    wait_for(
        "the analysis was scraped",
        lambda: query('phantom_core_analysis_jobs_total{status="completed"} >= 1'),
    )
    groups = get(f"{PROMETHEUS}/api/v1/rules")["data"]["groups"]
    rules = [rule["name"] for group in groups for rule in group["rules"]]
    print("ok  ", len(rules), "alerts loaded")
    assert len(rules) == 6
    panels = json.loads(DASHBOARD.read_text(encoding="utf-8"))["panels"]
    for panel in panels:
        for target in panel["targets"]:
            query(target["expr"])  # a bad query answers 400, which raises
    print("ok  ", len(panels), "panels, every query runs")
    wait_for(
        "Grafana has the dashboard",
        lambda: get(f"{GRAFANA}/api/dashboards/uid/phantom-core")["dashboard"]["title"]
        == "Phantom Core",
    )


if __name__ == "__main__":
    main()
