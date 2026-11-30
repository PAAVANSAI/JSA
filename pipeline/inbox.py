import concurrent.futures
import html
import logging
from typing import List, Dict, Any
from models.job import JobPost, CollectorHealth
from collectors.base import BaseCollector
from collectors.layer1_career_pages import CareerPagesCollector
from collectors.layer2_jobspy import JobSpyCollector
from collectors.layer3_apify import ApifyIndiaPortalsCollector
from collectors.layer3_india_portals import IndiaTopPortalsCollector
from collectors.layer4_google_jobs import GoogleJobsCollector
from collectors.layer5_web_search import WebSearchAICollector
from collectors.layer6_alerts import CommunityAlertsCollector
from collectors.layer7_linkedin_posts import LinkedInHiringPostsCollector

from pipeline.deduplicator import Deduplicator
from pipeline.scam_detector import ScamDetector
from pipeline.scorer import MatchScorer
from pipeline.resume_generator import ResumeGenerator
from pipeline.pdf_converter import PDFResumeBuilder
from pipeline.cold_pitch_generator import ColdPitchGenerator
from pipeline.company_intelligence import CompanyIntelligence
from pipeline.tracker import ApplicationTracker
from pipeline.link_validator import LinkValidator
from notifiers.telegram import TelegramNotifier
from config.settings import settings

logger = logging.getLogger("JSA.Inbox")

class UnifiedInboxManager:
    """
    Central orchestration engine for Charugundla Paavansai's Job Search Automation.
    Features:
    1. Multi-layer scanning (Career ATS + LinkedIn, Naukri, Indeed, Glassdoor, Foundit).
    2. Strict 24-hour filter & precision AWS/DevOps match scoring (>= 60%).
    3. Company salary intelligence and ratings.
    4. Auto-generated 1-tap copy cold pitches for LinkedIn & Email.
    5. Automatic PDF resume builder & Telegram document delivery.
    6. Persistent Excel/CSV Application Funnel Tracker.
    """
    def __init__(self):
        self.collectors: List[BaseCollector] = []
        self._register_collectors()
        
        self.deduplicator = Deduplicator(db_path=settings.db_path)
        self.scam_detector = ScamDetector()
        self.scorer = MatchScorer(profile_path="config/master_profile.json")
        self.html_resume_gen = ResumeGenerator(profile_path="config/master_profile.json")
        self.pdf_builder = PDFResumeBuilder(profile_path="config/master_profile.json")
        self.tracker = ApplicationTracker()
        self.notifier = TelegramNotifier()

    def _register_collectors(self):
        # Layer 1: Always on (Free, fast career page APIs)
        if settings.layer1_enabled:
            self.collectors.append(CareerPagesCollector(target_companies=settings.layer1_companies))
        
        # Layer 2: JobSpy (Naukri, LinkedIn, Indeed, Glassdoor)
        if settings.layer2_enabled:
            self.collectors.append(JobSpyCollector(
                sites=settings.jobspy_sites, 
                enable_naukri=settings.jobspy_enable_naukri_local
            ))

        # Layer 3: India Top Portals (Foundit, Shine, etc.)
        self.collectors.append(IndiaTopPortalsCollector())
        if settings.layer3_enabled:
            self.collectors.append(ApifyIndiaPortalsCollector(
                api_token=settings.apify_token,
                monthly_budget_usd=settings.apify_monthly_budget_usd
            ))

        # Layer 4: Google Jobs API
        if settings.layer4_enabled:
            self.collectors.append(GoogleJobsCollector(api_key=settings.jsearch_api_key))

        # Layer 5: Web Search
        if settings.layer5_enabled:
            self.collectors.append(WebSearchAICollector(api_key=settings.tavily_api_key))

        # Layer 6: Alerts
        self.collectors.append(CommunityAlertsCollector())

        # Layer 7: LinkedIn Hiring Posts (last 60 min #hiring posts)
        self.collectors.append(LinkedInHiringPostsCollector())

    def run_cycle(self, keywords: List[str] = None, locations: List[str] = None) -> Dict[str, Any]:
        keywords = keywords or ["AWS", "DevOps"]
        locations = locations or ["Hyderabad", "Bengaluru", "Remote"]
        return self._execute_harvest_pipeline([(keywords, locations)])

    def run_sweep(self) -> Dict[str, Any]:
        """
        Comprehensive multi-query sweep targeting all relevant AWS & DevOps entry-level roles.
        Layer 2 (JobSpyCollector) now handles its own 12-query internal sweep, so we pass
        only a single trigger call. Other layers (L1 career pages, L3 portals, L7 posts) are
        called with the full set of query variants.
        """
        # These variants drive L1 (career pages) and L3/L7 filtering.
        # Layer2 ignores these and runs its own SWEEP_QUERIES internally.
        sweeps = [
            (["AWS", "DevOps"],             ["Hyderabad", "Bengaluru", "Remote"]),
            (["AWS", "Fresher"],             ["Hyderabad", "Bengaluru", "India"]),
            (["Junior", "AWS", "DevOps"],    ["Hyderabad", "Bengaluru", "India"]),
            (["AWS", "Cloud", "Support"],    ["Hyderabad", "Bengaluru", "Remote"]),
            (["AWS", "Docker", "Jenkins"],   ["Hyderabad", "Bengaluru", "India"]),
            (["AWS", "Terraform", "Linux"],  ["Hyderabad", "Bengaluru"]),
            (["Cloud", "DevOps", "trainee"], ["Hyderabad", "Bengaluru", "India"]),
            (["AWS", "SRE", "fresher"],      ["Hyderabad", "Bengaluru", "India"]),
        ]
        logger.info("Initiating comprehensive 8-query sweep across India tech hubs...")
        return self._execute_harvest_pipeline(sweeps)

    def _execute_harvest_pipeline(self, query_plans: List[tuple]) -> Dict[str, Any]:
        raw_inbox: List[JobPost] = []
        health_reports: List[CollectorHealth] = []

        logger.info(f"Starting unified collection cycle with {len(self.collectors)} plugins...")

        # 0. Maintenance: automatically delete generated resumes older than 2 days
        pruned_resumes = self.pdf_builder.cleanup_old_resumes(max_age_days=2)
        if pruned_resumes > 0:
            logger.info(f"Auto-cleaned {pruned_resumes} resumes older than 2 days.")

        # 1. Harvest across all layers IN PARALLEL
        # Self-managed collectors (Layers 1, 2, 3, 7) already execute their full pan-India sweeps in one pass.
        # Non-self-managed collectors (Layers 4, 5, 6) run once per query plan.
        def _run_collector(col, kw, loc):
            try:
                return col.collect(keywords=kw, locations=loc)
            except Exception as exc:
                logger.error(f"Collector {col.name} encountered an unhandled error: {exc}")
                return []

        # Pre-warm jobspy on main thread to avoid multi-thread import contention
        try:
            import jobspy  # noqa: F401
        except Exception:
            pass

        default_kw, default_loc = query_plans[0]
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(self.collectors) + 2) as pool:
            futures = []
            for collector in self.collectors:
                if getattr(collector, "self_managed_sweep", False):
                    futures.append(pool.submit(_run_collector, collector, default_kw, default_loc))
                else:
                    for kw, loc in query_plans:
                        futures.append(pool.submit(_run_collector, collector, kw, loc))

            for fut in concurrent.futures.as_completed(futures):
                raw_inbox.extend(fut.result())

        for collector in self.collectors:
            health_reports.append(collector.check_health())

        total_harvested = len(raw_inbox)
        logger.info(f"Total raw postings harvested across all layers: {total_harvested}")

        # 2. Deduplicate: remove stale jobs & duplicates across sources & select authoritative best link
        unique_jobs = self.deduplicator.deduplicate_batch(raw_inbox, max_age_hours=settings.max_job_age_hours)
        new_jobs_count = len(unique_jobs)
        logger.info(f"Unique unnotified postings after 4-gate deduplication: {new_jobs_count}")

        # 3. Pipeline: Scam check -> Scoring -> Parallel Link Validation -> Intelligence -> Tracker -> PDF
        scored_candidates: List[JobPost] = []
        for job in unique_jobs:
            self.scam_detector.evaluate(job)
            if job.scam_score >= 0.8:
                logger.warning(f"Skipping scam job: {job.title} at {job.company} ({job.scam_reasons})")
                continue
            score = self.scorer.score_job(job)
            if score >= settings.min_match_score:
                scored_candidates.append(job)

        # Sort highest match first before validation & delivery
        scored_candidates.sort(key=lambda j: j.match_score, reverse=True)

        # Parallel working-link validation
        alive_map: Dict[str, bool] = {}
        if scored_candidates:
            with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
                url_futs = {pool.submit(LinkValidator.is_link_alive, j.apply_url): j.apply_url for j in scored_candidates}
                for fut in concurrent.futures.as_completed(url_futs):
                    u = url_futs[fut]
                    try:
                        alive_map[u] = fut.result()
                    except Exception:
                        alive_map[u] = True

        enriched_qualified: List[dict] = []
        for job in scored_candidates:
            if not alive_map.get(job.apply_url, True):
                logger.warning(f"Skipping job with dead or expired link: {job.title} at {job.company}")
                continue

            # Intelligence & Salary enrichment
            intel = CompanyIntelligence.enrich_job(job)

            # Cold Pitch Generator (LinkedIn DM & Email)
            pitch = ColdPitchGenerator.generate_pitch(job)

            # Generate tailored PDF resume
            pdf_path = self.pdf_builder.generate_pdf(job)

            # Record in live Application Funnel Tracker (CSV + SQLite)
            self.tracker.log_application(job, intel['salary'], pitch['linkedin_search_url'])

            # Mark as notified in persistent DB
            self.deduplicator.mark_notified(job)

            enriched_qualified.append({
                "job": job,
                "intel": intel,
                "pitch": pitch,
                "pdf_path": pdf_path
            })

        # 4. Dispatch ALL matching jobs in ONE unified rich digest message
        if enriched_qualified:
            self.notifier.send_digest_alert(enriched_qualified)

            # Send tailored PDF resumes for up to the top 3 highest-scoring matches
            for rank, item in enumerate(enriched_qualified[:3], 1):
                caption = (
                    f"📄 <b>Tailored Resume (#{rank}): {html.escape(item['job'].company)}</b>\n"
                    f"Role: {html.escape(item['job'].title)} ({item['job'].match_score:.0f}% match)\n"
                    f"<i>Skills &amp; projects reordered for this JD — ready to submit!</i>"
                )
                self.notifier.send_pdf_document(item["pdf_path"], caption)

        # 5. Heartbeat logged locally
        self.notifier.send_daily_heartbeat(health_reports)

        return {
            "total_harvested": total_harvested,
            "unique_new_jobs": new_jobs_count,
            "notified_jobs": len(enriched_qualified),
            "health_reports": health_reports
        }
