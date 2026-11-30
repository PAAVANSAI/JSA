import concurrent.futures
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

import httpx
from dateutil import parser as dt_parser

from collectors.base import BaseCollector
from models.job import JobPost

logger = logging.getLogger("JSA.Layer1")

# Role / stack terms covering all Paavansai's target domains (A2)
ROLE_TERMS = [
    "aws", "devops", "cloud", "sre", "site reliability", "platform",
    "infrastructure", "linux", "kubernetes", "docker", "terraform",
    "ci/cd", "jenkins", "sysadmin", "system admin", "systems engineer",
    "release engineer", "build engineer", "support engineer", "devsecops",
    "operations engineer", "it analyst", "graduate engineer trainee",
]

# Anywhere in India + Global Remote (A4)
INDIA_OR_REMOTE_TERMS = [
    "india", "hyderabad", "bengaluru", "bangalore", "pune", "chennai",
    "mumbai", "delhi", "ncr", "noida", "gurugram", "gurgaon", "kolkata",
    "ahmedabad", "kochi", "trivandrum", "remote", "anywhere", "apac",
    "work from home", "wfh", "hybrid - india",
]


def _parse_iso_dt(val: Any) -> Optional[datetime]:
    if not val:
        return None
    try:
        if isinstance(val, (int, float)):
            # Lever uses epoch milliseconds
            ts = val / 1000.0 if val > 1e11 else float(val)
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        dt = dt_parser.parse(str(val))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


class CareerPagesCollector(BaseCollector):
    """
    Layer 1: Direct Company Career Page ATS APIs
    Covers Greenhouse, Lever, SmartRecruiters, and Ashby across 31+ verified
    Indian unicorns & global MNCs using concurrent execution (~3 seconds total).
    Cost: ₹0 | Authority: Direct official company links.
    """

    def __init__(self, target_companies: List[Dict[str, str]] = None):
        super().__init__(name="Career Page ATS APIs", layer=1, self_managed_sweep=True)
        self.target_companies = target_companies or []

    # ------------------------------------------------------------------
    def _fetch_greenhouse(self, company_name: str, slug: str) -> List[JobPost]:
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
        posts: List[JobPost] = []
        try:
            with httpx.Client(timeout=12.0) as client:
                res = client.get(url)
                if res.status_code != 200:
                    return posts
                for item in res.json().get("jobs", []):
                    title = item.get("title", "")
                    job_id = item.get("id", "")
                    raw_apply_url = item.get("absolute_url", "")
                    if "boards-api.greenhouse.io" in raw_apply_url or not raw_apply_url:
                        apply_url = f"https://job-boards.greenhouse.io/{slug}/jobs/{job_id}"
                    elif "boards.greenhouse.io" in raw_apply_url:
                        apply_url = raw_apply_url.replace("boards.greenhouse.io", "job-boards.greenhouse.io")
                    else:
                        apply_url = raw_apply_url

                    location = item.get("location", {}).get("name", "India")
                    posted_dt = _parse_iso_dt(item.get("updated_at") or item.get("first_published"))
                    posts.append(JobPost(
                        title=title,
                        company=company_name,
                        location=location,
                        apply_url=apply_url,
                        source_layer=1,
                        source_name=f"Career Page: Greenhouse ({company_name})",
                        description=item.get("content", "") or "",
                        posted_date=posted_dt,
                        raw_data=item,
                    ))
        except Exception as e:
            logger.debug(f"Greenhouse fetch note ({company_name}): {e}")
        return posts

    # ------------------------------------------------------------------
    def _fetch_lever(self, company_name: str, slug: str) -> List[JobPost]:
        url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
        posts: List[JobPost] = []
        try:
            with httpx.Client(timeout=12.0) as client:
                res = client.get(url)
                if res.status_code != 200:
                    return posts
                for item in res.json():
                    title = item.get("text", "")
                    apply_url = item.get("hostedUrl", "")
                    categories = item.get("categories", {})
                    location = categories.get("location", "India") or "India"
                    desc = item.get("descriptionPlain", "") or item.get("description", "") or ""
                    # Include list requirements/qualifications for accurate experience matching
                    for lst in item.get("lists", []):
                        desc += " " + lst.get("text", "") + " " + lst.get("content", "")
                    posted_dt = _parse_iso_dt(item.get("createdAt"))
                    posts.append(JobPost(
                        title=title,
                        company=company_name,
                        location=location,
                        apply_url=apply_url,
                        source_layer=1,
                        source_name=f"Career Page: Lever ({company_name})",
                        description=desc,
                        posted_date=posted_dt,
                        raw_data=item,
                    ))
        except Exception as e:
            logger.debug(f"Lever fetch note ({company_name}): {e}")
        return posts

    # ------------------------------------------------------------------
    def _fetch_smartrecruiters(self, company_name: str, slug: str) -> List[JobPost]:
        url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100"
        posts: List[JobPost] = []
        try:
            with httpx.Client(timeout=12.0) as client:
                res = client.get(url)
                if res.status_code != 200:
                    return posts
                for item in res.json().get("content", []):
                    title = item.get("name", "")
                    job_id = item.get("id", "")
                    loc_data = item.get("location", {})
                    city = loc_data.get("city", "")
                    country = loc_data.get("country", "")
                    remote = loc_data.get("remote", False)
                    location = f"{city}, {country}".strip(", ") or ("Remote" if remote else "India")
                    if remote and "remote" not in location.lower():
                        location = f"{location} (Remote)"

                    # Pre-filter by title + location before fetching detail JD (saves HTTP calls)
                    title_l = title.lower()
                    loc_l = location.lower()
                    if not (any(r in title_l for r in ROLE_TERMS) and any(c in loc_l for c in INDIA_OR_REMOTE_TERMS)):
                        continue

                    desc = ""
                    try:
                        det = client.get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{job_id}")
                        if det.status_code == 200:
                            sections = det.json().get("jobAd", {}).get("sections", {})
                            desc = " ".join(
                                sec.get("text", "") for sec in sections.values() if isinstance(sec, dict)
                            )
                    except Exception:
                        pass

                    exp_lvl = (item.get("experienceLevel") or {}).get("label", "")
                    posted_dt = _parse_iso_dt(item.get("releasedDate"))
                    posts.append(JobPost(
                        title=title,
                        company=company_name,
                        location=location,
                        apply_url=f"https://jobs.smartrecruiters.com/{slug}/{job_id}",
                        source_layer=1,
                        source_name=f"Career Page: SmartRecruiters ({company_name})",
                        description=desc,
                        experience_level=exp_lvl,
                        posted_date=posted_dt,
                        raw_data=item,
                    ))
        except Exception as e:
            logger.debug(f"SmartRecruiters fetch note ({company_name}): {e}")
        return posts

    # ------------------------------------------------------------------
    def _fetch_ashby(self, company_name: str, slug: str) -> List[JobPost]:
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        posts: List[JobPost] = []
        try:
            with httpx.Client(timeout=12.0) as client:
                res = client.get(url)
                if res.status_code != 200:
                    return posts
                for item in res.json().get("jobs", []):
                    title = item.get("title", "")
                    apply_url = item.get("jobUrl") or item.get("applyUrl") or ""
                    if not apply_url:
                        continue
                    location = item.get("location", "") or ("Remote" if item.get("isRemote") else "India")
                    if item.get("isRemote") and "remote" not in location.lower():
                        location = f"{location} (Remote)"
                    desc = item.get("descriptionPlain", "") or item.get("descriptionHtml", "") or ""
                    posted_dt = _parse_iso_dt(item.get("publishedAt"))
                    posts.append(JobPost(
                        title=title,
                        company=company_name,
                        location=location,
                        apply_url=apply_url,
                        source_layer=1,
                        source_name=f"Career Page: Ashby ({company_name})",
                        description=desc,
                        posted_date=posted_dt,
                        raw_data=item,
                    ))
        except Exception as e:
            logger.debug(f"Ashby fetch note ({company_name}): {e}")
        return posts

    # ------------------------------------------------------------------
    def _fetch_amazon_india(self) -> List[JobPost]:
        """Direct JSON API for Amazon & AWS India career portal (amazon.jobs)."""
        posts: List[JobPost] = []
        seen_ids = set()
        queries = ["Cloud+Support", "DevOps", "AWS+Cloud", "Systems+Engineer"]
        try:
            with httpx.Client(timeout=12.0, headers={"User-Agent": "Mozilla/5.0"}) as client:
                for q in queries:
                    url = f"https://www.amazon.jobs/en/search.json?base_query={q}&country=IND&sort=recent&result_limit=25"
                    res = client.get(url)
                    if res.status_code != 200:
                        continue
                    for item in res.json().get("jobs", []):
                        jid = item.get("id_icims") or item.get("id")
                        if not jid or jid in seen_ids or item.get("is_manager"):
                            continue
                        seen_ids.add(jid)
                        title = item.get("title", "")
                        desc = " ".join([
                            item.get("basic_qualifications", "") or "",
                            item.get("preferred_qualifications", "") or "",
                            item.get("description_short", "") or "",
                            item.get("description", "") or "",
                        ])
                        exp_lvl = "Internship / University" if (item.get("is_intern") or item.get("university_job")) else ""
                        posted_dt = _parse_iso_dt(item.get("posted_date"))
                        loc = item.get("normalized_location") or item.get("location") or "India"
                        posts.append(JobPost(
                            title=title,
                            company=item.get("company_name") or "Amazon / AWS India",
                            location=loc,
                            apply_url=f"https://www.amazon.jobs{item.get('job_path', '')}",
                            source_layer=1,
                            source_name="Career Page: Amazon.jobs (India Direct)",
                            description=desc,
                            posted_date=posted_dt,
                            experience_level=exp_lvl,
                            raw_data=item,
                        ))
        except Exception as e:
            logger.debug(f"Amazon India direct fetch note: {e}")
        return posts

    # ------------------------------------------------------------------
    def _collect_company(self, comp: Dict[str, str]) -> List[JobPost]:
        name = comp["name"]
        ats = comp.get("ats", "").lower()
        slug = comp.get("slug", "")
        if ats == "greenhouse":
            fetched = self._fetch_greenhouse(name, slug)
        elif ats == "lever":
            fetched = self._fetch_lever(name, slug)
        elif ats == "smartrecruiters":
            fetched = self._fetch_smartrecruiters(name, slug)
        elif ats == "ashby":
            fetched = self._fetch_ashby(name, slug)
        else:
            fetched = []

        matched: List[JobPost] = []
        for job in fetched:
            title_l = job.title.lower()
            desc_l = (job.description or "").lower()
            loc_l = job.location.lower()
            kw_match = any(t in title_l or t in desc_l for t in ROLE_TERMS)
            loc_match = any(c in loc_l for c in INDIA_OR_REMOTE_TERMS)
            if kw_match and loc_match:
                matched.append(job)
        return matched

    def collect(self, keywords: List[str], locations: List[str], limit: int = 100) -> List[JobPost]:
        results: List[JobPost] = []
        errors = 0

        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            futures = [pool.submit(self._collect_company, comp) for comp in self.target_companies]
            futures.append(pool.submit(self._fetch_amazon_india))
            for fut in concurrent.futures.as_completed(futures):
                try:
                    results.extend(fut.result())
                except Exception as exc:
                    errors += 1
                    logger.warning(f"[Layer1] Worker error: {exc}")

        self.record_run(
            found=len(results),
            new=len(results),
            error="Partial errors" if errors > 0 else None,
        )
        logger.info(f"[Layer1] Concurrent sweep across {len(self.target_companies)} ATS boards + Amazon India -> {len(results)} candidate jobs")
        return results
