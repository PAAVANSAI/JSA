import re
import urllib.parse
from typing import Optional
from models.job import JobPost

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
IGNORED_EMAIL_PREFIXES = ("noreply", "no-reply", "donotreply", "do-not-reply", "support@", "privacy@", "abuse@")


class ColdPitchGenerator:
    """
    Generates high-converting LinkedIn DMs, direct HR email pitches, and
    extracts corporate recruiter email addresses when present in the JD.
    """

    @staticmethod
    def extract_recruiter_email(description: str) -> Optional[str]:
        if not description:
            return None
        for email in EMAIL_REGEX.findall(description):
            lower = email.lower()
            if any(p in lower for p in IGNORED_EMAIL_PREFIXES):
                continue
            if lower.endswith((".png", ".jpg", ".jpeg", ".gif")):
                continue
            return email
        return None

    @classmethod
    def generate_pitch(cls, job: JobPost) -> dict:
        company = job.company
        title = job.title
        recruiter_email = cls.extract_recruiter_email(job.description)
        matched = getattr(job, "matched_skills", None) or ["AWS", "Docker", "Jenkins"]
        skill_highlight = ", ".join(matched[:4])

        # 1. LinkedIn 1-Tap DM (Under 300 characters for InMail / connection note)
        linkedin_dm = (
            f"Hi! Saw your {title} role at {company}. "
            f"With 1 yr hands-on AWS/DevOps experience ({skill_highlight}) as an AWS Admin Intern & DevOps Trainer, "
            f"I'm ready to relocate across India or work Remote immediately: https://www.linkedin.com/in/paavan-sai/"
        )

        # 2. Email Subject & Body
        email_subject = f"Application for {title} - Charugundla Paavansai ({skill_highlight})"
        email_body = (
            f"Dear {company} Hiring Team,\n\n"
            f"I came across the {title} position at {company} and would like to apply.\n\n"
            f"I bring 1 year of hands-on AWS cloud & DevOps experience across {skill_highlight}:\n"
            f"• AWS & DevOps: Provisioned EC2/VPC/IAM architectures, automated Jenkins & CodePipeline CI/CD workflows, and managed Docker containers.\n"
            f"• Hands-on Projects: Built a Serverless Contact Pipeline (S3, Lambda, API Gateway, SES) and an AI-powered Dockerfile Generator.\n"
            f"• Practical Experience: AWS Administrator Intern at VVT Solutions & AWS/DevOps Trainer at Teks Academy.\n\n"
            f"I have attached my tailored resume and am available immediately for roles across India or Remote.\n\n"
            f"Best regards,\n"
            f"Charugundla Paavansai\n"
            f"+91 9347741014 | charugundlapaavansai@gmail.com\n"
            f"LinkedIn: https://www.linkedin.com/in/paavan-sai/"
        )

        # 3. Direct LinkedIn Recruiter Search URL
        if "linkedin" in company.lower():
            query = "AWS DevOps technical recruiter OR hiring India"
        else:
            query = f"{company} technical recruiter OR talent acquisition {job.location}"
        linkedin_search_url = f"https://www.linkedin.com/search/results/people/?keywords={urllib.parse.quote(query)}"

        return {
            "linkedin_dm": linkedin_dm,
            "email_subject": email_subject,
            "email_body": email_body,
            "recruiter_email": recruiter_email,
            "linkedin_search_url": linkedin_search_url,
        }
