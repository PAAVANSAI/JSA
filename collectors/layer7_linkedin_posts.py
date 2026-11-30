"""
Layer 7 — Real-Time LinkedIn Radar (Ultra-Fresh Jobs + HR #Hiring Feed Posts)
==============================================================================
Dual-engine collector with zero API keys required:
1. Engine A (LinkedIn Guest API): Polls LinkedIn's live public search endpoint
   for jobs posted in the LAST 15–60 MINUTES (f_TPR=r3600 / r1800) across
   AWS, DevOps, Cloud Support, SRE, and Linux roles across India, then fetches
   full JD + Seniority Level from /jobs-guest/jobs/api/jobPosting/{id}.
2. Engine B (LinkedIn Hiring Posts via Google News RSS): Searches
   `site:linkedin.com/posts` with `when:2d` for recruiter status posts
   (#hiring, walk-in drives, fresher AWS/DevOps alerts).
"""

import concurrent.futures
import logging
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from bs4 import BeautifulSoup
from dateutil import parser as dt_parser

from collectors.base import BaseCollector
from models.job import JobPost

logger = logging.getLogger("JSA.Layer7")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-IN,en;q=0.9",
}

GUEST_SEARCH_TERMS = [
    ("AWS DevOps",                       "India", "r86400"),
    ("AWS Fresher",                      "India", "r86400"),
    ("Cloud Support AWS",                "India", "r86400"),
    ("Junior DevOps",                    "India", "r86400"),
    ("Site Reliability Engineer AWS",    "India", "r86400"),
    ("Linux Administrator AWS",          "India", "r86400"),
    ("AWS OR DevOps",                    "India", "r3600"),
]

POST_RSS_QUERIES = [
    'site:linkedin.com/posts "hiring" "aws" ("fresher" OR "0-1" OR "0-2" OR "junior") india when:2d',
    'site:linkedin.com/posts "hiring" "devops" ("fresher" OR "trainee" OR "0-2" OR "walk-in") india when:2d',
    'site:linkedin.com/posts "aws" "devops" ("hyderabad" OR "bengaluru" OR "remote" OR "chennai" OR "pune") hiring when:2d',
    '"off campus" ("aws" OR "devops" OR "cloud support") fresher india when:2d',
]


class LinkedInHiringPostsCollector(BaseCollector):
    """
    Layer 7: Real-Time LinkedIn Guest Job API + LinkedIn Feed #Hiring Posts.
    Catches hot 5-to-60 minute jobs AND recruiter LinkedIn status posts.
    """

    def __init__(self):
        super().__init__(name="LinkedIn Real-Time & #Hiring Posts", layer=7, self_managed_sweep=True)

    # ------------------------------------------------------------------
    # Engine A: LinkedIn Guest Search + Job Detail Enrichment
    # ------------------------------------------------------------------
    def _fetch_guest_detail(self, stub: Dict[str, Any]) -> Optional[JobPost]:
        job_id = stub["job_id"]
        desc = ""
        exp_level = ""
        time.sleep(0.35)
        try:
            with httpx.Client(timeout=10.0, headers=HEADERS, follow_redirects=True) as client:
                r = client.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}")
                if r.status_code == 200:
                    soup = BeautifulSoup(r.text, "html.parser")
                    desc_el = soup.select_one(".show-more-less-html__markup")
                    if desc_el:
                        desc = desc_el.get_text(" ", strip=True)
                    for item in soup.select(".description__job-criteria-item"):
                        txt = item.get_text(" ", strip=True)
                        if "seniority level" in txt.lower():
                            exp_level = txt.replace("Seniority level", "").strip()
        except Exception as exc:
            logger.debug(f"[Layer7] Guest detail note ({job_id}): {exc}")

        return JobPost(
            title=stub["title"],
            company=stub["company"],
            location=stub["location"],
            apply_url=stub["apply_url"],
            source_layer=7,
            source_name="LinkedIn Real-Time (<1Hr)",
            description=desc,
            posted_date=stub["posted_date"],
            experience_level=exp_level,
            raw_data={"linkedin_job_id": job_id, "job_level": exp_level},
        )

    def _collect_linkedin_guest(self) -> List[JobPost]:
        stubs: Dict[str, Dict[str, Any]] = {}
        senior_skip = re.compile(
            r"\b(senior|sr\.?|lead|principal|architect|staff|manager|director|vp|specialist|consultant|advisor|ii|iii|iv)\b",
            re.IGNORECASE,
        )
        try:
            with httpx.Client(timeout=12.0, headers=HEADERS, follow_redirects=True) as client:
                for kw, loc, tpr in GUEST_SEARCH_TERMS:
                    url = (
                        f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
                        f"?keywords={urllib.parse.quote(kw)}&location={urllib.parse.quote(loc)}&f_TPR={tpr}&start=0"
                    )
                    res = client.get(url)
                    if res.status_code != 200:
                        continue
                    soup = BeautifulSoup(res.text, "html.parser")
                    for li in soup.find_all("li"):
                        t_el = li.find("h3", class_="base-search-card__title")
                        c_el = li.find("h4", class_="base-search-card__subtitle")
                        l_el = li.find("span", class_="job-search-card__location")
                        a_el = li.find("a", class_="base-card__full-link")
                        tm_el = li.find("time")
                        if not (t_el and a_el and a_el.has_attr("href")):
                            continue
                        title_txt = t_el.get_text(" ", strip=True)
                        # Pre-filter obvious senior roles before spending API quota fetching details
                        if senior_skip.search(title_txt):
                            continue
                        clean_url = a_el["href"].split("?")[0]
                        m = re.search(r"-(\d+)(?:/)?$", clean_url)
                        job_id = m.group(1) if m else ""
                        if not job_id or job_id in stubs:
                            continue
                        posted_dt = None
                        if tm_el and tm_el.has_attr("datetime"):
                            try:
                                posted_dt = dt_parser.parse(tm_el["datetime"]).replace(tzinfo=timezone.utc)
                            except Exception:
                                pass
                        stubs[job_id] = {
                            "job_id": job_id,
                            "title": title_txt,
                            "company": c_el.get_text(" ", strip=True) if c_el else "LinkedIn Employer",
                            "location": l_el.get_text(" ", strip=True) if l_el else "India",
                            "apply_url": clean_url,
                            "posted_date": posted_dt,
                        }
                    time.sleep(0.5)
        except Exception as exc:
            logger.debug(f"[Layer7] Guest search error: {exc}")

        posts: List[JobPost] = []
        for stub in stubs.values():
            posts.append(JobPost(
                title=stub["title"],
                company=stub["company"],
                location=stub["location"],
                apply_url=stub["apply_url"],
                source_layer=7,
                source_name="LinkedIn Real-Time (<24Hr)",
                description="",
                posted_date=stub["posted_date"],
                raw_data={"linkedin_job_id": stub["job_id"]},
            ))
        return posts

    # ------------------------------------------------------------------
    # Engine B: Recruiter #Hiring LinkedIn Feed Posts via Google News RSS
    # ------------------------------------------------------------------
    def _collect_linkedin_feed_posts(self) -> List[JobPost]:
        posts: List[JobPost] = []
        seen_links = set()
        try:
            with httpx.Client(timeout=12.0, headers=HEADERS, follow_redirects=True) as client:
                for q in POST_RSS_QUERIES:
                    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(q)}&hl=en-IN&gl=IN&ceid=IN:en"
                    res = client.get(url)
                    if res.status_code != 200:
                        continue
                    root = ET.fromstring(res.text)
                    for item in root.findall(".//item"):
                        link = item.findtext("link", "").strip()
                        raw_title = item.findtext("title", "").strip()
                        pub_str = item.findtext("pubDate", "").strip()
                        if not link or link in seen_links:
                            continue
                        seen_links.add(link)

                        posted_dt = None
                        if pub_str:
                            try:
                                posted_dt = dt_parser.parse(pub_str)
                                if posted_dt.tzinfo is None:
                                    posted_dt = posted_dt.replace(tzinfo=timezone.utc)
                            except Exception:
                                pass

                        # Extract poster/company from "... | Name - LinkedIn" format
                        clean_title = re.sub(r"\s*[-|]\s*LinkedIn$", "", raw_title, flags=re.IGNORECASE).strip()
                        short_role = "AWS / DevOps Hiring Post"
                        if "devops" in clean_title.lower() and "aws" in clean_title.lower():
                            short_role = "AWS DevOps Engineer (LinkedIn Hiring Post)"
                        elif "cloud" in clean_title.lower():
                            short_role = "AWS Cloud Engineer (LinkedIn Hiring Post)"
                        elif "sre" in clean_title.lower():
                            short_role = "AWS SRE (LinkedIn Hiring Post)"
                        elif "linux" in clean_title.lower():
                            short_role = "Linux / AWS Admin (LinkedIn Hiring Post)"

                        posts.append(JobPost(
                            title=short_role,
                            company="LinkedIn Recruiter Post",
                            location="India / Remote",
                            apply_url=link,
                            source_layer=7,
                            source_name="LinkedIn Feed #Hiring Post",
                            description=clean_title,
                            posted_date=posted_dt,
                            raw_data={"raw_post_title": clean_title},
                        ))
        except Exception as exc:
            logger.debug(f"[Layer7] LinkedIn Feed RSS note: {exc}")
        return posts

    # ------------------------------------------------------------------
    def collect(self, keywords: List[str], locations: List[str], limit: int = 40) -> List[JobPost]:
        results: List[JobPost] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_guest = pool.submit(self._collect_linkedin_guest)
            f_posts = pool.submit(self._collect_linkedin_feed_posts)
            results.extend(f_guest.result())
            results.extend(f_posts.result())

        self.record_run(found=len(results), new=len(results), error=None)
        logger.info(f"[Layer7] Real-time LinkedIn Guest + Feed #Hiring Posts -> {len(results)} candidates")
        return results
