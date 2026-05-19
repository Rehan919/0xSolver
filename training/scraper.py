"""
training/scraper.py
Scrape CTF writeups from CTFtime.org and GitHub repositories.
Run: python -m training.scraper
"""

import os
import re
import json
import time
import hashlib
from pathlib import Path
from typing import List, Dict

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm


OUTPUT_DIR = Path("data/raw")
RATE_LIMIT = 2  # seconds between requests


def _get(url: str, **kwargs) -> requests.Response:
    """Rate-limited GET request."""
    time.sleep(RATE_LIMIT)
    headers = {"User-Agent": "0xSolver-Training-Scraper/1.0 (research)"}
    return requests.get(url, headers=headers, timeout=30, **kwargs)


# ── CTFtime Scraper ───────────────────────────────────────────────────────────

def scrape_ctftime_writeups(max_pages: int = 50) -> List[Dict]:
    """Scrape writeup links from CTFtime.org task list pages."""
    writeups = []
    base = "https://ctftime.org/writeups"

    for page in tqdm(range(1, max_pages + 1), desc="CTFtime pages"):
        try:
            resp = _get(f"{base}?page={page}")
            if resp.status_code != 200:
                break
            soup = BeautifulSoup(resp.text, "html.parser")
            rows = soup.select("table tr")[1:]  # skip header
            if not rows:
                break

            for row in rows:
                cols = row.find_all("td")
                if len(cols) < 4:
                    continue
                task_link = cols[0].find("a")
                ctf_name = cols[1].get_text(strip=True)
                category = cols[2].get_text(strip=True).lower()

                if task_link:
                    writeups.append({
                        "task": task_link.get_text(strip=True),
                        "url": "https://ctftime.org" + task_link["href"],
                        "ctf": ctf_name,
                        "category": _normalize_category(category),
                    })
        except Exception as e:
            print(f"  Page {page} error: {e}")
            continue

    return writeups


def fetch_ctftime_writeup(task_url: str) -> str:
    """Fetch the actual writeup content from a CTFtime task page."""
    try:
        resp = _get(task_url)
        soup = BeautifulSoup(resp.text, "html.parser")
        # CTFtime writeups are in div.well or linked externally
        content_div = soup.select_one("div.well") or soup.select_one("div#content")
        if content_div:
            return content_div.get_text(separator="\n", strip=True)

        # Check for external writeup links
        links = soup.select("a[href*='github'], a[href*='medium'], a[href*='blog']")
        if links:
            return f"[External writeup: {links[0]['href']}]"
    except Exception:
        pass
    return ""


# ── GitHub Scraper ────────────────────────────────────────────────────────────

def search_github_repos(query: str = "ctf writeup", max_repos: int = 100) -> List[Dict]:
    """Search GitHub for CTF writeup repositories using the API (unauthenticated)."""
    repos = []
    per_page = 30

    for page in tqdm(range(1, (max_repos // per_page) + 2), desc="GitHub search"):
        try:
            resp = _get(
                "https://api.github.com/search/repositories",
                params={"q": query, "sort": "stars", "per_page": per_page, "page": page},
            )
            if resp.status_code == 403:
                print("  GitHub rate limit hit. Waiting 60s...")
                time.sleep(60)
                continue
            if resp.status_code != 200:
                break

            data = resp.json()
            for repo in data.get("items", []):
                repos.append({
                    "name": repo["full_name"],
                    "url": repo["html_url"],
                    "stars": repo["stargazers_count"],
                    "description": repo.get("description", ""),
                })

            if len(repos) >= max_repos:
                break
        except Exception as e:
            print(f"  GitHub search error: {e}")
            break

    return repos


def fetch_github_writeups(repo_full_name: str, max_files: int = 50) -> List[Dict]:
    """Fetch markdown writeup files from a GitHub repo."""
    writeups = []
    try:
        resp = _get(
            f"https://api.github.com/repos/{repo_full_name}/git/trees/main",
            params={"recursive": "1"},
        )
        if resp.status_code != 200:
            # Try master branch
            resp = _get(
                f"https://api.github.com/repos/{repo_full_name}/git/trees/master",
                params={"recursive": "1"},
            )
        if resp.status_code != 200:
            return []

        tree = resp.json().get("tree", [])
        md_files = [f for f in tree if f["path"].endswith((".md", ".MD")) and f["type"] == "blob"]

        for f in md_files[:max_files]:
            raw_url = f"https://raw.githubusercontent.com/{repo_full_name}/main/{f['path']}"
            try:
                content_resp = _get(raw_url)
                if content_resp.status_code == 200 and len(content_resp.text) > 100:
                    writeups.append({
                        "path": f["path"],
                        "content": content_resp.text,
                        "source": f"github:{repo_full_name}",
                    })
            except Exception:
                continue

    except Exception as e:
        print(f"  Repo {repo_full_name} error: {e}")

    return writeups


# ── Utilities ─────────────────────────────────────────────────────────────────

def _normalize_category(cat: str) -> str:
    cat = cat.lower().strip()
    mapping = {
        "pwn": "pwn", "binary": "pwn", "exploitation": "pwn",
        "rev": "rev", "reverse": "rev", "reversing": "rev",
        "web": "web",
        "crypto": "crypto", "cryptography": "crypto",
        "forensics": "forensics", "forensic": "forensics", "stego": "forensics", "steganography": "forensics",
        "misc": "misc", "osint": "misc", "ppc": "misc", "programming": "misc",
    }
    for key, val in mapping.items():
        if key in cat:
            return val
    return "misc"


def save_writeups(writeups: List[Dict], prefix: str = "writeup"):
    """Save scraped writeups to data/raw/ as individual markdown files."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    saved = 0

    for wu in writeups:
        content = wu.get("content", "")
        if not content or len(content) < 100:
            continue

        # Deduplicate by content hash
        h = hashlib.md5(content.encode()).hexdigest()[:12]
        fname = f"{prefix}_{h}.md"
        path = OUTPUT_DIR / fname

        if not path.exists():
            metadata = {k: v for k, v in wu.items() if k != "content"}
            path.write_text(f"<!-- {json.dumps(metadata)} -->\n{content}", encoding="utf-8")
            saved += 1

    print(f"Saved {saved} new writeups to {OUTPUT_DIR}/")


# ── Main Pipeline ─────────────────────────────────────────────────────────────

def run_full_scrape():
    """Run the complete scraping pipeline."""
    print("=" * 50)
    print("0xSolver Training Data Scraper")
    print("=" * 50)

    # 1. CTFtime
    print("\n[1/3] Scraping CTFtime writeup index...")
    ctftime_entries = scrape_ctftime_writeups(max_pages=30)
    print(f"  Found {len(ctftime_entries)} writeup entries")

    print("\n[2/3] Fetching CTFtime writeup content...")
    ctftime_writeups = []
    for entry in tqdm(ctftime_entries[:200], desc="Fetching"):
        content = fetch_ctftime_writeup(entry["url"])
        if content and len(content) > 100:
            entry["content"] = content
            ctftime_writeups.append(entry)

    save_writeups(ctftime_writeups, prefix="ctftime")

    # 2. GitHub
    print("\n[3/3] Scraping GitHub writeup repos...")
    repos = search_github_repos("ctf writeup", max_repos=50)
    print(f"  Found {len(repos)} repos")

    github_writeups = []
    for repo in tqdm(repos[:20], desc="Repos"):
        wus = fetch_github_writeups(repo["name"], max_files=30)
        github_writeups.extend(wus)

    save_writeups(github_writeups, prefix="github")

    # Summary
    total = len(list(OUTPUT_DIR.glob("*.md")))
    print(f"\n{'=' * 50}")
    print(f"Total writeups in {OUTPUT_DIR}: {total}")


if __name__ == "__main__":
    run_full_scrape()
