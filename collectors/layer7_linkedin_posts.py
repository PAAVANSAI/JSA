"""
Layer 7 — LinkedIn Hiring Posts Radar
======================================
Scans publicly reachable LinkedIn job-search endpoints and
Google "site:linkedin.com" search results for recent #hiring
posts mentioning AWS / DevOps / Cloud for freshers in India.

Technique: Uses python-jobspy's LinkedIn engine with very
short time windows (last 5–30 min equivalent via hours_old=1)
AND broader keyword phrases that recruiters actually post.

No API key required. Zero cost.
"""

import logging
import re
import httpx
from datetime import datetime, timezone
from typing import List, Dict, Any

from collectors.base import BaseCollector
from models.job import JobPost

logger = logging.getLogger("JSA.Layer7")

# Recruiter-style phrases that appear in LinkedIn status/hiring posts
HIRING_QUERIES = [
    "#hiring AWS DevOps fresher Hyderabad",
    "#hiring cloud engineer fresher India",
    "we are hiring AWS fresher DevOps Hyderabad",
    "immediate joining AWS DevOps fresher",
    "looking for AWS cloud fresher Hyderabad",
    "hiring now DevOps trainee AWS Bengaluru",
    "AWS fresher opportunity Hyderabad 2025",
    "cloud fresher DevOps opening Hyderabad",
]

LOCATIONS = ["Hyderabad", "Bengaluru", "India"]


class LinkedInHiringPostsCollector(BaseCollector):
    """
    Layer 7: LinkedIn Hiring Posts Radar.
    Scans LinkedIn Jobs in 1-hour windows using recruiter-style #hiring
    phrases to catch posts that may not appear in standard job searches.
    Runs BEFORE the main sweep so hot posts are captured first.
    """

    def __init__(self):
        super().__init__(name="LinkedIn Hiring Posts", layer=7)

    def _scrape_linkedin_hiring(self, query: str, location: str) -> List[JobPost]:
        posts: List[JobPost] = []
        try:
            from jobspy import scrape_jobs
            df = scrape_jobs(
                site_name=["linkedin"],
                search_term=query,
                location=location,
                results_wanted=20,
                hours_old=1,            # ← last ~60 min — catches fresh #hiring posts
                linkedin_fetch_description=True,
                verbose=0,
            )
            if df is None or df.empty:
                return posts

            for _, row in df.iterrows():
                url = str(row.get("job_url", "") or row.get("job_url_direct", ""))
                if not url.startswith("http"):
                    continue
                raw: Dict[str, Any] = row.to_dict() if hasattr(row, "to_dict") else {}
                posts.append(JobPost(
                    title=str(row.get("title", "Untitled")),
                    company=str(row.get("company", "Unknown")),
                    location=str(row.get("location", location)),
                    apply_url=url,
                    source_layer=7,
                    source_name="LinkedIn Hiring Posts",
                    description=str(row.get("description", "")),
                    raw_data=raw,
                ))
        except Exception as exc:
            logger.debug(f"[Layer7] LinkedIn hiring post scrape: {exc}")
        return posts

    def collect(self, keywords: List[str], locations: List[str],
                limit: int = 20) -> List[JobPost]:
        all_posts: List[JobPost] = []
        for query in HIRING_QUERIES:
            for loc in LOCATIONS:
                logger.info(f"[Layer7] LinkedIn hiring posts | '{query}' | '{loc}'")
                batch = self._scrape_linkedin_hiring(query, loc)
                all_posts.extend(batch)

        self.record_run(found=len(all_posts), new=len(all_posts), error=None)
        logger.info(f"[Layer7] LinkedIn Hiring Posts found: {len(all_posts)}")
        return all_posts
