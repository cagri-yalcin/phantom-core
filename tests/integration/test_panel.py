"""Web panel: serving, security headers, the source allow-list and XSS hygiene."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from phantom_core.api.app import STATIC_DIR, create_app
from phantom_core.api.sources import SourcePolicy
from phantom_core.domain.errors import SourceForbiddenError, SourceUnreadableError
from tests.conftest import SAMPLES

pytestmark = pytest.mark.integration


@pytest.fixture
def client(settings: dict[str, Any], database: Path) -> Any:
    with TestClient(
        create_app(settings, database, allowed_source_dirs=[SAMPLES]),
        base_url="http://127.0.0.1",
    ) as test_client:
        yield test_client


# ------------------------------------------------------------------ serving


def test_root_redirects_to_the_dashboard(client: Any) -> None:
    response = client.get("/", follow_redirects=False)
    assert response.status_code in (302, 307)
    assert response.headers["location"] == "/dashboard"


def test_dashboard_is_served(client: Any) -> None:
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Phantom Core" in response.text


@pytest.mark.parametrize("asset", ["app.js", "style.css"])
def test_static_assets_are_served(client: Any, asset: str) -> None:
    assert client.get(f"/static/{asset}").status_code == 200


def test_panel_loads_nothing_from_another_origin() -> None:
    """The CSP forbids it anyway; this keeps the HTML honest about it."""
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"""(src|href)=["']https?://""", html)


# ------------------------------------------------------------- headers


@pytest.mark.parametrize("path", ["/dashboard", "/api/v1/health", "/static/app.js"])
def test_security_headers_are_present(client: Any, path: str) -> None:
    headers = client.get(path).headers
    csp = headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp
    assert "frame-ancestors 'none'" in csp
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"


def test_api_docs_keep_working(client: Any) -> None:
    """The interactive docs load from a CDN and are deliberately exempt."""
    response = client.get("/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers


# --------------------------------------------------------- source policy


def test_sources_endpoint_lists_the_samples(client: Any) -> None:
    paths = {s["path"] for s in client.get("/api/v1/sources").json()["sources"]}
    assert any(p.endswith("acceptance.csv") for p in paths)
    assert any(p.endswith("demo.json") for p in paths)


def test_a_path_outside_the_allow_list_is_forbidden(client: Any, tmp_path: Path) -> None:
    outside = tmp_path / "events.csv"
    outside.write_text("event_id\n", encoding="utf-8")
    response = client.post(
        "/api/v1/analyses", json={"source": {"type": "csv", "path": str(outside)}}
    )
    assert response.status_code == 403
    body = response.json()
    assert body["error_code"] == "SOURCE_FORBIDDEN"
    assert str(tmp_path) not in body["message"], "the error must not echo server paths"


def test_traversal_out_of_an_allowed_directory_is_refused(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    secret = tmp_path / "secret.csv"
    secret.write_text("x\n", encoding="utf-8")
    policy = SourcePolicy([allowed])
    with pytest.raises(SourceForbiddenError):
        policy.resolve(str(allowed / ".." / "secret.csv"))


def test_a_symlink_pointing_outward_is_refused(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    secret = tmp_path / "secret.csv"
    secret.write_text("x\n", encoding="utf-8")
    link = allowed / "innocent.csv"
    try:
        link.symlink_to(secret)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available on this platform")

    policy = SourcePolicy([allowed])
    with pytest.raises(SourceForbiddenError):
        policy.resolve(str(link))
    assert all("innocent" not in s["path"] for s in policy.list_sources())


def test_a_missing_file_inside_the_allow_list_is_unreadable_not_forbidden(
    tmp_path: Path,
) -> None:
    policy = SourcePolicy([tmp_path])
    with pytest.raises(SourceUnreadableError):
        policy.resolve(str(tmp_path / "absent.csv"))


def test_nonexistent_allowed_directories_are_ignored(tmp_path: Path) -> None:
    policy = SourcePolicy([tmp_path / "does-not-exist"])
    assert list(policy.roots) == []
    with pytest.raises(SourceForbiddenError):
        policy.resolve(str(tmp_path / "anything.csv"))


# ---------------------------------------------------------- XSS hygiene


def test_panel_script_never_parses_data_as_html() -> None:
    """Event fields are attacker-influenced; the panel must treat them as text.

    Banning the HTML-parsing sinks outright is cruder than a full taint analysis
    and much harder to get wrong.
    """
    script = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    code = "\n".join(
        line for line in script.splitlines() if not line.lstrip().startswith("//")
    )
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert sink not in code, f"app.js uses {sink}"


def test_hostile_event_fields_come_back_as_inert_json(
    settings: dict[str, Any], database: Path, tmp_path: Path
) -> None:
    """The API returns the payload verbatim as JSON data; rendering is the panel's job."""
    payload = '<img src=x onerror=alert(1)>'
    hostile = tmp_path / "hostile.csv"
    rows = ["event_id,timestamp,source,asset_id,event_type,severity,actor"]
    rows += [
        f"H{i},2026-01-01T10:0{i}:00Z,auth,LAB-01,login_failed,2,{payload}" for i in range(3)
    ]
    hostile.write_text("\n".join(rows) + "\n", encoding="utf-8")

    app = create_app(settings, database, allowed_source_dirs=[tmp_path])
    with TestClient(app, base_url="http://127.0.0.1") as local:
        run_id = local.post(
            "/api/v1/analyses", json={"source": {"type": "csv", "path": str(hostile)}}
        ).json()["run_id"]
        for _ in range(100):
            if local.get(f"/api/v1/analyses/{run_id}").json().get("status") == "completed":
                break
            time.sleep(0.05)
        response = local.get(f"/api/v1/analyses/{run_id}/findings")

    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert payload in response.json()["findings"][0]["title"]


def test_hidden_key_form_really_disappears() -> None:
    """AIL-025: `display: flex` on .key-form beat the hidden attribute, so the
    key prompt stayed on screen after a successful login."""
    from phantom_core.api.app import STATIC_DIR

    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
    assert ".key-form[hidden] { display: none; }" in css

