#!/usr/bin/env python3
"""Publish newly detected official recruitment links to the site's updates.js.

Safety model: only HTTPS links hosted on the configured official domains are
eligible. The monitor publishes the link text/file name and a neutral notice
to verify the official document; it does not invent vacancy counts, dates,
eligibility, fees, or application details.
"""
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
import json5

ROOT = Path(__file__).resolve().parents[1]
SEEN_FILE = ROOT / "data" / "seen.json"
UPDATES_FILE = ROOT / "updates.js"

SOURCES = {
    "WBPSC": ("https://psc.wb.gov.in/", "psc.wb.gov.in"),
    "WBPRB": ("https://prb.wb.gov.in/", "prb.wb.gov.in"),
    "WBSSC": ("https://www.westbengalssc.com/", "www.westbengalssc.com"),
    "WBHRB": ("https://www.wbhrb.in/", "www.wbhrb.in"),
    "UPSC": ("https://upsc.gov.in/", "upsc.gov.in"),
    "SSC": ("https://ssc.gov.in/", "ssc.gov.in"),
    "Railway Recruitment": ("https://www.rrbapply.gov.in/", "www.rrbapply.gov.in"),
}

RECRUITMENT_WORDS = re.compile(
    r"recruit|vacanc|advert|career|employment|apply.?online|application|"
    r"engagement|job.?notice|staff.?selection|নিয়োগ|নিয়োগ|চাকরি|নিয়োগ",
    re.I,
)
EXCLUDE_WORDS = re.compile(
    r"privacy|copyright|tender|procurement|login|contact|feedback|"
    r"answer.?key|syllabus|result|admit.?card|exam.?calendar",
    re.I,
)
NOTICE_FILE = re.compile(r"\.(pdf|docx?|odt)(?:$|\?)", re.I)
HEADERS = {"User-Agent": "AimToSuccessOfficialRecruitmentMonitor/2.0"}
TIMEOUT = 25


def load_seen():
    try:
        value = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        return set(value if isinstance(value, list) else [])
    except (OSError, ValueError):
        return set()


def read_updates():
    if not UPDATES_FILE.exists():
        return []
    source = UPDATES_FILE.read_text(encoding="utf-8")
    match = re.search(r"window\.JOB_UPDATES\s*=\s*(\[.*?\])\s*;", source, re.S)
    if not match:
        raise RuntimeError("Could not safely read window.JOB_UPDATES in updates.js; no changes made.")
    data = json5.loads(match.group(1))
    if not isinstance(data, list):
        raise RuntimeError("window.JOB_UPDATES is not a list; no changes made.")
    return data


def is_official_host(host, allowed):
    return host == allowed or host.endswith("." + allowed)


def scan_source(name, homepage, allowed_host):
    response = requests.get(homepage, headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    results = {}
    for anchor in soup.select("a[href]"):
        label = " ".join(anchor.get_text(" ", strip=True).split())
        href = urljoin(response.url, anchor.get("href", "").strip())
        parsed = urlparse(href)
        if parsed.scheme != "https" or not is_official_host(parsed.hostname or "", allowed_host):
            continue
        path = parsed.path or ""
        searchable = label + " " + path
        if EXCLUDE_WORDS.search(searchable):
            continue
        # Require a recruitment-related label/path, or a document in a notice/recruitment folder.
        document_in_notice_area = bool(NOTICE_FILE.search(path) and re.search(
            r"recruit|vacan|advert|career|notice|recruitment|employment", path, re.I
        ))
        if not RECRUITMENT_WORDS.search(searchable) and not document_in_notice_area:
            continue
        clean_url = href.split("#", 1)[0]
        if clean_url.rstrip("/") == homepage.rstrip("/"):
            continue
        if not label or label.lower() in {"click here", "read more", "view", "download"}:
            label = path.rsplit("/", 1)[-1] or "Official recruitment notice"
            label = re.sub(r"[_-]+", " ", label)
            label = re.sub(r"\.(pdf|docx?)$", "", label, flags=re.I)
        results.setdefault(clean_url, {
            "source": name,
            "title": label[:180],
            "url": clean_url,
        })
    return list(results.values())


def main():
    seen = load_seen()
    updates = read_updates()
    existing_urls = {item.get("link") for item in updates if isinstance(item, dict)}
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    added = 0
    failed = 0

    for name, (homepage, allowed_host) in SOURCES.items():
        try:
            candidates = scan_source(name, homepage, allowed_host)
            print(f"OK {name}: {len(candidates)} recruitment-related candidate links")
        except Exception as exc:
            failed += 1
            print(f"WARNING {name}: scan failed: {type(exc).__name__}: {exc}")
            continue

        for item in candidates:
            url = item["url"]
            if url in seen or url in existing_urls:
                seen.add(url)
                continue
            title = item["title"]
            updates.append({
                "title": title,
                "titleBn": title,
                "department": item["source"] + " — Official source",
                "category": "Recruitment",
                "date": today,
                "summary": (
                    "Automatically detected on the official " + item["source"] +
                    " website. Open the official link to check the notice, post details, "
                    "eligibility, application dates and instructions."
                ),
                "summaryBn": (
                    item["source"] + "-এর সরকারি ওয়েবসাইটে নতুন নিয়োগ-সম্পর্কিত লিঙ্ক শনাক্ত হয়েছে। "
                    "পদের বিবরণ, যোগ্যতা, আবেদনের তারিখ ও নির্দেশাবলি জানতে সরকারি বিজ্ঞপ্তিটি খুলে যাচাই করুন।"
                ),
                "link": url,
                "isNew": True,
                "source": homepage,
                "autoDetected": True,
            })
            seen.add(url)
            existing_urls.add(url)
            added += 1
            print(f"PUBLISHED LINK: {name}: {title} — {url}")

    SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEEN_FILE.write_text(json.dumps(sorted(seen), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if added:
        content = (
            "/* Auto-maintained by the Aim to Success official recruitment monitor. */\n"
            "window.JOB_UPDATES = " +
            json.dumps(updates, ensure_ascii=False, indent=2) + ";\n"
        )
        UPDATES_FILE.write_text(content, encoding="utf-8")

    print(f"SUMMARY: published={added}; source_failures={failed}; total_updates={len(updates)}")
    print("Safety: only HTTPS links on the configured official domains are published; notice details are not inferred.")


if __name__ == "__main__":
    main()
