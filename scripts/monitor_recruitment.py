#!/usr/bin/env python3
"""Discover recruitment-related links from official portals and create review-only GitHub issues."""
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
SEEN_FILE = ROOT / "data" / "seen.json"
SOURCES = {
    "WBPSC": "https://psc.wb.gov.in/",
    "WBPRB": "https://prb.wb.gov.in/",
    "WBSSC": "https://www.westbengalssc.com/",
    "WBHRB": "https://www.wbhrb.in/",
    "UPSC": "https://upsc.gov.in/",
    "SSC": "https://ssc.gov.in/",
    "Railway Recruitment": "https://www.rrbapply.gov.in/",
}
KEYWORDS = re.compile(
    r"recruit|vacanc|advert|employment|apply|application|selection|"
    r"notification|notice|career|result|exam|নিয়োগ|নিয়োগ|চাকরি|বিজ্ঞপ্তি",
    re.I,
)
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; AimToSuccessRecruitmentMonitor/1.1)"}
TIMEOUT = 30


def load_seen():
    try:
        data = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        return set(data if isinstance(data, list) else [])
    except (OSError, ValueError):
        return set()


def save_seen(values):
    SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEEN_FILE.write_text(
        json.dumps(sorted(values), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def scan_source(name, homepage):
    found = []
    try:
        response = requests.get(homepage, headers=HEADERS, timeout=TIMEOUT)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for anchor in soup.select("a[href]"):
            label = " ".join(anchor.get_text(" ", strip=True).split())
            href = urljoin(response.url, anchor.get("href", "").strip())
            if not href.startswith(("http://", "https://")):
                continue
            parsed = urlparse(href)
            if parsed.scheme != "https":
                continue
            # Match both visible text and URL: official portals often label PDFs with short text.
            searchable = label + " " + parsed.path + " " + parsed.query
            if not KEYWORDS.search(searchable):
                continue
            if parsed.netloc == urlparse(response.url).netloc and href.split("#", 1)[0] == response.url:
                continue
            found.append({
                "source": name,
                "title": label or parsed.path.rsplit("/", 1)[-1] or "Recruitment-related link",
                "url": href.split("#", 1)[0],
            })
        print(f"OK: {name} responded HTTP {response.status_code}; matching links: {len(found)}")
    except Exception as exc:
        print(f"WARNING: {name} could not be scanned: {type(exc).__name__}: {exc}")
    # Keep first occurrence of each URL for this source.
    unique = {}
    for item in found:
        unique.setdefault(item["url"], item)
    return list(unique.values())


def open_review_issue(item):
    body = (
        "## Candidate discovered from an official portal\n\n"
        f"- **Authority page:** {item['source']}\n"
        f"- **Link text / file name:** {item['title']}\n"
        f"- **Discovered link:** {item['url']}\n"
        f"- **Detected (UTC):** {datetime.now(timezone.utc).isoformat()}\n\n"
        "## Human verification required\n"
        "- [ ] Confirm the destination is an official government page or document.\n"
        "- [ ] Confirm the notice is genuine, current and open (if applicable).\n"
        "- [ ] Verify posts, vacancies, eligibility, fees and dates from the official notice.\n"
        "- [ ] Prepare accurate English and Bengali summaries.\n"
        "- [ ] Only after approval, add the update to updates.js and commit.\n\n"
        "**Discovery alert only. This is not a verified announcement and is not published on the website.**"
    )
    title = f"[Review required] {item['source']}: {item['title'][:150]}"
    repo = __import__("os").environ.get("GH_REPOSITORY")
    command = ["gh", "issue", "create", "--title", title, "--body", body]
    if repo:
        command.extend(["--repo", repo])
    # No required label: the workflow should still create alerts in a fresh repository.
    subprocess.run(command, check=True, capture_output=True, text=True)


def main():
    seen = load_seen()
    new_count = 0
    total_matches = 0
    failed_sources = 0
    for name, homepage in SOURCES.items():
        items = scan_source(name, homepage)
        total_matches += len(items)
        if not items:
            print(f"INFO: {name} produced no matching links (or could not be read; check warnings above).")
        for item in items:
            key = item["url"]
            if key in seen:
                continue
            try:
                open_review_issue(item)
                seen.add(key)
                new_count += 1
                print(f"ALERT CREATED: {name} — {item['title']} — {key}")
            except subprocess.CalledProcessError as exc:
                print(f"ERROR creating issue for {key}: {exc.stderr or exc}")
            except Exception as exc:
                print(f"ERROR processing {key}: {type(exc).__name__}: {exc}")
    save_seen(seen)
    print(f"SCAN SUMMARY: sources={len(SOURCES)} matching_links={total_matches} new_review_alerts={new_count} remembered_urls={len(seen)}")
    print("IMPORTANT: alerts require human verification; nothing is published automatically.")


if __name__ == "__main__":
    main()
