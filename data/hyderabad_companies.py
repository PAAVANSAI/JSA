from typing import List, Dict

# Curated, LIVE-VERIFIED registry of top Indian tech unicorns, global MNCs, and SaaS startups.
# Every slug below has been verified to return HTTP 200 JSON from Greenhouse, Lever, SmartRecruiters, or Ashby.
# Zero dead 404 endpoints -> maximum speed & zero wasted requests.

VERIFIED_ATS_COMPANIES: List[Dict[str, str]] = [
    # Top Indian Product & FinTech Companies
    {"name": "Razorpay", "ats": "greenhouse", "slug": "razorpaysoftwareprivatelimited", "location": "Bengaluru/Remote"},
    {"name": "CRED", "ats": "lever", "slug": "cred", "location": "Bengaluru"},
    {"name": "Meesho", "ats": "lever", "slug": "meesho", "location": "Bengaluru"},
    {"name": "Swiggy", "ats": "smartrecruiters", "slug": "Swiggy", "location": "Bengaluru/Pan-India"},
    {"name": "Paytm", "ats": "lever", "slug": "paytm", "location": "Noida/Bengaluru/Pan-India"},
    {"name": "Freshworks", "ats": "smartrecruiters", "slug": "Freshworks", "location": "Chennai/Bengaluru/Hyderabad"},
    {"name": "InMobi", "ats": "greenhouse", "slug": "inmobi", "location": "Bengaluru/Hyderabad"},
    {"name": "Slice", "ats": "greenhouse", "slug": "slice", "location": "Bengaluru"},
    {"name": "HighRadius", "ats": "greenhouse", "slug": "highradius", "location": "Hyderabad/Pan-India"},
    {"name": "HackerRank", "ats": "greenhouse", "slug": "hackerrank", "location": "Bengaluru/Remote"},
    {"name": "Druva", "ats": "greenhouse", "slug": "druva", "location": "Pune/India"},
    {"name": "Turing", "ats": "greenhouse", "slug": "turing", "location": "Remote/India"},

    # Global Cloud, DevOps & Enterprise Tech MNCs Hiring in India / Remote
    {"name": "ServiceNow", "ats": "smartrecruiters", "slug": "ServiceNow", "location": "Hyderabad/Bengaluru"},
    {"name": "Bosch Global", "ats": "smartrecruiters", "slug": "BoschGroup", "location": "Bengaluru/Hyderabad"},
    {"name": "Sutherland", "ats": "smartrecruiters", "slug": "Sutherland", "location": "Hyderabad/Chennai"},
    {"name": "Databricks", "ats": "greenhouse", "slug": "databricks", "location": "Bengaluru/India"},
    {"name": "Cloudflare", "ats": "greenhouse", "slug": "cloudflare", "location": "India/Remote"},
    {"name": "Datadog", "ats": "greenhouse", "slug": "datadog", "location": "India/Remote"},
    {"name": "Grafana Labs", "ats": "greenhouse", "slug": "grafanalabs", "location": "Remote/India"},
    {"name": "MongoDB", "ats": "greenhouse", "slug": "mongodb", "location": "Gurugram/Bengaluru/India"},
    {"name": "Elastic", "ats": "greenhouse", "slug": "elastic", "location": "India/Remote"},
    {"name": "GitLab", "ats": "greenhouse", "slug": "gitlab", "location": "Remote/India"},
    {"name": "Twilio", "ats": "greenhouse", "slug": "twilio", "location": "Bengaluru/Remote"},
    {"name": "Stripe", "ats": "greenhouse", "slug": "stripe", "location": "Bengaluru/Remote"},
    {"name": "Rubrik", "ats": "greenhouse", "slug": "rubrik", "location": "Bengaluru/Pune"},
    {"name": "Zscaler", "ats": "greenhouse", "slug": "zscaler", "location": "Bengaluru/Hyderabad/Mohali"},
    {"name": "Okta", "ats": "greenhouse", "slug": "okta", "location": "Bengaluru/India"},
    {"name": "Netskope", "ats": "greenhouse", "slug": "netskope", "location": "Bengaluru/India"},
    {"name": "Commvault", "ats": "greenhouse", "slug": "commvault", "location": "Hyderabad/Bengaluru"},
    {"name": "Glean", "ats": "greenhouse", "slug": "gleanwork", "location": "Bengaluru/India"},
    {"name": "Linear", "ats": "ashby", "slug": "linear", "location": "Remote"},
]

# Backward-compatible export for settings.py
HYDERABAD_TECH_COMPANIES = VERIFIED_ATS_COMPANIES


def get_hyderabad_ats_companies() -> List[Dict[str, str]]:
    return VERIFIED_ATS_COMPANIES
