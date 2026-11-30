import html
import json
import logging
import os
import re
from typing import Any, Dict, List, Tuple

from models.job import JobPost

logger = logging.getLogger("JSA.Scorer")


class MatchScorer:
    """
    Precision Match Scorer tailored strictly for Charugundla Paavansai:
    - Experience: 1 Year (Fresher, Trainee, Junior, Associate, 0-2 years ONLY).
    - Target Roles (A2): AWS DevOps, Cloud Engineer, Cloud Support/Ops, SRE,
      Platform Engineer, Infrastructure Engineer, Linux System Admin (with AWS).
    - Target Geography (A4): Anywhere in India + Remote (rejects US/EU-only roles).
    - Zero False Rejections: Preserves '0-2 Years', '1-2 yrs', and '5+ AWS services'.
    """

    # Instant rejection if ANY of these appear in the job title
    HARD_REJECT_TITLES = [
        # Seniority levels (ZERO TOLERANCE)
        r"\bsenior\b", r"\bsr\.?\b", r"\blead\b", r"\bprincipal\b",
        r"\barchitect\b", r"\bstaff\b", r"\bmanager\b", r"\bdirector\b", r"\bvp\b",
        r"\btech lead\b", r"\bteam lead\b", r"\bhead of\b", r"\bhead,\b",
        r"\b(?:ii|iii|iv|v)\b",
        # Level digits ONLY when tied to role/level (NEVER matches '0-2 years' or '24x7'!)
        r"\b(?:engineer|developer|sre|admin|level|tier|grade)\s*[-:]?\s*[2-9]\b",
        r"\bl[2-9]\b", r"\bl-[2-9]\b",
        r"\blevel\s*(?:ii|iii|iv|v)\b",
        r"\bspecialist\b", r"\bspclst\b",
        r"\bconsultant\b", r"\badvisor\b", r"\bexpert\b", r"\bsme\b",
        r"\bprofessional\b", r"\bsupervisor\b", r"\bcoordinator\b",

        # Non-AWS Primary Clouds: keep literal check ONLY when AWS isn't mentioned in title
        # (handled smartly in score_job so multi-cloud "AWS / Azure" roles aren't lost!)

        # Unrelated roles
        r"\bmachine learning\b", r"\bml engineer\b", r"\bprompt engineer\b", r"\bai engineer\b",
        r"\bdata (?:platform|scientist|analyst|engineer)\b",
        r"\bfrontend\b", r"\bback.?end\b", r"\bfull.?stack\b",
        r"\breact\b", r"\bangular\b", r"\bvue\b", r"\bflutter\b",
        r"\bios\b", r"\bandroid\b", r"\bqa\b", r"\btesting\b", r"\bquality assurance\b",
        r"\bsales\b", r"\bmarketing\b", r"\bfinance\b", r"\baccountant\b",
        r"\bhr\b", r"\brecruiter\b", r"\bgraphic\b", r"\bui/ux\b",
        r"\bproduct manager\b", r"\bscrum master\b", r"\bagile coach\b",
        r"\btrainer\b", r"\bteacher\b", r"\bfaculty\b", r"\bprofessor\b",
    ]

    # Reject if JD explicitly frames the candidate as a Senior / Lead / Manager / Experienced hire
    DESC_SENIOR_PATTERNS = [
        r"(?:seeking|looking for|hiring|role\s*:?|as a|position\s*:?)\s*(?:a|an)?\s*(?:senior|sr\.?|lead|principal|architect|staff|specialist|advisor|consultant|experienced|seasoned)",
        r"\bexperienced\s+(?:aws|devops|cloud|sre|platform|infrastructure|linux|systems)\s+(?:engineer|developer|admin|administrator)\b",
        r"(?:lead|manage|head|mentor)\s+(?:the|our|a)\s+(?:team|devops|cloud|infrastructure|engineers)",
        r"\b(?:senior|sr\.?|lead|principal)\s+(?:devops|cloud|infrastructure|systems|aws|sre|platform)\s+engineer\b",
        r"\b(?:senior|lead)\s+architect\b",
        r"\bpeople\s+management\b",
        r"\bmandatory\s*(?::|-)?\s*[3-9]\+?\s*(?:years?|yrs?)\b",
    ]

    # Positive fresher / junior / entry-level signals
    FRESHER_EXP_PATTERNS = [
        r"\b(?:0[-–]1|0[-–]2|1[-–]2|0[-–]3|0\s*to\s*[123]|1\s*to\s*2)\s*(?:years?|yrs?|yoe)\b",
        r"\b(?:fresher|freshers|entry[\s-]level|trainee|intern|internship|graduate|junior|jr\.?|associate)\b",
        r"\b(?:recent graduate|college graduate|campus hire|campus recruit|no prior experience|batch 202[345])\b",
        r"\b(?:0 experience|no experience required|will train|on the job training)\b",
    ]

    # India + Remote Geography Whitelist
    INDIA_LOCATIONS = [
        "india", "hyderabad", "bengaluru", "bangalore", "pune", "chennai",
        "mumbai", "delhi", "ncr", "noida", "gurugram", "gurgaon", "kolkata",
        "ahmedabad", "kochi", "trivandrum", "coimbatore", "jaipur", "indore",
        "chandigarh", "bhubaneswar", "vijayawada", "visakhapatnam", "ts",
        "telangana", "karnataka", "maharashtra", "tamil nadu",
    ]

    NON_INDIA_RESTRICTIONS = [
        r"\b(?:us citizens?|green card|us work authorization|united states only|usa only)\b",
        r"\b(?:uk only|eu only|europe only|canada only|latam only|emea only|americas only)\b",
        r"\b(?:security clearance|ts/sci|fedramp clearance)\b",
    ]

    def __init__(self, profile_path: str = "config/master_profile.json"):
        self.profile = self._load_profile(profile_path)

    def _load_profile(self, path: str) -> Dict[str, Any]:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    @staticmethod
    def clean_text(raw_text: str) -> str:
        """Strip HTML tags, decode entities, and normalize markdown delimiters cleanly."""
        text = re.sub(r"<[^>]+>", " ", raw_text or "")
        text = html.unescape(text)
        text = re.sub(r"[*_#`~|]", " ", text)
        text = re.sub(r":", " : ", text)
        return " ".join(text.split())

    def _is_location_eligible(self, loc_lower: str, clean_desc: str) -> Tuple[bool, float]:
        """Accept Anywhere in India or India-eligible Remote; block US/EU-only postings."""
        for pat in self.NON_INDIA_RESTRICTIONS:
            if re.search(pat, f"{loc_lower} {clean_desc}"):
                return False, 0.0

        if any(c in loc_lower for c in self.INDIA_LOCATIONS):
            return True, 10.0

        if "remote" in loc_lower or "anywhere" in loc_lower or "worldwide" in loc_lower or "global" in loc_lower:
            # Exclude obvious "Remote - US" or "Remote, United States"
            if re.search(r"\b(?:united states|usa|u\.s\.|canada|uk|united kingdom|germany|europe|australia)\b", loc_lower):
                if "india" not in loc_lower and "worldwide" not in loc_lower:
                    return False, 0.0
            return True, 10.0

        return False, 0.0

    def evaluate_experience(self, job: JobPost) -> Tuple[bool, str, float, str]:
        """
        Inspects job description, structured metadata, salary, and URL.
        Returns: (is_qualified, log_reason, bonus_score, user_facing_verdict)
        """
        clean_desc = self.clean_text(job.description).lower()
        title_lower = job.title.lower()
        url_lower = job.apply_url.lower()
        full_text = f"{title_lower} {clean_desc} {url_lower}"

        # 1. Structured Portal Metadata (LinkedIn / JobSpy / Foundit / SmartRecruiters)
        exp_meta = (job.experience_level or "").lower()
        if any(lvl in exp_meta for lvl in ["mid-senior", "director", "executive", "senior"]):
            return False, f"Experience level metadata is '{exp_meta}'", 0.0, ""

        if job.raw_data and isinstance(job.raw_data, dict):
            min_amt = job.raw_data.get("min_amount") or job.raw_data.get("min_salary")
            interval = str(job.raw_data.get("interval") or job.raw_data.get("pay_in") or "").lower()
            currency = str(job.raw_data.get("currency", "INR")).upper()
            if min_amt and interval in ("yearly", "annually") and ("INR" in currency or "RUPEE" in currency or currency == ""):
                try:
                    if float(min_amt) >= 1100000.0 and not any(
                        f in title_lower for f in ["fresher", "trainee", "intern", "graduate"]
                    ):
                        return False, f"Salary min ₹{float(min_amt):,.0f} >= 11 LPA", 0.0, ""
                except (ValueError, TypeError):
                    pass

            job_level = str(job.raw_data.get("job_level", "")).lower()
            if any(lvl in job_level for lvl in ["mid-senior", "director", "executive", "senior"]):
                return False, f"Job level metadata is '{job_level}'", 0.0, ""

            for exp_field in ["min_exp", "minExp", "minimumExperience", "min_experience"]:
                val = job.raw_data.get(exp_field)
                if val is not None:
                    try:
                        if float(val) >= 3.0:
                            return False, f"Metadata {exp_field}={val} >= 3 years", 0.0, ""
                    except (ValueError, TypeError):
                        pass

        # 2. JD Seniority Language
        for pat in self.DESC_SENIOR_PATTERNS:
            if re.search(pat, clean_desc):
                return False, "Description targets senior/lead responsibility", 0.0, ""

        # 3. Numeric Range Check (e.g. '8-12 Years', '4-to-6-years', '2-5 yrs')
        range_matches = re.findall(
            r"(\d+(?:\.\d+)?)[-_\s]*(?:-|to|–)[-_\s]*(\d+(?:\.\d+)?)[-_\s]*(?:years?|yrs?|yoe)\b",
            full_text,
            re.IGNORECASE,
        )
        for low_s, high_s in range_matches:
            try:
                low, high = float(low_s), float(high_s)
                if low >= 3.0 or high >= 4.0:
                    return False, f"Experience range {low:g}–{high:g} years exceeds 0–2 yr cap", 0.0, ""
            except ValueError:
                continue

        # 4. 'X+ years' (MANDATORY time unit so '5+ AWS services' NEVER triggers!)
        plus_matches = re.findall(
            r"(\d+(?:\.\d+)?)\s*\+\s*(?:years?|yrs?|yoe)\b",
            full_text,
            re.IGNORECASE,
        )
        for val_s in plus_matches:
            try:
                if float(val_s) >= 2.5:
                    return False, f"Requires {val_s}+ years experience", 0.0, ""
            except ValueError:
                continue

        # 5. Explicit 'Experience : 8' / 'Exp : 5+' prefix
        prefix_matches = re.findall(
            r"(?:total\s+|relevant\s+|work\s+)?(?:experience|exp)\s*:\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?|yoe)?\b",
            clean_desc,
            re.IGNORECASE,
        )
        for val_s in prefix_matches:
            try:
                if float(val_s) >= 3.0:
                    return False, f"Prefix 'Experience: {val_s}' >= 3 years", 0.0, ""
            except ValueError:
                continue

        # 6. Minimum / At Least X years
        min_matches = re.findall(
            r"(?:minimum|min\.?|at\s*least|must\s*have|requires?)\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?|yoe)\b",
            full_text,
            re.IGNORECASE,
        )
        for val_s in min_matches:
            try:
                if float(val_s) >= 2.5:
                    return False, f"Requires minimum {val_s} years experience", 0.0, ""
            except ValueError:
                continue

        # 7. Strict Missing-JD Gate + Positive Entry / Fresher Signal
        # NEVER pass an unread/empty portal description unless title explicitly proves fresher/intern/0-2 yr status!
        if any(re.search(pat, full_text) for pat in self.FRESHER_EXP_PATTERNS) or "entry level" in exp_meta or "internship" in exp_meta:
            return True, "Confirmed Fresher / 0–2 Yrs", 15.0, "Confirmed Fresher / 0–2 Yrs"

        if len(clean_desc.strip()) < 60:
            return False, "Empty/unread About section without explicit fresher title — blocked to prevent 5+ yr leak", 0.0, ""

        return True, "0–2 Yrs Eligible (JD Read & Verified)", 8.0, "0–2 Yrs Eligible (About Verified)"

    def score_job(self, job: JobPost) -> float:
        title_lower = job.title.lower()
        clean_desc = self.clean_text(job.description).lower()
        loc_lower = job.location.lower()
        url_lower = job.apply_url.lower()
        raw_str = str(job.raw_data).lower()
        full_text = f"{title_lower} {clean_desc} {url_lower} {raw_str}"

        # 1. Hard Title Rejections
        for pattern in self.HARD_REJECT_TITLES:
            if re.search(pattern, title_lower):
                job.match_score = 0.0
                return 0.0

        # Conditional Azure/GCP title block: reject ONLY if title does NOT also mention AWS
        if re.search(r"\b(azure|gcp|google cloud)\b", title_lower) and not re.search(r"\baws\b", title_lower):
            job.match_score = 0.0
            return 0.0

        # 2. Location Eligibility (Anywhere in India + India-eligible Remote)
        loc_ok, loc_points = self._is_location_eligible(loc_lower, clean_desc)
        if not loc_ok:
            job.match_score = 0.0
            return 0.0

        # 3. Deep Experience Inspection
        is_exp_ok, exp_reason, exp_bonus, verdict = self.evaluate_experience(job)
        if not is_exp_ok:
            logger.info(f"Rejected [{job.company}] {job.title}: {exp_reason}")
            job.match_score = 0.0
            return 0.0
        job.experience_verdict = verdict

        # 4. AWS Core Competency Gate (with smart DevOps-tooling fallback)
        # Reject pure Azure-only or pure GCP-only JDs cleanly; allow strong AWS OR core DevOps tooling roles!
        aws_terms = bool(
            re.search(r"\b(aws|ec2|s3|iam|vpc|lambda|eks|ecs|cloudwatch|cloudformation|codepipeline|codedeploy)\b", full_text)
            or "amazon web services" in full_text
        )
        devops_tools_hits = sum(
            1 for t in ("docker", "jenkins", "terraform", "kubernetes", "linux", "ci/cd", "ansible", "git")
            if re.search(r"\b" + re.escape(t) + r"\b", full_text)
        )
        pure_other_cloud = bool(re.search(r"\b(azure|gcp|google cloud)\b", full_text)) and not aws_terms
        if pure_other_cloud:
            job.match_score = 0.0
            return 0.0
        if not aws_terms and devops_tools_hits < 2:
            job.match_score = 0.0
            return 0.0

        total_score = 0.0

        # 5. Core Role Relevance across ALL accepted entry-level tracks (Max 40 pts)
        if any(r in title_lower for r in ["aws devops", "aws engineer", "aws cloud", "aws intern", "aws associate", "aws trainee"]):
            total_score += 40.0
        elif "devops" in title_lower or "devsecops" in title_lower:
            total_score += (38.0 if aws_terms else 33.0)
        elif any(r in title_lower for r in [
            "cloud support", "cloud operations", "cloud ops", "cloud engineer",
            "cloud associate", "cloud trainee", "cloud intern", "cloud computing",
            "site reliability", "sre", "platform engineer", "infrastructure",
            "linux", "sysadmin", "system admin", "systems engineer",
            "release engineer", "build engineer", "build & release", "build and release",
        ]):
            total_score += (35.0 if aws_terms else 30.0)
        elif any(r in title_lower for r in [
            "technical support", "application support", "production support",
            "support engineer", "operations engineer", "automation engineer",
            "it analyst", "graduate engineer trainee",
        ]) and aws_terms:
            total_score += 31.0
        elif any(t in title_lower for t in ["docker", "jenkins", "terraform", "kubernetes"]):
            total_score += 29.0
        else:
            job.match_score = 0.0
            return 0.0

        # 6. Tech Stack Alignment (Max 35 pts)
        core_skills = [
            "aws", "ec2", "s3", "iam", "vpc", "docker", "jenkins", "terraform",
            "kubernetes", "linux", "ci/cd", "cloudwatch", "lambda", "python",
            "git", "bash", "codepipeline", "rds", "api gateway", "ansible", "eks",
        ]
        matched = [s for s in core_skills if re.search(r"\b" + re.escape(s) + r"\b", full_text)]
        job.matched_skills = [s.upper() if s in ("aws", "ec2", "s3", "iam", "vpc", "ci/cd", "rds", "eks") else s.title() for s in matched[:6]]
        total_score += min(1.0, len(matched) / 4.0) * 35.0

        # AWS priority boost (+5) vs DevOps-only tooling
        if aws_terms:
            total_score += 3.0

        # 7. Experience + Location Points
        total_score += exp_bonus
        total_score += loc_points

        final_score = round(min(100.0, max(0.0, total_score)), 1)
        job.match_score = final_score
        return final_score
