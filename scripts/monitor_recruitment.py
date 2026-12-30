#!/usr/bin/env python3
"""Discover recruitment-related links and create review-only GitHub issues."""
import json, re, subprocess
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
KEYWORDS = re.compile(r"recruit|vacanc|advertisement|employment|apply online|application form|selection|notification|নিয়োগ|নিয়োগ|চাকরি", re.I)
HEADERS = {"User-Agent": "AimToSuccessRecruitmentMonitor/1.0"}
TIMEOUT = 25

def load_seen():
    try: return set(json.loads(SEEN_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError): return set()

def save_seen(values):
    SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEEN_FILE.write_text(json.dumps(sorted(values), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def scan_source(name, homepage):
    found = []
    try:
        response = requests.get(homepage, headers=HEADERS, timeout=TIMEOUT)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        host = urlparse(homepage).netloc
        for a in soup.select("a[href]"):
            label = " ".join(a.get_text(" ", strip=True).split())
            href = urljoin(response.url, a.get("href", "").strip())
            if not label or not href.startswith(("http://", "https://")) or not KEYWORDS.search(label): continue
            domain = urlparse(href).netloc
            if domain and domain != host and not domain.endswith("." + host): continue
            found.append({"source": name, "title": label[:300], "url": href.split("#", 1)[0]})
    except Exception as exc:
        print(f"WARNING: {name} could not be scanned: {exc}")
    return found

def open_review_issue(item):
    body = (
        "## Candidate discovered on an official portal\n\n"
        f"- **Authority:** {item['source']}\n"
        f"- **Link text:** {item['title']}\n"
        f"- **Official source link:** {item['url']}\n"
        f"- **Detected (UTC):** {datetime.now(timezone.utc).isoformat()}\n\n"
        "## Human verification required\n"
        "- [ ] Confirm the notice is genuine and current.\n"
        "- [ ] Verify posts, vacancies, eligibility, fees and dates from the official PDF/page.\n"
        "- [ ] Prepare accurate English and Bengali summaries.\n"
        "- [ ] Only after verification, add the update to updates.js and commit.\n\n"
        "**Discovery alert only — this is not a verified announcement and is not published on the website.**"
    )
    title = f"[Review required] {item['source']}: {item['title'][:150]}"
    subprocess.run(["gh", "issue", "create", "--title", title, "--body", body, "--label", "recruitment-review"], check=True, capture_output=True, text=True)

def main():
    seen = load_seen()
    new_count = 0
    for name, homepage in SOURCES.items():
        for item in scan_source(name, homepage):
            key = item["url"]
            if key in seen: continue
            try:
                open_review_issue(item)
                seen.add(key); new_count += 1
                print(f"Review alert created: {name} — {item['title']}")
            except subprocess.CalledProcessError as exc:
                print(f"ERROR creating review issue for {key}: {exc.stderr}")
    save_seen(seen)
    print(f"Scan complete. New review alerts: {new_count}")

if __name__ == "__main__":
    main()
