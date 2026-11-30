import html
import json
import logging
import os
import re
import time
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

from models.job import JobPost

logger = logging.getLogger("JSA.PDFResumeBuilder")


class PDFResumeBuilder:
    """
    Builds dynamic, job-tailored, single-page ATS-optimized PDF resumes for
    Charugundla Paavansai using ReportLab (XML-entity safe & cross-platform).
    - Reorders technical skills and projects dynamically to prioritize JD keywords.
    - Adapts header focus per role track (AWS DevOps, Cloud Support, SRE, Linux, Platform).
    - Auto-purges generated resumes older than 2 days (48 hours).
    """

    def __init__(self, profile_path: str = "config/master_profile.json", output_dir: str = "generated_resumes"):
        self.profile_path = profile_path
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)
        self.profile = self._load_profile()

    def _load_profile(self):
        if os.path.exists(self.profile_path):
            with open(self.profile_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    def cleanup_old_resumes(self, max_age_days: int = 2) -> int:
        if not os.path.exists(self.output_dir):
            return 0
        now = time.time()
        max_age_seconds = max_age_days * 86400
        deleted = 0
        for filename in os.listdir(self.output_dir):
            if filename == ".gitkeep":
                continue
            filepath = os.path.join(self.output_dir, filename)
            if os.path.isfile(filepath):
                try:
                    if now - os.path.getmtime(filepath) > max_age_seconds:
                        os.remove(filepath)
                        deleted += 1
                        logger.info(f"Auto-deleted 2-day-old resume: {filename}")
                except Exception as e:
                    logger.debug(f"Could not remove old resume {filename}: {e}")
        return deleted

    @staticmethod
    def _esc(val: str) -> str:
        """XML-escape strings for ReportLab Paragraph parser (&, <, >)."""
        return html.escape(str(val or ""), quote=False)

    @staticmethod
    def _track_label(title_lower: str) -> str:
        if any(k in title_lower for k in ("cloud support", "cloud operations", "cloud ops")):
            return "CLOUD SUPPORT & AWS OPERATIONS SPECIALIST"
        if "sre" in title_lower or "site reliability" in title_lower:
            return "SITE RELIABILITY & AWS INFRASTRUCTURE ENGINEER"
        if "linux" in title_lower or "sysadmin" in title_lower or "system admin" in title_lower:
            return "LINUX SYSTEMS & AWS CLOUD ADMINISTRATOR"
        if "platform" in title_lower or "infrastructure" in title_lower:
            return "CLOUD PLATFORM & INFRASTRUCTURE ENGINEER"
        return "AWS & DEVOPS ENGINEER"

    @staticmethod
    def _prioritize_list(items: list, priority_terms: list) -> list:
        prio = [s for s in items if any(p in s.lower() for p in priority_terms)]
        rest = [s for s in items if s not in prio]
        return prio + rest

    def generate_pdf(self, job: JobPost) -> str:
        self.cleanup_old_resumes(max_age_days=2)
        clean_company = re.sub(r"[^a-zA-Z0-9]+", "_", job.company).strip("_").lower()[:28] or "company"
        fp_suffix = (job.fingerprint or job.generate_fingerprint())[:6]
        pdf_filename = f"Resume_Paavansai_{clean_company}_{fp_suffix}.pdf"
        pdf_path = os.path.join(self.output_dir, pdf_filename)

        doc = SimpleDocTemplate(
            pdf_path,
            pagesize=letter,
            leftMargin=36,
            rightMargin=36,
            topMargin=30,
            bottomMargin=30,
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "DocTitle", parent=styles["Normal"], fontName="Helvetica-Bold",
            fontSize=17.5, leading=20, textColor=colors.HexColor("#0F172A"), alignment=1,
        )
        subtitle_style = ParagraphStyle(
            "Subtitle", parent=styles["Normal"], fontName="Helvetica-Bold",
            fontSize=9.5, leading=12.5, textColor=colors.HexColor("#0284C7"), alignment=1,
        )
        contact_style = ParagraphStyle(
            "Contact", parent=styles["Normal"], fontName="Helvetica",
            fontSize=8.5, leading=11, textColor=colors.HexColor("#475569"), alignment=1,
        )
        h2_style = ParagraphStyle(
            "Heading2", parent=styles["Normal"], fontName="Helvetica-Bold",
            fontSize=10.5, leading=13, textColor=colors.HexColor("#0F172A"),
            spaceBefore=6, spaceAfter=2,
        )
        body_style = ParagraphStyle(
            "Body", parent=styles["Normal"], fontName="Helvetica",
            fontSize=8.5, leading=11.5, textColor=colors.HexColor("#1E293B"),
        )
        bullet_style = ParagraphStyle(
            "Bullet", parent=styles["Normal"], fontName="Helvetica",
            fontSize=8.5, leading=11, textColor=colors.HexColor("#1E293B"),
            leftIndent=12, firstLineIndent=-8,
        )

        elements = []
        p = self.profile
        personal = p.get("personal", {})
        target_role = job.title if job.title else "AWS & DevOps Engineer"
        track = self._track_label(target_role.lower())

        # Prioritize skills matching this JD
        jd_tokens = [s.lower() for s in (getattr(job, "matched_skills", None) or [])]
        jd_blob = f"{target_role} {job.description or ''}".lower()
        for tok in ("ec2", "s3", "iam", "vpc", "lambda", "docker", "jenkins", "terraform", "kubernetes", "linux", "python", "cloudwatch"):
            if tok in jd_blob and tok not in jd_tokens:
                jd_tokens.append(tok)

        # 1. Header
        elements.append(Paragraph(self._esc(personal.get("full_name", "Charugundla Paavansai").upper()), title_style))
        elements.append(Spacer(1, 2))
        elements.append(Paragraph(f"{self._esc(target_role.upper())}  |  {track}", subtitle_style))
        elements.append(Spacer(1, 3))
        contact_text = (
            f"{self._esc(personal.get('phone'))} | {self._esc(personal.get('email'))} | "
            f"{self._esc(personal.get('location'))} | {self._esc(personal.get('linkedin'))}"
        )
        elements.append(Paragraph(contact_text, contact_style))
        elements.append(Spacer(1, 4))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CBD5E1"), spaceAfter=4))

        # 2. Professional Summary (tailored headline + base summary)
        elements.append(Paragraph("PROFESSIONAL SUMMARY", h2_style))
        elements.append(Paragraph(self._esc(p.get("summary", "")), body_style))
        elements.append(Spacer(1, 4))

        # 3. Technical Skills (reordered to put matched JD keywords first)
        elements.append(Paragraph("TECHNICAL SKILLS", h2_style))
        skills = p.get("skills", {})
        aws_list = self._prioritize_list(skills.get("aws_core", []) + skills.get("aws_serverless_ai", []), jd_tokens)
        devops_list = self._prioritize_list(skills.get("devops_tools", []), jd_tokens)
        practices_list = self._prioritize_list(skills.get("practices", []), jd_tokens)
        prog_list = self._prioritize_list(skills.get("programming", []), jd_tokens)

        elements.append(Paragraph(f"<b>AWS Core &amp; Serverless:</b> {self._esc(', '.join(aws_list))}", body_style))
        elements.append(Paragraph(f"<b>DevOps &amp; CI/CD Tools:</b> {self._esc(', '.join(devops_list))}", body_style))
        elements.append(Paragraph(f"<b>Practices &amp; Automation:</b> {self._esc(', '.join(practices_list))}", body_style))
        elements.append(Paragraph(f"<b>Scripting &amp; Languages:</b> {self._esc(', '.join(prog_list))}", body_style))
        elements.append(Spacer(1, 4))

        # 4. Professional Experience
        elements.append(Paragraph("PROFESSIONAL EXPERIENCE", h2_style))
        for exp in p.get("experience", []):
            role_header = (
                f"<b>{self._esc(exp.get('role'))}</b> — "
                f"<i>{self._esc(exp.get('company'))}</i> ({self._esc(exp.get('duration'))})"
            )
            elements.append(Paragraph(role_header, body_style))
            for h in exp.get("highlights", []):
                elements.append(Paragraph(f"• {self._esc(h)}", bullet_style))
            elements.append(Spacer(1, 3))

        # 5. Technical Projects (sorted by keyword overlap with this specific JD)
        elements.append(Paragraph("RELEVANT TECHNICAL PROJECTS", h2_style))
        projects = list(p.get("projects", []))
        projects.sort(
            key=lambda pr: sum(
                1 for kw in jd_tokens
                if kw in f"{pr.get('title', '')} {' '.join(pr.get('technologies', []))} {pr.get('description', '')}".lower()
            ),
            reverse=True,
        )
        for proj in projects[:3]:
            techs = ", ".join(proj.get("technologies", []))
            elements.append(Paragraph(f"<b>{self._esc(proj.get('title'))}</b> [{self._esc(techs)}]", body_style))
            elements.append(Paragraph(f"• {self._esc(proj.get('description'))}", bullet_style))
            elements.append(Spacer(1, 2))

        # 6. Education & Training
        elements.append(Paragraph("EDUCATION &amp; TECHNICAL TRAINING", h2_style))
        edu = p.get("education", [{}])[0]
        elements.append(Paragraph(
            f"<b>{self._esc(edu.get('degree'))}</b>, {self._esc(edu.get('institution'))} "
            f"({self._esc(edu.get('graduation_year'))}) — CGPA: {self._esc(edu.get('cgpa'))}",
            body_style,
        ))
        certs = [f"{c.get('name')} ({c.get('issuer')})" for c in p.get("certifications", [])]
        elements.append(Paragraph(f"<b>Coursework &amp; Training:</b> {self._esc(', '.join(certs))}", body_style))

        doc.build(elements)
        return pdf_path
