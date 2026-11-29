import json
import os
import re
import html
import logging
from typing import Dict, Any, List, Tuple
from models.job import JobPost

logger = logging.getLogger("JSA.Scorer")

class MatchScorer:
    """
    Precision Match Scorer tailored strictly for Charugundla Paavansai:
    - Experience: 1 Year (Fresher, Trainee, Junior, Associate, 0-2 years ONLY).
    - Deep JD Scanning: Inspects full job description, metadata, and title for experience requirements.
    - Hard Rejection: Blocks ANY Senior, Sr., Lead, Principal, Architect, Level II/III, or 3+ years role.
    - Cloud Scope: Strictly AWS & DevOps (Zero Azure/GCP tolerance).
    """
    # Instant rejection if ANY of these words appear in the job title
    HARD_REJECT_TITLES = [
        # Seniority levels (STRICT ZERO TOLERANCE)
        r"\bsenior\b", r"\bsr\b", r"\bsr\.\b", r"\blead\b", r"\bprincipal\b",
        r"\barchitect\b", r"\bstaff\b", r"\bmanager\b", r"\bdirector\b", r"\bvp\b",
        r"\btech lead\b", r"\bteam lead\b", r"\bhead of\b", r"\bhead,\b",
        r"\bii\b", r"\biii\b", r"\biv\b",            # Levels II, III, IV
        r"\b[2-9]\b",                                 # Levels 2–9 (e.g., DevOps Engineer 2)
        r"\bl[2-9]\b", r"\bl-[2-9]\b",              # L2, L3, L4, L-3 (Level 2/3 Engineer)
        r"\blevel\s*[2-9]\b", r"\blevel\s*(ii|iii|iv|v)\b",
        r"\bspecialist\b", r"\bspclst\b",           # Specialist roles
        r"\bconsultant\b",                          # Consultant roles
        r"\badvisor\b",                             # Advisory roles
        r"\bexpert\b",                              # Subject Matter Experts
        r"\bsme\b",                                 # SME = Subject Matter Expert
        r"\bprofessional\b",                        # Often implies experienced
        r"\bsupervisor\b", r"\bcoordinator\b",
        # Non-AWS Clouds
        r"\bazure\b", r"\bgcp\b", r"\bgoogle cloud\b",
        # Unrelated domains
        r"\bmachine learning\b", r"\bml\b", r"\bprompt engineer\b", r"\bai engineer\b",
        r"\bdata (platform|scientist|analyst|engineer)\b",
        r"\bfrontend\b", r"\bback.?end\b", r"\bfull.?stack\b",
        r"\breact\b", r"\bangular\b", r"\bvue\b", r"\bflutter\b",
        r"\bios\b", r"\bandroid\b", r"\bqa\b", r"\btesting\b", r"\bquality assurance\b",
        r"\bsales\b", r"\bmarketing\b", r"\bfinance\b",
        r"\baccountant\b", r"\bhr\b", r"\brecruiter\b", r"\bgraphic\b", r"\bui/ux\b",
        r"\bproduct manager\b", r"\bscrum master\b", r"\bagile coach\b",
        r"\btrainer\b",                             # Training roles ≠ DevOps job
        r"\bteacher\b", r"\bfaculty\b", r"\bprofessor\b",
    ]

    # Reject if JD describes a senior or leadership responsibility
    DESC_SENIOR_PATTERNS = [
        r"(?:seeking|looking for|hiring|role\s*:?|as a|position\s*:?)\s*(?:a|an)?\s*(?:senior|sr|lead|principal|architect|staff|specialist|advisor|consultant)",
        r"(?:lead|manage|head|guide)\s+(?:the|our)\s+(?:team|devops|cloud|infrastructure|engineers)",
        r"\b(?:senior|sr|lead|principal)\s+(?:devops|cloud|infrastructure|systems|aws)\s+engineer\b",
        r"\b(?:senior|lead)\s+architect\b",
        r"\barchitecting\s+and\s+designing\s+large\s*scale\b",
        r"\bmanage\s+a\s+team\b", r"\bpeople\s+management\b",
    ]

    # Positive fresher / junior keywords
    FRESHER_EXP_PATTERNS = [
        r"\b(0[-–]1|0[-–]2|1[-–]2|0[-–]3|0\s*to\s*[123]|1\s*to\s*2)\s*(years|yrs|year|yr|yoe)\b",
        r"\b(fresher|freshers|entry[\s-]level|trainee|intern|internship|graduate|junior|jr\.|associate)\b",
        r"\b(recent graduate|college graduate|campus hire|campus recruit|no prior experience|batch 202[345])\b",
        r"\b(0 experience|no experience required|will train|on the job training)\b",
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
        """Strip HTML tags, unescape entities, and remove markdown symbols that bind words/numbers."""
        text = re.sub(r"<[^>]+>", " ", raw_text or "")
        text = html.unescape(text)
        # Strip markdown formatting (*, _, #, ~, `, |) so e.g. **Experience:8-12** becomes clean text
        text = re.sub(r"[*_#`~|]", " ", text)
        # Put spaces around colons so e.g. Experience:8-12 becomes Experience : 8-12
        text = re.sub(r":", " : ", text)
        return " ".join(text.split())

    def evaluate_experience(self, job: JobPost) -> Tuple[bool, str, float]:
        """
        Deep analysis of Job Description, metadata, salary, and URL to determine exact experience requirement.
        Returns: (is_qualified, rejection_reason, experience_bonus_score)
        """
        clean_desc = self.clean_text(job.description).lower()
        title_lower = job.title.lower()
        url_lower = job.apply_url.lower()
        full_text = f"{title_lower} {clean_desc} {url_lower}"

        # 1. Check salary metadata: Fresher AWS roles in India never have base > 11 LPA
        if job.raw_data and isinstance(job.raw_data, dict):
            min_amt = job.raw_data.get("min_amount")
            interval = str(job.raw_data.get("interval", "")).lower()
            if min_amt and interval == "yearly":
                try:
                    if float(min_amt) >= 1100000.0:
                        if not any(f in title_lower for f in ["fresher", "trainee", "intern", "graduate"]):
                            return False, f"Salary min ₹{float(min_amt):,.0f} indicates senior/lead role (>= 11 LPA)", 0.0
                except (ValueError, TypeError):
                    pass

            job_level = str(job.raw_data.get("job_level", "")).lower()
            if any(lvl in job_level for lvl in ["mid-senior", "director", "executive", "senior"]):
                return False, f"Job level metadata is '{job_level}'", 0.0

            for exp_field in ["min_exp", "minExp", "minimumExperience", "min_experience"]:
                val = job.raw_data.get(exp_field)
                if val is not None:
                    try:
                        if float(val) >= 3.0:
                            return False, f"Metadata {exp_field}={val} requires 3+ years experience", 0.0
                    except (ValueError, TypeError):
                        pass

        # 2. Check Description for Senior/Lead/Architect role descriptions
        for pat in self.DESC_SENIOR_PATTERNS:
            if re.search(pat, clean_desc):
                return False, f"Description specifies senior/lead scope ({pat})", 0.0

        # 3. Check for high experience ranges in description, metadata, or URL (e.g. '8-12 Years', '4-to-6-years')
        range_matches = re.findall(r"(\d+(?:\.\d+)?)[-_\s]*(?:-|to|–)[-_\s]*(\d+(?:\.\d+)?)[-_\s]*(?:years|yrs|year|yr|yoe)\b", full_text, re.IGNORECASE)
        for lower_str, upper_str in range_matches:
            try:
                low, high = float(lower_str), float(upper_str)
                # If minimum required is 3+, or range is mid-level like 2-5, 3-6, 8-12
                if low >= 3.0 or high >= 4.0:
                    return False, f"Description requires {low}-{high} years of experience", 0.0
            except ValueError:
                continue

        # 4. Check for 'X+ years' requirements (e.g., '3+ years', '5+ years')
        plus_matches = re.findall(r"(\d+(?:\.\d+)?)\s*\+\s*(?:years|yrs|year|yr|yoe)?\b", full_text, re.IGNORECASE)
        for match in plus_matches:
            try:
                val = float(match)
                if val >= 2.5:
                    return False, f"Description specifies {val}+ years experience requirement", 0.0
            except ValueError:
                continue

        # 5. Check for explicit prefix 'Experience : X years' (e.g. 'Experience: 8 Years')
        prefix_matches = re.findall(r"(?:experience|exp|work\s+exp|relevant\s+exp)\s*:\s*(\d+(?:\.\d+)?)\s*(?:years|yrs|year|yr|yoe)?\b", clean_desc, re.IGNORECASE)
        for match in prefix_matches:
            try:
                val = float(match)
                if val >= 3.0:
                    return False, f"Description specifies Experience: {val} years", 0.0
            except ValueError:
                continue

        # 6. Check for 'minimum X years' / 'at least X years' / 'must have X years'
        min_matches = re.findall(r"(?:minimum|min|at\s*least|must\s*have|requires?)\s*(\d+(?:\.\d+)?)\s*(?:years|yrs|year|yr|yoe)\b", full_text, re.IGNORECASE)
        for match in min_matches:
            try:
                val = float(match)
                if val >= 2.5:
                    return False, f"Description requires minimum {val} years experience", 0.0
            except ValueError:
                continue

        # 7. Experience match score determination
        has_fresher_indicator = any(re.search(pat, full_text) for pat in self.FRESHER_EXP_PATTERNS)
        if has_fresher_indicator:
            # Full experience bonus for explicit fresher / junior / 0-2 years
            return True, "Fresher / Junior experience match", 15.0
        
        # Neutral score for unstated or general entry-level experience
        return True, "Acceptable experience range", 8.0

    def score_job(self, job: JobPost) -> float:
        title_lower = job.title.lower()
        clean_desc = self.clean_text(job.description).lower()
        loc_lower = job.location.lower()
        url_lower = job.apply_url.lower()
        raw_str = str(job.raw_data).lower()
        full_text = f"{title_lower} {clean_desc} {url_lower} {raw_str}"

        # 1. HARD REJECTION: Check title against senior, non-AWS, and unrelated blacklists
        for pattern in self.HARD_REJECT_TITLES:
            if re.search(pattern, title_lower):
                job.match_score = 0.0
                return 0.0

        # 2. DEEP EXPERIENCE EVALUATION (Description + Metadata + Salary + URL)
        is_exp_ok, exp_reason, exp_bonus = self.evaluate_experience(job)
        if not is_exp_ok:
            logger.info(f"Rejected [{job.company}] {job.title}: {exp_reason}")
            job.match_score = 0.0
            return 0.0

        # 3. AWS MANDATORY CHECK:
        # Paavansai's core competency is AWS. If AWS is not mentioned in title or description, reject!
        has_aws = bool(re.search(r'\baws\b', full_text) or "amazon web services" in full_text)
        if not has_aws:
            job.match_score = 0.0
            return 0.0

        total_score = 0.0

        # 4. Core Role Relevance (Max 40 points)
        # Strictly require a Cloud/DevOps/Infrastructure/AWS role. Unrelated roles get 0.0!
        if any(role in title_lower for role in ["aws devops", "aws engineer", "aws cloud"]):
            total_score += 40.0
        elif "devops" in title_lower and has_aws:
            total_score += 35.0
        elif any(role in title_lower for role in ["cloud engineer", "cloud support", "infrastructure", "sre", "platform engineer", "systems engineer", "site reliability"]):
            total_score += 30.0
        elif any(tool in title_lower for tool in ["docker", "jenkins", "terraform", "linux"]):
            total_score += 26.0
        else:
            # Unrelated title (e.g. Generic Software Engineer, Prompt Engineer, etc.)
            total_score += 0.0

        # If title relevance is 0, the job is not a DevOps/Cloud role!
        if total_score == 0.0:
            job.match_score = 0.0
            return 0.0

        # 5. Tech Stack & Skills Alignment (Max 35 points)
        core_skills = [
            "aws", "ec2", "s3", "iam", "vpc", "docker", "jenkins", "terraform",
            "kubernetes", "linux", "ci/cd", "cloudwatch", "lambda", "python", "git"
        ]
        matched_skills = [s for s in core_skills if re.search(r'\b' + re.escape(s) + r'\b', full_text)]
        skill_ratio = min(1.0, len(matched_skills) / 4.0)  # 4 matching skills = 100%
        total_score += (skill_ratio * 35.0)

        # 6. Experience Alignment Score (Max 15 points)
        total_score += exp_bonus

        # 7. Target Location Alignment (Max 10 points)
        preferred_cities = ["hyderabad", "bengaluru", "bangalore", "remote", "pune", "chennai", "india"]
        if any(city in loc_lower for city in preferred_cities):
            total_score += 10.0
        else:
            total_score += 5.0

        final_score = round(min(100.0, max(0.0, total_score)), 1)
        job.match_score = final_score
        return final_score
