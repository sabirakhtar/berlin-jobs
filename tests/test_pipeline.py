import datetime
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import classify as c        # noqa: E402
import pipeline             # noqa: E402
import sources              # noqa: E402

TODAY = datetime.date(2026, 12, 12)


@pytest.mark.parametrize("title,family", [
    ("Senior FP&A Manager (m/w/d)", "fp&a"),
    ("Lead Supply Chain FP&A", "supply chain finance"),
    ("Werkscontroller (m/w/d)", "supply chain finance"),
    ("Supply Chain Controller", "supply chain finance"),
    ("Finance Business Partner", "business partnering"),
    ("Strategic Finance Senior Analyst", "strategy & analysis"),
    ("Senior Controller", "controlling"),
    ("Leiter Controlling (m/w/d)", "controlling"),
    ("Accounting & Controlling Manager", "controlling"),
    ("Finance Transformation Manager", "finance data & systems"),
    ("SAP FI/CO Consultant", "finance data & systems"),
    ("Bilanzbuchhalter (m/w/d)", "bookkeeping"),
    ("Accounts Payable Analyst", "bookkeeping"),
    ("Embedded Controller Engineer", "other"),
    ("Document Controller", "other"),
    ("Werkstudent Controlling", "entry programme"),
    ("Data Engineer", "other"),
    ("Senior Finance Analyst", "strategy & analysis"),
    ("Senior Financial Analyst", "strategy & analysis"),
    ("Senior FP&A Analyst", "fp&a"),
    ("Supply Chain Finance Controller", "supply chain finance"),
    ("Operations Finance Controller", "supply chain finance"),
    ("Senior FP&A Manager", "fp&a"),
    ("Senior Finance Business Partner", "business partnering"),
    ("Senior Analyst, Finance & Strategy", "strategy & analysis"),
    ("Finance & Business Partner", "business partnering"),
    ("Senior Manager Finance", "controlling"),
])
def test_classify(title, family):
    assert c.classify(title) == family


@pytest.mark.parametrize("text,expected", [
    ("Sehr gute Deutsch- und Englischkenntnisse", True),
    ("Du sprichst fließend Deutsch", True),
    ("Fluent in German and English", True),
    ("German (C1) is required", True),
    ("Du verfügst über gute Deutschkenntnisse in Wort und Schrift", True),
    ("Sichere Deutsch- und Englischkenntnisse", True),
    ("Deutschkenntnisse auf mind. C1-Niveau", True),
    ("Du kommunizierst sicher in deutscher und englischer Sprache", True),
    ("Sehr gute Englischkenntnisse; Deutschkenntnisse sind von Vorteil", False),
    ("Very good English skills, German is an advantage", False),
    ("Fluent English. German is a plus.", False),
    ("Sehr gute Excel-Kenntnisse. Deutsch von Vorteil", False),
])
def test_good_german(text, expected):
    assert c.wants_good_german(text) is expected


@pytest.mark.parametrize("text,expected", [
    ("Controller (Remote)", True),
    ("Arbeite 100% im Homeoffice", True),
    ("Hybrid, 2 Tage Homeoffice pro Woche", False),
])
def test_says_remote(text, expected):
    assert c.says_remote(text, "") is expected


def test_tidy_city():
    assert c.tidy_city("Frankfurt am Main") == "frankfurt"
    assert c.tidy_city("Munich, Bavaria") == "muenchen"
    assert c.tidy_city(None) == "unknown"


def item(ref, town, title="Controller", **extra):
    return {"referenznummer": ref, "stellenangebotsTitel": title,
            "firma": f"Firma {ref}",
            "datumErsteVeroeffentlichung": "2026-12-01",
            "stellenlokationen": [
                {"adresse": {"ort": town, "land": "DEUTSCHLAND"}}], **extra}


def info(remote_text=False, digest="x"):
    return {"skills": ["excel"], "language": "de", "good_german": False,
            "remote_text": remote_text, "digest": digest}


def test_ba_remote_evidence():
    def remote(extra, text, title="Controller"):
        return sources.ba_record(item("1", "Essen", title, **extra),
                                 info(text))["remote"]
    some = {"homeofficemoeglich": True}
    assert remote({**some, "homeofficeprozent": 100}, False) == "stated"
    assert remote(some, True) == "mentioned"
    assert remote(some, False) == ""
    assert remote({}, True) == ""
    assert remote({}, False, "Controller - bis zu 50% remote") == "mentioned"


def test_arbeitnow_keeps_german_jobs_only():
    def job(location, remote=True, description="Wir und die mit der"):
        return {"title": "Controller", "company_name": "Acme",
                "location": location, "remote": remote, "url": "u",
                "description": f"<p>{description}</p>", "created_at": 0}
    assert sources.arbeitnow_record(job("London", description="x")) is None
    assert sources.arbeitnow_record(job("Remote"))["city"] == "unknown"
    assert sources.arbeitnow_record(job("Cologne"))["city"] == "koeln"


def rec(i, city, remote="", title="Controller", **extra):
    return {"title": title, "company": f"Firma {i}", "city": city,
            "remote": remote, "created": "2026-12-01",
            "url": f"https://example.com/{i}", "skills": ["excel", "sql"],
            "language": "de", "digest": "same", "agency": False,
            "has_salary": False, "source": "arbeitsagentur", **extra}


def test_scope_keeps_berlin_and_remote_and_drops_junior():
    posts, rejected = pipeline.clean([
        rec(1, "berlin"),
        rec(2, "potsdam"),
        rec(3, "muenchen", "stated"),
        rec(4, "berlin", title="Office Manager"),
        rec(5, "berlin", title="Junior Controller"),
    ], TODAY)
    assert sorted((p["company"], p["country"]) for p in posts) == [
        ("Firma 1", "be"), ("Firma 3", "rm")]
    assert rejected == 0


@pytest.mark.parametrize("title", [
    "Junior Controller", "Hochschulabsolvent Controlling",
    "Projektassistent Controlling", "Sachbearbeiter Controlling",
])
def test_entry_levels_are_junior(title):
    assert c.seniority(title) == "junior"


def test_german_level():
    posts, _ = pipeline.clean([
        rec(1, "berlin", language="en"),
        rec(2, "berlin"),
        rec(3, "berlin", language="en", good_german=True),
    ], TODAY)
    assert {p["company"]: p["german"] for p in posts} == {
        "Firma 1": "none", "Firma 2": "advert", "Firma 3": "good"}


def test_advert_listed_in_many_cities_counts_once():
    posts, _ = pipeline.clean(
        [rec(1, city, "stated") for city in ["muenchen", "berlin", "essen"]],
        TODAY)
    assert [(p["city"], p["country"]) for p in posts] == [("berlin", "be")]


def test_same_job_on_both_boards_counts_once():
    posts, _ = pipeline.clean([
        rec(1, "berlin"),
        rec(1, "berlin", digest="other", source="arbeitnow")], TODAY)
    assert [p["source"] for p in posts] == ["arbeitsagentur"]


def test_publish_writes_every_file_and_reruns_cleanly(tmp_path):
    rows = [rec(i, "berlin") for i in range(60)]
    posts, rejected = pipeline.clean(rows, TODAY)
    data, state = tmp_path / "data", tmp_path / "registry.json"
    pipeline.publish(posts, rejected, TODAY, data, state)
    first = json.loads((data / "history.json").read_text())
    pipeline.publish(posts, rejected, TODAY, data, state)
    assert json.loads((data / "history.json").read_text()) == first
    assert len(list(data.glob("*.json"))) == 16


def test_publish_refuses_a_thin_run(tmp_path):
    posts, rejected = pipeline.clean([rec(1, "berlin")], TODAY)
    with pytest.raises(SystemExit):
        pipeline.publish(posts, rejected, TODAY,
                         tmp_path / "d", tmp_path / "r.json")
