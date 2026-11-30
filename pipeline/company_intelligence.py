import re
from models.job import JobPost


class CompanyIntelligence:
    """
    Supplies real extracted salary (when posted in JobSpy/Unstop/JD), plus
    company tier intelligence and estimated benchmarks.
    """
    TIER_1_FIRMS = [
        "microsoft", "google", "amazon", "aws", "oracle", "salesforce", "servicenow",
        "apple", "uber", "de shaw", "arcesium", "factset", "pegasystems", "broadridge",
        "epam", "virtusa", "darwinbox", "highradius", "zenoti", "keka", "cred", "razorpay",
        "swiggy", "meesho", "paytm", "freshworks", "databricks", "cloudflare", "datadog",
        "mongodb", "elastic", "gitlab", "stripe", "rubrik", "zscaler", "okta", "netskope",
        "commvault", "twilio", "druva", "grafana", "hackerrank", "inmobi", "linear", "caterpillar",
    ]

    @staticmethod
    def _format_inr_lpa(low: float, high: float) -> str:
        low_lpa = low / 100000.0 if low >= 100000 else low
        high_lpa = high / 100000.0 if high >= 100000 else high
        if high_lpa > 0:
            return f"₹{low_lpa:.1f} - ₹{high_lpa:.1f} LPA"
        return f"₹{low_lpa:.1f}+ LPA"

    @classmethod
    def enrich_job(cls, job: JobPost) -> dict:
        comp_lower = job.company.lower()
        title_lower = job.title.lower()

        if any(t in comp_lower for t in cls.TIER_1_FIRMS):
            tier = "Tier-1 Tech / Product MNC"
            rating = "⭐ 4.2 / 5.0"
            salary_est = "₹8 - ₹14 LPA"
        elif any(w in title_lower for w in ("fresher", "intern", "trainee")):
            tier = "Growth Tech / Entry Role"
            rating = "⭐ 3.9 / 5.0"
            salary_est = "₹4.5 - ₹7.5 LPA"
        else:
            tier = "Mid-Enterprise / Service Tech"
            rating = "⭐ 3.8 / 5.0"
            salary_est = "₹6 - ₹10 LPA"

        # Prefer structured posted salary from JobSpy or Unstop metadata
        raw = job.raw_data or {}
        if isinstance(raw, dict):
            min_s = raw.get("min_amount") or raw.get("min_salary")
            max_s = raw.get("max_amount") or raw.get("max_salary")
            currency = str(raw.get("currency", "INR")).upper()
            interval = str(raw.get("interval") or raw.get("pay_in") or "yearly").lower()
            try:
                if min_s and interval in ("yearly", "annually") and ("INR" in currency or "RUPEE" in currency):
                    salary_est = cls._format_inr_lpa(float(min_s), float(max_s or 0))
            except (ValueError, TypeError):
                pass

        # Fallback: check JD prose for explicit LPA range
        if job.salary:
            salary_est = str(job.salary)
        elif job.description:
            found_salary = re.findall(r"(\d+(?:\.\d+)?\s*[-–to]+\s*\d+(?:\.\d+)?\s*(?:lpa|lakhs?|inr))", job.description.lower())
            if found_salary:
                salary_est = f"₹{found_salary[0].upper()}"

        return {
            "tier": tier,
            "rating": rating,
            "salary": salary_est,
        }
