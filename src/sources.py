"""The two job sources. Neither needs an account or a key.

Bundesagentur fuer Arbeit Jobsuche (unofficial API, see
https://github.com/bundesAPI/jobsuche-api) and the Arbeitnow job board
API (https://www.arbeitnow.com/blog/job-board-api).

Both return the same record shape for pipeline.clean().
"""

import base64
import datetime
import hashlib
import html
import re
import time

import requests

import classify as c
from matcher import extract

BA = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
BA_HEADERS = {"X-API-Key": "jobboerse-jobsuche"}   # public client id
BA_JOB_PAGE = "https://www.arbeitsagentur.de/jobsuche/jobdetail/"
ARBEITNOW = "https://www.arbeitnow.com/api/job-board-api"

QUERIES = [
    "FP&A", "Financial Planning", "Controller", "Controlling",
    "Finanzcontroller", "Werkscontroller", "Cost Controller",
    "Supply Chain Finance", "Finance Business Partner",
    "Commercial Finance", "Strategic Finance", "Financial Analyst",
    "Finance Manager", "Head of Finance", "Finance Transformation",
    "Senior Finance Analyst", "Finance Analyst", "FP&A Analyst",
    "FP&A Manager", "Senior Finance Business Partner",
    "Operations Finance", "Supply Chain Controller", "Finanzanalyst",
]
PAGE_SIZE = 500
MAX_PAGES = 6
ARBEITNOW_PAGES = 20


def get(url, tries=5, **kw):
    """GET with retries. Returns the response, or None if it never worked."""
    for attempt in range(tries):
        try:
            r = requests.get(url, timeout=30, **kw)
        except requests.exceptions.RequestException as e:
            print(f"  {type(e).__name__}, retrying")
        else:
            if r.status_code not in (429, 500, 502, 503, 504):
                return r
            print(f"  HTTP {r.status_code}, retrying")
        time.sleep(3 * 2 ** attempt)
    return None


def plain(markup):
    text = re.sub(r"<[^>]+>", " ", markup or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def analyse(title, description):
    """What the pipeline keeps of a description. The text is not stored."""
    return {
        "skills": extract(f"{title} . {description}"),
        "language": c.language(description),
        "remote_text": c.says_remote("", description),
        "fluent_german": c.wants_fluent_german(description),
        "digest": hashlib.sha256(
            description.lower()[:200].encode()).hexdigest()[:16],
    }


# ---------------------------------------------- Bundesagentur fuer Arbeit

def ba_search():
    """{reference number: search result} for Berlin and remote candidates."""
    found = {}
    for scope in ({"wo": "Berlin", "umkreis": 0}, {}):
        for query in QUERIES:
            for page in range(1, MAX_PAGES + 1):
                r = get(f"{BA}/pc/v6/jobs", headers=BA_HEADERS, params={
                    "was": query, "angebotsart": 1, "page": page,
                    "size": PAGE_SIZE, **scope})
                if r is None or not r.ok:
                    raise SystemExit("Bundesagentur search failed: HTTP "
                                     f"{getattr(r, 'status_code', None)}")
                data = r.json()
                items = data.get("ergebnisliste", [])
                for item in items:
                    # nationwide, only adverts that could be remote matter
                    if scope or item.get("homeofficemoeglich") \
                            or c.says_remote(
                                item.get("stellenangebotsTitel", ""), ""):
                        found[item["referenznummer"]] = item
                time.sleep(0.3)
                if page * PAGE_SIZE >= data.get("maxErgebnisse", 0):
                    break
    return found


def ba_city(item):
    """(city, is in Germany). Berlin wins if it is one of the locations."""
    places = [p.get("adresse") or {}
              for p in item.get("stellenlokationen") or []]
    german = [p for p in places
              if p.get("land", "DEUTSCHLAND") == "DEUTSCHLAND"]
    if places and not german:
        return "unknown", False
    towns = [c.tidy_city(p.get("ort")) for p in german]
    if "berlin" in towns:
        return "berlin", True
    return (towns[0] if towns else "unknown"), True


def ba_record(item, info):
    title = html.unescape(item.get("stellenangebotsTitel") or "").strip()
    city, _ = ba_city(item)
    in_title = c.says_remote(title, "")
    partly = c.partly_remote(title)
    stated = (in_title and not partly) or item.get("homeofficeprozent") == 100
    mentioned = (in_title and partly) or (
        bool(item.get("homeofficemoeglich")) and info["remote_text"])
    return {
        "title": title,
        "company": (item.get("firma") or "").strip(),
        "city": city,
        "remote": "stated" if stated else "mentioned" if mentioned else "",
        "created": str(item.get("datumErsteVeroeffentlichung"))[:10],
        "url": BA_JOB_PAGE + item["referenznummer"],
        "skills": info["skills"],
        "language": info["language"],
        "digest": info["digest"],
        "fluent_german": info.get("fluent_german", False),
        "agency": info.get("agency", False),
        "has_salary": bool(item.get("gehaltsspanneVon")
                           or item.get("festgehalt")),
        "source": "arbeitsagentur",
    }


def ba_fetch(cache):
    """Records, plus the cache of analysed descriptions for the next run."""
    items = {ref: item for ref, item in ba_search().items()
             if ba_city(item)[1] and c.classify(
                 item.get("stellenangebotsTitel", "")) in c.KEEP}
    keep, records, failed = {}, [], 0
    new = [ref for ref in items if ref not in cache]
    print(f"Bundesagentur: {len(items)} candidates, {len(new)} new")
    for ref, item in items.items():
        info = cache.get(ref)
        if info is None:
            key = base64.b64encode(ref.encode()).decode()
            r = get(f"{BA}/pc/v4/jobdetails/{key}", headers=BA_HEADERS)
            time.sleep(0.15)
            if r is None or not r.ok:
                failed += 1
                continue
            detail = r.json()
            info = analyse(
                item.get("stellenangebotsTitel", ""),
                plain(detail.get("stellenangebotsBeschreibung")))
            info["agency"] = bool(
                detail.get("istPrivateArbeitsvermittlung")
                or detail.get("istArbeitnehmerUeberlassung"))
        keep[ref] = info
        records.append(ba_record(item, info))
    if failed > 0.2 * max(len(items), 1):
        raise SystemExit(f"{failed} job details failed, not publishing")
    print(f"Bundesagentur: {len(records)} records, {failed} details failed")
    return records, keep


# -------------------------------------------------------------- Arbeitnow

def arbeitnow_record(job):
    """One Arbeitnow job, or None if it is not a job in Germany."""
    title = (job.get("title") or "").strip()
    location = c.fold(job.get("location"))
    town = c.tidy_city(location.split(",")[0])
    info = analyse(title, plain(job.get("description")))
    remote = bool(job.get("remote")) or c.says_remote(title, "")
    anywhere = town in ("", "unknown", "remote", "remote job", "homeoffice")
    german = (town in c.GERMAN_CITIES or town == "homeoffice"
              or "germany" in location or "deutschland" in location
              or (anywhere and info["language"] == "de"))
    if not german:
        return None
    if anywhere or town in ("germany", "deutschland"):
        town = "unknown"
    created = datetime.datetime.fromtimestamp(
        job.get("created_at") or 0, datetime.timezone.utc)
    return {
        "title": title,
        "company": (job.get("company_name") or "").strip(),
        "city": town,
        "remote": "stated" if remote else "",
        "created": created.date().isoformat(),
        "url": job.get("url") or "",
        "skills": info["skills"],
        "language": info["language"],
        "digest": info["digest"],
        "fluent_german": info["fluent_german"],
        "agency": False,
        "has_salary": False,
        "source": "arbeitnow",
    }


def arbeitnow_fetch():
    """Best effort: a failure here must not block the main source."""
    records, seen = [], 0
    for page in range(1, ARBEITNOW_PAGES + 1):
        r = get(ARBEITNOW, tries=3, params={"page": page})
        if r is None or not r.ok:
            print(f"Arbeitnow stopped answering at page {page}")
            break
        data = r.json()
        for job in data.get("data", []):
            seen += 1
            if c.classify(job.get("title") or "") in c.KEEP:
                record = arbeitnow_record(job)
                if record:
                    records.append(record)
        if not (data.get("links") or {}).get("next"):
            break
        time.sleep(3)
    print(f"Arbeitnow: {len(records)} records from {seen} jobs")
    return records
