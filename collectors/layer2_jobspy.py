import logging
import re
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from collectors.base import BaseCollector
from models.job import JobPost

logger = logging.getLogger("JSA.Layer2")

# ---------------------------------------------------------------------------
# SEARCH TARGETS: 12 precise entry-level query variants across all 3 cities
# ---------------------------------------------------------------------------
SWEEP_QUERIES = [
    # Core AWS + DevOps entry-level
    ("AWS DevOps Engineer fresher",          ["Hyderabad", "Bengaluru", "Remote"]),
    ("AWS Cloud Engineer entry level",        ["Hyderabad", "Bengaluru"]),
    ("Junior AWS DevOps",                     ["Hyderabad", "Bengaluru", "India"]),
    ("AWS Fresher",                           ["Hyderabad", "Bengaluru", "India"]),
    # Tooling-based
    ("Terraform Jenkins Docker AWS fresher",  ["Hyderabad", "Bengaluru"]),
    ("Kubernetes AWS DevOps entry level",     ["Hyderabad", "Bengaluru"]),
    # Cloud support / infra
    ("Cloud Support Engineer AWS",            ["Hyderabad", "Bengaluru", "Remote"]),
    ("DevOps trainee fresher India",          ["Hyderabad", "Bengaluru"]),
    ("AWS SRE fresher",                       ["Hyderabad", "Bengaluru", "India"]),
    # Naukri/India specific phrasing
    ("AWS DevOps 0 to 2 years",              ["Hyderabad", "Bengaluru", "India"]),
    ("Cloud Engineer fresher Hyderabad",      ["Hyderabad"]),
    ("Linux AWS fresher trainee",             ["Hyderabad", "Bengaluru", "India"]),
]

# Sites to scrape per query  (google removed – too generic, adds noise)
ALL_SITES = ["indeed", "linkedin", "glassdoor", "naukri"]


class JobSpyCollector(BaseCollector):
    """
    Layer 2: Aggressive multi-portal scraping via python-jobspy.
    Runs 12 targeted entry-level query variants across LinkedIn, Indeed, Glassdoor & Naukri.
    Deduplication happens downstream; here we maximise raw coverage.
    """

    def __init__(self, sites: Optional[List[str]] = None, enable_naukri: bool = True):
        super().__init__(name="JobSpy (Portals)", layer=2)
        # Always include naukri on GitHub Actions (Indian IP via ubuntu-latest)
        self.sites = sites or ALL_SITES

    # ------------------------------------------------------------------
    def _scrape_one(self, site: str, query: str, location: str,
                    results_wanted: int = 40) -> List[JobPost]:
        """Scrape a single (site, query, location) combo. Returns raw JobPost list."""
        from jobspy import scrape_jobs  # lazy import so ImportError is handled upstream
        posts: List[JobPost] = []
        try:
            df = scrape_jobs(
                site_name=[site],
                search_term=query,
                location=location,
                results_wanted=results_wanted,
                hours_old=48,           # 48 h window → catches overnight postings
                country_indeed="India",
                linkedin_fetch_description=True,   # pull full JD from LinkedIn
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
                    source_layer=2,
                    source_name=f"JobSpy: {site.capitalize()}",
                    description=str(row.get("description", "")),
                    raw_data=raw,
                ))
        except Exception as exc:
            logger.warning(f"[Layer2] {site} / '{query}' / '{location}': {exc}")
        return posts

    # ------------------------------------------------------------------
    def collect(self, keywords: List[str], locations: List[str],
                limit: int = 40) -> List[JobPost]:
        """
        Called by the inbox for every sweep query.
        We IGNORE the caller's keywords/locations and instead run ALL 12 sweep
        variants so every portal call with the full set of targeted phrases.
        (Results are deduplicated downstream by fingerprint.)
        """
        try:
            import jobspy  # noqa – just check the library is available
        except ImportError:
            msg = "python-jobspy is not installed. Run: pip install python-jobspy"
            logger.error(msg)
            self.record_run(found=0, new=0, error=msg)
            return []

        all_posts: List[JobPost] = []
        portal_errors: List[str] = []

        for query, locs in SWEEP_QUERIES:
            for loc in locs:
                for site in self.sites:
                    logger.info(f"[Layer2] {site} | '{query}' | '{loc}'")
                    batch = self._scrape_one(site, query, loc, results_wanted=limit)
                    all_posts.extend(batch)

        self.record_run(
            found=len(all_posts),
            new=len(all_posts),
            error="; ".join(portal_errors) if portal_errors else None,
        )
        logger.info(f"[Layer2] Total raw collected: {len(all_posts)}")
        return all_posts
