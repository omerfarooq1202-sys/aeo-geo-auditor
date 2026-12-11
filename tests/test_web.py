"""
Tests for the web interface (web.py).

Flask gives us a "test client": a pretend browser that sends requests straight to the app,
with no real server or internet. We also replace the real audit with a fake one,
so these tests are fast and always give the same answer.
"""

import json
import re
from pathlib import Path

import pytest

import auditor.web as web
from auditor.audit import AuditOutcome
from auditor.checks import run_all_checks
from auditor.fetcher import FetchResult
from auditor.parser import parse_html
from auditor.report import build_report, save_html, save_json


def fake_report(url="https://tea.example.com/"):
    html = "<html lang='en'><head><title>Tea</title></head><body><h1>Tea</h1><p>Hello.</p></body></html>"
    fetch = FetchResult(requested_url=url, final_url=url, status_code=200, content_type="text/html", html=html)
    page = parse_html(html, url)
    return build_report(fetch, page, None, run_all_checks(fetch, page, None))


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """A fresh app for each test: reports go to a temporary folder, and audits are faked."""
    web.app.config["REPORTS_DIR"] = tmp_path
    web.app.config["TESTING"] = True
    calls = []

    def fake_run_audit(url, visibility_log=None, reports_dir=None, progress=print):
        # Record what the app asked for, including whether the uploaded log existed at that moment.
        calls.append({"url": url, "log": visibility_log,
                      "log_existed": bool(visibility_log and Path(visibility_log).exists()),
                      "log_text": Path(visibility_log).read_text() if visibility_log else ""})
        report = fake_report(url)
        return AuditOutcome(report, save_html(report, reports_dir), save_json(report, reports_dir))

    monkeypatch.setattr(web, "run_audit", fake_run_audit)
    client = web.app.test_client()
    return client, calls, tmp_path


def token(client) -> str:
    """Load the home page like a browser would, and read the secret form token from it."""
    page = client.get("/").get_data(as_text=True)
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


# ---------- The home page ----------

def test_home_page_loads_with_empty_history(setup):
    client, _, _ = setup
    response = client.get("/")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Website address" in page
    assert "No audits yet" in page


def test_past_audits_are_listed_newest_first(setup):
    client, _, folder = setup
    save_json(fake_report("https://first.example.com/"), folder)
    report = fake_report("https://second.example.com/")
    report["audited_at"] = "2099-01-01T00:00:00+00:00"          # make this one clearly newest
    save_json(report, folder)
    page = client.get("/").get_data(as_text=True)
    assert page.index("second.example.com") < page.index("first.example.com")


def test_broken_json_files_are_skipped_not_crashing(setup):
    client, _, folder = setup
    (folder / "broken.json").write_text("{ not json", encoding="utf-8")
    assert client.get("/").status_code == 200


def test_site_names_are_escaped(setup):
    # A hostile site address must be shown as text, never run as code.
    client, _, folder = setup
    report = fake_report()
    report["final_url"] = "https://x.example.com/<script>alert(1)</script>"
    save_json(report, folder)
    page = client.get("/").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


# ---------- Running an audit ----------

def test_audit_runs_and_redirects_to_the_report(setup):
    client, calls, _ = setup
    response = client.post("/audit", data={"url": "tea.example.com", "csrf": token(client)})
    assert response.status_code == 302                         # 302 = "go to this other page"
    assert response.headers["Location"].startswith("/reports/tea.example.com_")
    assert calls[0]["url"] == "https://tea.example.com"        # https:// was added


def test_form_without_secret_token_is_rejected(setup):
    client, calls, _ = setup
    client.get("/")
    response = client.post("/audit", data={"url": "tea.example.com"})
    assert response.status_code == 400
    assert calls == []                                          # no audit was run


def test_form_with_wrong_token_is_rejected(setup):
    client, calls, _ = setup
    client.get("/")
    assert client.post("/audit", data={"url": "tea.example.com", "csrf": "guess"}).status_code == 400
    assert calls == []


@pytest.mark.parametrize("bad", ["", "   ", "hello", "two words.com", "x" * 2100 + ".com"])
def test_bad_addresses_get_a_friendly_message(setup, bad):
    client, calls, _ = setup
    response = client.post("/audit", data={"url": bad, "csrf": token(client)})
    assert response.status_code == 400
    assert 'class="error"' in response.get_data(as_text=True)
    assert calls == []


# ---------- Uploading a visibility log ----------

def test_csv_upload_is_used_then_deleted(setup):
    client, calls, _ = setup
    from io import BytesIO
    data = {"url": "tea.example.com", "csrf": token(client),
            "visibility": (BytesIO(b"date,engine,prompt,mentioned,cited\n"), "my_log.csv")}
    response = client.post("/audit", data=data, content_type="multipart/form-data")
    assert response.status_code == 302
    assert calls[0]["log_existed"] is True                     # the audit could read it...
    assert "date,engine" in calls[0]["log_text"]
    assert not Path(calls[0]["log"]).exists()                  # ...and it was deleted afterwards
    assert Path(calls[0]["log"]).name != "my_log.csv"          # we never reuse the uploaded file name


def test_non_csv_upload_is_rejected(setup):
    client, calls, _ = setup
    from io import BytesIO
    data = {"url": "tea.example.com", "csrf": token(client), "visibility": (BytesIO(b"hi"), "evil.exe")}
    response = client.post("/audit", data=data, content_type="multipart/form-data")
    assert response.status_code == 400
    assert calls == []


def test_upload_over_the_size_limit_is_rejected(setup):
    client, calls, _ = setup
    from io import BytesIO
    big = BytesIO(b"x" * (web.MAX_UPLOAD_BYTES + 1))
    data = {"url": "tea.example.com", "csrf": token(client), "visibility": (big, "big.csv")}
    response = client.post("/audit", data=data, content_type="multipart/form-data")
    assert response.status_code == 413
    assert calls == []


# ---------- Viewing reports ----------

def test_report_page_has_a_back_link(setup):
    client, _, folder = setup
    path = save_html(fake_report(), folder)
    page = client.get(f"/reports/{path.name}").get_data(as_text=True)
    assert "Back to the auditor" in page


def test_json_data_is_served_as_json(setup):
    client, _, folder = setup
    path = save_json(fake_report(), folder)
    response = client.get(f"/reports/{path.name}")
    assert response.mimetype == "application/json"
    assert json.loads(response.get_data(as_text=True))["tool"] == "AEO-GEO-Auditor"


@pytest.mark.parametrize("name", ["../requirements.txt", "..%2Frequirements.txt", "notes.txt", "missing.html"])
def test_only_saved_reports_can_be_opened(setup, name):
    client, _, _ = setup
    assert client.get(f"/reports/{name}").status_code == 404


# ---------- Only this computer ----------

def test_requests_for_other_host_names_are_refused(setup):
    client, _, _ = setup
    assert client.get("/", headers={"Host": "evil.example.com"}).status_code == 400
    assert client.get("/", headers={"Host": "127.0.0.1:8000"}).status_code == 200
