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
    ("Machine Learning Engineer (m/w/d)", "ml engineer"),
    ("MLOps Engineer", "mlops"),
    ("LLM Engineer / RAG Specialist", "genai / llm"),
    ("Applied Scientist, Machine Learning", "ai research"),
    ("KI-Berater Digitalisierung", "ai consultant"),
    ("KI-Entwickler (m/w/d)", "ai engineer"),
    ("Projektmanager KI", "ai (other)"),
    ("Data Engineer AI Platform", "data engineer"),
    ("Business Intelligence Developer", "bi developer"),
    ("Werkstudent AI Engineering", "entry programme"),
    ("Controlling Specialist AI", "finance"),
    ("Rechenzentrum Techniker", "data centre"),
    ("Versicherungsagent", "other"),
])
def test_classify(title, family):
    assert c.classify(title) == family


@pytest.mark.parametrize("text,expected", [
    ("Data Engineer (Remote)", True),
    ("Arbeite 100% im Homeoffice", True),
    ("We are a remote-first company", True),
    ("Arbeite ortsunabhängig", True),
    ("Hybrid, 2 Tage Homeoffice pro Woche", False),
    ("Remote Sensing Data Scientist", False),
])
def test_says_remote(text, expected):
    assert c.says_remote(text, "") is expected


def test_tidy_city():
    assert c.tidy_city("Frankfurt am Main") == "frankfurt"
    assert c.tidy_city("Munich, Bavaria") == "muenchen"
    assert c.tidy_city(None) == "unknown"


def test_language_survives_a_stray_german_word():
    assert c.language("We are the team and you die hard with our data") == "en"
    assert c.language("Wir suchen dich und bieten mit der Zeit mehr") == "de"


def item(ref, town, title="Data Engineer", **extra):
    return {"referenznummer": ref, "stellenangebotsTitel": title,
            "firma": f"Firma {ref}",
            "datumErsteVeroeffentlichung": "2026-12-01",
            "stellenlokationen": [
                {"adresse": {"ort": town, "land": "DEUTSCHLAND"}}], **extra}


def info(remote_text=False, digest="x"):
    return {"skills": ["sql"], "language": "de",
            "remote_text": remote_text, "digest": digest}


def test_ba_remote_evidence():
    def remote(extra, text):
        return sources.ba_record(item("1", "Essen", **extra),
                                 info(text))["remote"]
    full = {"homeofficemoeglich": True, "homeofficeprozent": 100}
    some = {"homeofficemoeglich": True}
    assert remote(full, False) == "stated"
    assert remote(some, True) == "mentioned"
    assert remote(some, False) == ""          # plain home-office option
    assert remote({}, True) == ""
    half = sources.ba_record(
        item("2", "Essen", title="DBA - bis zu 50% remote"), info())
    assert half["remote"] == "mentioned"


def test_arbeitnow_keeps_german_jobs_only():
    def job(location, remote=True, description="Wir und die mit der"):
        return {"title": "Data Engineer", "company_name": "Acme",
                "location": location, "remote": remote, "url": "u",
                "description": f"<p>{description}</p>", "created_at": 0}
    assert sources.arbeitnow_record(job("London", description="x")) is None
    assert sources.arbeitnow_record(
        job("Remote", description="We and the team")) is None
    assert sources.arbeitnow_record(job("Remote"))["city"] == "unknown"
    assert sources.arbeitnow_record(job("Cologne"))["city"] == "koeln"


def rec(i, city, remote="", title="Data Engineer", **extra):
    return {"title": title, "company": f"Firma {i}", "city": city,
            "remote": remote, "created": "2026-12-01",
            "url": f"https://example.com/{i}", "skills": ["python", "sql"],
            "language": "de", "digest": "same", "agency": False,
            "has_salary": False, "source": "arbeitsagentur", **extra}


def test_scope_keeps_berlin_and_remote_only():
    posts, rejected = pipeline.clean([
        rec(1, "berlin"),
        rec(2, "potsdam"),                       # not Berlin, not remote
        rec(3, "muenchen", "stated"),
        rec(4, "berlin", title="Office Manager"),
    ], TODAY)
    assert sorted((p["company"], p["country"]) for p in posts) == [
        ("Firma 1", "be"), ("Firma 3", "rm")]
    assert rejected == 0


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
    daily = json.loads((data / "new_postings_daily.json").read_text())
    assert sum(r["n"] for r in daily) == 60


def test_publish_refuses_a_thin_run(tmp_path):
    posts, rejected = pipeline.clean([rec(1, "berlin")], TODAY)
    with pytest.raises(SystemExit):
        pipeline.publish(posts, rejected, TODAY,
                         tmp_path / "d", tmp_path / "r.json")
