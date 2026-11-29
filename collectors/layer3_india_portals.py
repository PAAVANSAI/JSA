import concurrent.futures
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

import httpx
from bs4 import BeautifulSoup
from dateutil import parser as dt_parser

from collectors.base import BaseCollector
from models.job import JobPost

logger = logging.getLogger("JSA.Layer3IndiaPortals")


class IndiaTopPortalsCollector(BaseCollector):
    """
    Layer 3: Direct Pan-India & Remote Tech Portals (Zero API Keys Required)
    1. Internshala Fresher Jobs (AWS / Cloud / DevOps / Linux / SRE) + full detail JD scrape
    2. Remotive DevOps & Cloud JSON API (Remote jobs open worldwide / India)
    3. RemoteOK DevOps Tag JSON API (Remote jobs open globally)
    """

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/json,*/*",
    }

    INTERNSHALA_URLS = [
        "https://internshala.com/jobs/aws,cloud-computing,devops,linux,sre-jobs/fresher/",
        "https://internshala.com/jobs/aws,devops-jobs/",
    ]

    def __init__(self):
        super().__init__(name="Internshala + Remote Portals (Remotive/RemoteOK)", layer=3, self_managed_sweep=True)

    # ------------------------------------------------------------------
    def _fetch_internshala_detail(self, stub: Dict[str, str]) -> JobPost:
        desc = ""
        try:
            with httpx.Client(timeout=10.0, headers=self.HEADERS, follow_redirects=True) as client:
                r = client.get(stub["apply_url"])
                if r.status_code == 200:
                    soup = BeautifulSoup(r.text, "html.parser")
                    about = soup.select_one(".internship_details") or soup.select_one("#details_container")
                    if about:
                        desc = about.get_text(" ", strip=True)
        except Exception as exc:
            logger.debug(f"[Layer3:Internshala] Detail fetch error: {exc}")

        return JobPost(
            title=stub["title"],
            company=stub["company"],
            location=stub["location"],
            apply_url=stub["apply_url"],
            source_layer=3,
            source_name="Internshala (Fresher Jobs)",
            description=desc,
            posted_date=datetime.now(timezone.utc),
            raw_data={"portal": "internshala", "experience_badge": stub.get("exp", "")},
        )

    def _collect_internshala(self) -> List[JobPost]:
        stubs: List[Dict[str, str]] = []
        seen_urls = set()
        relevant_terms = ["aws", "cloud", "devops", "linux", "sre", "docker", "kubernetes", "infrastructure", "platform", "sysadmin"]

        try:
            with httpx.Client(timeout=12.0, headers=self.HEADERS, follow_redirects=True) as client:
                for url in self.INTERNSHALA_URLS:
                    res = client.get(url)
                    if res.status_code != 200:
                        continue
                    soup = BeautifulSoup(res.text, "html.parser")
                    for card in soup.select(".individual_internship"):
                        title_el = card.select_one(".job-title-href") or card.select_one("h3 a")
                        if not title_el:
                            continue
                        title = title_el.get_text(" ", strip=True)
                        if not any(t in title.lower() for t in relevant_terms):
                            continue
                        href = title_el.get("href", "")
                        full_url = f"https://internshala.com{href}" if href.startswith("/") else href
                        if not full_url.startswith("http") or full_url in seen_urls:
                            continue
                        seen_urls.add(full_url)

                        comp_el = card.select_one(".company-name")
                        loc_el = card.select_one(".locations")
                        exp_el = card.select_one(".item_body")
                        stubs.append({
                            "title": title,
                            "company": comp_el.get_text(" ", strip=True) if comp_el else "Internshala Employer",
                            "location": loc_el.get_text(" ", strip=True) if loc_el else "India",
                            "apply_url": full_url.split("?")[0],
                            "exp": exp_el.get_text(" ", strip=True) if exp_el else "",
                        })
        except Exception as exc:
            logger.debug(f"[Layer3:Internshala] Listing error: {exc}")

        posts: List[JobPost] = []
        if stubs:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                posts = list(pool.map(self._fetch_internshala_detail, stubs[:20]))
        return posts

    # ------------------------------------------------------------------
    def _collect_remotive(self) -> List[JobPost]:
        posts: List[JobPost] = []
        try:
            with httpx.Client(timeout=12.0, headers=self.HEADERS) as client:
                res = client.get("https://remotive.com/api/remote-jobs?category=devops&limit=50")
                if res.status_code != 200:
                    return posts
                for item in res.json().get("jobs", []):
                    loc = item.get("candidate_required_location", "") or "Remote"
                    if not any(w in loc.lower() for w in ["worldwide", "anywhere", "india", "global", "apac"]):
                        continue
                    pub = item.get("publication_date")
                    posted_dt = dt_parser.parse(pub).replace(tzinfo=timezone.utc) if pub else None
                    posts.append(JobPost(
                        title=item.get("title", ""),
                        company=item.get("company_name", "Unknown"),
                        location=f"Remote ({loc})",
                        apply_url=item.get("url", ""),
                        source_layer=3,
                        source_name="Remotive (Remote DevOps)",
                        description=item.get("description", "") or "",
                        salary=item.get("salary", None),
                        posted_date=posted_dt,
                        raw_data=item,
                    ))
        except Exception as exc:
            logger.debug(f"[Layer3:Remotive] Note: {exc}")
        return posts

    # ------------------------------------------------------------------
    def _collect_remoteok(self) -> List[JobPost]:
        posts: List[JobPost] = []
        try:
            with httpx.Client(timeout=12.0, headers=self.HEADERS) as client:
                res = client.get("https://remoteok.com/api?tag=devops")
                if res.status_code != 200:
                    return posts
                for item in res.json():
                    if not isinstance(item, dict) or "position" not in item:
                        continue
                    loc = item.get("location", "") or "Worldwide"
                    if loc and not any(w in loc.lower() for w in ["worldwide", "anywhere", "india", "remote", "global"]):
                        continue
                    posted_dt = dt_parser.parse(item["date"]) if item.get("date") else None
                    url = item.get("apply_url") or item.get("url") or ""
                    if not url.startswith("http"):
                        continue
                    posts.append(JobPost(
                        title=item.get("position", ""),
                        company=item.get("company", "Unknown"),
                        location=f"Remote ({loc})",
                        apply_url=url,
                        source_layer=3,
                        source_name="RemoteOK (Remote DevOps)",
                        description=item.get("description", "") or "",
                        posted_date=posted_dt,
                        raw_data=item,
                    ))
        except Exception as exc:
            logger.debug(f"[Layer3:RemoteOK] Note: {exc}")
        return posts

    # ------------------------------------------------------------------
    def collect(self, keywords: List[str], locations: List[str], limit: int = 50) -> List[JobPost]:
        results: List[JobPost] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            f1 = pool.submit(self._collect_internshala)
            f2 = pool.submit(self._collect_remotive)
            f3 = pool.submit(self._collect_remoteok)
            for fut in (f1, f2, f3):
                try:
                    results.extend(fut.result())
                except Exception as exc:
                    logger.warning(f"[Layer3] Worker error: {exc}")

        self.record_run(found=len(results), new=len(results), error=None)
        logger.info(f"[Layer3] Internshala + Remotive + RemoteOK -> {len(results)} candidate jobs")
        return results
