import urllib.parse
from models.job import JobPost

class ColdPitchGenerator:
    """
    Generates high-converting, copy-paste ready LinkedIn DMs and Cold Emails
    tailored specifically for Charugundla Paavansai for every matched job opening.
    """
    @classmethod
    def generate_pitch(cls, job: JobPost) -> dict:
        company = job.company
        title = job.title
        
        # 1. LinkedIn 1-Tap DM (Under 300 characters for InMail / connection note)
        linkedin_dm = (
            f"Hi! Saw the {title} role at {company}. "
            f"I have 1 yr hands-on AWS (EC2/VPC/IAM/Lambda), Docker & Jenkins CI/CD experience as an AWS Admin Intern & DevOps Trainer. "
            f"Open to relocate across India/Remote & join immediately: https://www.linkedin.com/in/paavan-sai/"
        )

        # 2. Email Subject & Body
        email_subject = f"Application for {title} - Charugundla Paavansai (AWS & DevOps Engineer)"
        email_body = (
            f"Dear {company} Hiring Team,\n\n"
            f"I came across the {title} position at {company} and would like to apply.\n\n"
            f"I bring hands-on experience across AWS cloud infrastructure, CI/CD pipelines, and Linux administration:\n"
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
            "linkedin_search_url": linkedin_search_url
        }
