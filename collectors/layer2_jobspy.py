import concurrent.futures
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from dateutil import parser as dt_parser

from collectors.base import BaseCollector
from models.job import JobPost

logger = logging.getLogger("JSA.Layer2")

# High-yield SHORT 1-2 word search queries!
# Portal search engines (Indeed/Naukri/Glassdoor) use strict AND matching, so
# short queries return 5x-10x more listings for downstream scorer filtering.
SWEEP_PLANS: List[Tuple[str, str]] = [
    ("AWS",                       "India"),
    ("DevOps",                    "India"),
    ("Cloud Support",             "India"),
    ("AWS Fresher",               "India"),
    ("Site Reliability Engineer", "India"),
    ("Linux Administrator",       "India"),
    ("AWS DevOps",                "Hyderabad"),
    ("AWS DevOps",                "Bengaluru"),
    ("DevOps AWS",                "Remote"),
]

DEFAULT_SITES = ["indeed", "linkedin", "glassdoor", "naukri"]


class JobSpyCollector(BaseCollector):
    """
    Layer 2: Concurrent Multi-Portal Scraper via python-jobspy.
    Covers LinkedIn, Indeed, Glassdoor & Naukri across 9 pan-India / Remote queries.
    Self-managed sweep: runs once per pipeline cycle with one worker per portal
    so rate-limits remain isolated and runtime stays ~45–75 seconds.
    """

    def __init__(self, sites: Optional[List[str]] = None, enable_naukri: bool = True):
        super().__init__(name="JobSpy (LinkedIn/Indeed/Naukri/Glassdoor)", layer=2, self_managed_sweep=True)
        chosen = list(sites or DEFAULT_SITES)
        if enable_naukri and "naukri" not in chosen:
            chosen.append("naukri")
        # Drop google if configured since LinkedIn/Indeed/Naukri/Glassdoor are higher signal
        self.sites = [s for s in chosen if s != "google"]

    @staticmethod
    def _parse_posted_date(val: Any) -> Optional[datetime]:
        if val is None or str(val).lower() in ("nan", "nat", "none", ""):
            return None
        try:
            dt = dt_parser.parse(str(val))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except Exception:
            return None

    def _scrape_site(self, site: str, limit_per_query: int = 30) -> Tuple[List[JobPost], List[str]]:
        from jobspy import scrape_jobs
        posts: List[JobPost] = []
        errors: List[str] = []

        for query, location in SWEEP_PLANS:
            try:
                logger.info(f"[Layer2:{site}] '{query}' in '{location}'")
                df = scrape_jobs(
                    site_name=[site],
                    search_term=query,
                    location=location,
                    results_wanted=limit_per_query,
                    hours_old=48,
                    country_indeed="India",
                    linkedin_fetch_description=False,   # Enriched selectively downstream to avoid 429 & timeouts
                    verbose=0,
                )
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        url = str(row.get("job_url", "") or row.get("job_url_direct", ""))
                        if not url.startswith("http"):
                            continue
                        raw: Dict[str, Any] = row.to_dict() if hasattr(row, "to_dict") else {}
                        exp_lvl = str(raw.get("job_level", "") or raw.get("experience_range", "") or "")
                        posts.append(JobPost(
                            title=str(row.get("title", "Untitled")),
                            company=str(row.get("company", "Unknown")),
                            location=str(row.get("location", location)),
                            apply_url=url,
                            source_layer=2,
                            source_name=f"JobSpy: {site.capitalize()}",
                            description=str(row.get("description", "") or ""),
                            posted_date=self._parse_posted_date(row.get("date_posted")),
                            experience_level=exp_lvl,
                            raw_data=raw,
                        ))
                time.sleep(0.5)
            except Exception as exc:
                msg = f"{site}/{query}: {exc}"
                logger.debug(f"[Layer2] {msg}")
                errors.append(msg)

        return posts, errors

    def collect(self, keywords: List[str], locations: List[str], limit: int = 30) -> List[JobPost]:
        try:
            from jobspy import scrape_jobs  # noqa: F401
        except ImportError as exc:
            msg = f"python-jobspy import failed: {exc}"
            logger.error(msg)
            self.record_run(found=0, new=0, error=msg)
            return []

        all_posts: List[JobPost] = []
        all_errors: List[str] = []

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(self.sites))) as pool:
            futs = {pool.submit(self._scrape_site, site, limit): site for site in self.sites}
            for fut in concurrent.futures.as_completed(futs):
                try:
                    batch, errs = fut.result()
                    all_posts.extend(batch)
                    all_errors.extend(errs)
                except Exception as exc:
                    all_errors.append(str(exc))

        self.record_run(
            found=len(all_posts),
            new=len(all_posts),
            error="; ".join(all_errors[:3]) if all_errors and not all_posts else None,
        )
        logger.info(f"[Layer2] Parallel sweep across {self.sites} -> {len(all_posts)} raw jobs")
        return all_posts
