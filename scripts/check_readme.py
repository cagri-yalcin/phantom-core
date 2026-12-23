"""Does what the README says work, for somebody who has only the README?

The repository is cloned into an empty folder, and every command in every
``bash`` block of README.md is run there, in the order in which it stands. A
command has to end with the exit code that the README promises. Placeholders
such as RUN_ID are filled in from what the commands before printed.

Afterwards the package is installed the ordinary way (no ``-e``, no extras) and
used from an empty folder, because that is where a clone hides what is missing.

    python scripts/check_readme.py [--keep]

What is not run here is listed with the reason; a new command is run unless
somebody writes a reason. Needs bash, git and the network (for pip).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")

#: Start of a command -> why it is not run here.
ELSEWHERE = {
    "docker compose": "the job 'docker build and smoke test' does it",
    "curl localhost:8000/api/v1/health": "belongs to docker compose; same job",
    "export POSTGRES_PASSWORD": "belongs to docker compose; same job",
    "phantom-core --db postgresql://": "the job 'same tests on PostgreSQL' does it",
    "python scripts/check_upgrade.py": "has a job of its own",
    "python scripts/check_readme.py": "this is it",
    "pytest --cov": "the jobs for the tests do it",
    "pytest -m": "the jobs for the tests do it",
}
#: Commands that are meant to end with something else than 0.
EXPECTED = {"--fail-on medium": 1}


def commands() -> list[tuple[int, str]]:
    """(line of the README, command) for everything in a bash block."""
    found = []
    for block in re.finditer(r"^```bash\n(.*?)^```", README, re.M | re.S):
        line = README[: block.start()].count("\n") + 2
        text = block.group(1)
        pending = ""
        start = line
        for offset, raw in enumerate(text.splitlines()):
            if not pending:
                start = line + offset
            code = re.sub(r"(^|\s+)#.*$", "", raw).rstrip()
            if code.endswith("\\"):
                pending += code[:-1] + " "
                continue
            if code := (pending + code).strip():
                found.append((start, code))
            pending = ""
    return found


class Reader:
    """Somebody who types what the README says."""

    def __init__(self, home: Path) -> None:
        self.home = home
        self.here = home
        self.env = {
            k: v for k, v in os.environ.items() if not k.startswith(("PHANTOM_", "PYTHON", "PIP_R"))
        }
        self.env["HOME"] = str(home)
        self.server: subprocess.Popen[bytes] | None = None
        self.key = self.key_id = self.job = ""

    # ---- what a person fills in ---------------------------------------------

    def output(self, command: str) -> str:
        return subprocess.run(
            ["bash", "-c", command], cwd=self.here, env=self.env, capture_output=True, text=True,
            check=False,
        ).stdout

    def fill_in(self, command: str) -> str:
        if any(name in command for name in ("RUN_", "FINDING_ID")):
            listing = self.output("phantom-core --db phantom.db runs")
            runs = re.findall(r"^(run-\w+)", listing, re.M)
            with_findings = [
                r for r in runs
                if "\n" in self.output(f"phantom-core --db phantom.db triage list {r}").strip()
            ] or runs
            listing = self.output(f"phantom-core --db phantom.db triage list {with_findings[0]}")
            finding = re.search(r"\b[0-9a-f]{16}\b", listing)
            command = command.replace("[FINDING_ID]", "").replace("RUN_A", runs[0])
            command = command.replace("RUN_B", runs[-1]).replace("RUN_ID", with_findings[0])
            command = command.replace("FINDING_ID", finding[0] if finding else "none")
        if "42:9f86" in command:
            verified = self.output("phantom-core --db phantom.db audit verify")
            head = re.search(r"head: (\S+)", verified)
            assert head is not None
            command = command.replace("42:9f86…", head[1])
        return (
            command.replace("7c1cf552d8a4", self.key_id)
            .replace("pck_…", self.key)
            .replace("job-...", self.job)
            .replace("/safe/", f"{self.home}/")
            .replace("https://github.com/cagri-yalcin/phantom-core.git", str(ROOT))
        )

    # ---- typing ----------------------------------------------------------------

    def type(self, command: str) -> tuple[int, str]:
        if re.search(r"\bserve\b", command):
            return self.serve(command)
        if command.startswith("cd "):
            self.here = self.here / command[3:]
            return (0 if self.here.is_dir() else 1), ""
        if "bin/activate" in command:
            command = command.partition("&&")[0]
            self.env["PATH"] = f"{self.here / '.venv/bin'}:{self.env['PATH']}"
            self.env["VIRTUAL_ENV"] = str(self.here / ".venv")
        done = subprocess.run(
            ["bash", "-c", command], cwd=self.here, env=self.env, capture_output=True, text=True,
            check=False, timeout=900,
        )
        if key := re.search(r"pck_([0-9a-f]+)_\S+", done.stdout):
            self.key, self.key_id = key[0], key[1]
        if job := re.search(r"job-\w+", done.stdout):
            self.job = job[0]
            time.sleep(3)
        code = done.returncode
        if command.startswith("curl") and '"error_code":"' in done.stdout:
            code = 1  # curl itself is content with any answer
        return code, done.stdout + done.stderr

    def serve(self, command: str) -> tuple[int, str]:
        self.stop()
        log = self.home / "serve.log"
        with log.open("wb") as out:
            self.server = subprocess.Popen(
                ["bash", "-c", f"exec {command}"], cwd=self.here, env=self.env, stdout=out,
                stderr=subprocess.STDOUT, start_new_session=True,
            )
        for _ in range(60):
            try:
                with urllib.request.urlopen("http://127.0.0.1:8000/dashboard", timeout=2) as page:
                    return (0 if b"Phantom Core" in page.read() else 1), ""
            except OSError:
                time.sleep(0.5)
            if self.server.poll() is not None:
                break
        return 1, log.read_text(encoding="utf-8", errors="replace")

    def stop(self) -> None:
        if self.server and self.server.poll() is None:
            os.killpg(self.server.pid, signal.SIGTERM)
            self.server.wait(20)
        self.server = None


def prepare(reader: Reader, command: str) -> None:
    """What the text around a command tells the reader to do first."""
    here = reader.here
    if re.search(r"\bevents\.(csv|json)\b", command) and not (here / "events.json").exists():
        shutil.copy(here / "data/samples/demo.json", here / "events.json")
        shutil.copy(here / "data/samples/acceptance.csv", here / "events.csv")
    if "--config my.yaml" in command:  # "put your rules into it"
        rules = re.search(r"^```yaml\n(custom_rules:.*?)^```", README, re.M | re.S)
        assert rules is not None
        with (here / "my.yaml").open("a", encoding="utf-8") as config:
            config.write("\n" + rules[1])


def away_from_the_clone(home: Path, clone: Path) -> list[tuple[str, bool, str]]:
    """The package alone, in a folder that holds one file with events."""
    reader = Reader(home)
    reader.here = home / "elsewhere"
    reader.here.mkdir()
    shutil.copy(clone / "data/samples/acceptance.csv", reader.here / "events.csv")
    results = []
    for command, wanted, says in (
        ("python3 -m venv .venv && source .venv/bin/activate", 0, ""),
        (f"pip install -q {clone}", 0, ""),
        ("phantom-core --version", 0, "phantom-core"),
        ("python -m phantom_core --version", 0, "phantom-core"),
        ("phantom-core --db x.db analyze events.csv", 0, "1 finding(s)"),
        ("phantom-core config > my.yaml", 0, ""),
        ("phantom-core --config my.yaml --db x.db analyze events.csv", 0, "1 finding(s)"),
        ("phantom-core --db x.db runs", 0, "completed"),  # one run: the same fingerprint
        ("phantom-core --db x.db analyze events.csv --report pdf --out r.pdf", 2,
         "pip install reportlab"),  # fmt: skip
        ("phantom-core --db x.db serve", 0, ""),
    ):
        code, output = reader.type(command)
        good = code == wanted and says in output
        if command.endswith("runs"):
            good = good and output.count("run-") == 1
        results.append((command.replace(str(clone), "CLONE"), good, output))
    reader.stop()
    return results


def main() -> int:
    keep = "--keep" in sys.argv
    home = Path(tempfile.mkdtemp(prefix="readme-"))
    reader = Reader(home)
    failed = ran = 0
    skipped: dict[str, str] = {}
    try:
        for line, written in commands():
            reason = next((r for start, r in ELSEWHERE.items() if written.startswith(start)), None)
            if reason or re.fullmatch(r"pytest", written):
                skipped[written] = reason or "the jobs for the tests do it"
                continue
            prepare(reader, written)
            command = reader.fill_in(written)
            started = time.monotonic()
            code, output = reader.type(command)
            wanted = next((c for part, c in EXPECTED.items() if part in written), 0)
            ran += 1
            good = code == wanted
            failed += not good
            seconds = time.monotonic() - started
            state = "ok    " if good else "FAILED"
            print(f"{state} {line:4}  {seconds:5.1f} s  {written}", flush=True)
            if not good:
                print(f"       ran: {command}\n       exit code {code}, not {wanted}")
                print("       " + output.strip()[-700:].replace("\n", "\n       "))
        reader.stop()
        for command, good, output in away_from_the_clone(home, reader.here):
            ran += 1
            failed += not good
            print(f"{'ok    ' if good else 'FAILED'} elsewhere     {command}")
            if not good:
                print("       " + output.strip()[-700:].replace("\n", "\n       "))
    finally:
        reader.stop()
        if keep:
            print(home)
        else:
            shutil.rmtree(home, ignore_errors=True)
    for command, reason in skipped.items():
        print(f"not run: {command}  ({reason})")
    print(json.dumps({"ran": ran, "failed": failed, "not_run": len(skipped)}))
    return 1 if failed or ran < 40 else 0


if __name__ == "__main__":
    raise SystemExit(main())
