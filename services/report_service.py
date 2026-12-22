from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

def candidate_pdf(candidate, match):
    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 55
    p.setTitle(f"Candidate report - {candidate.full_name}")
    p.setFont("Helvetica-Bold", 18)
    p.drawString(48, y, "Candidate Review Report")
    y -= 35
    p.setFont("Helvetica", 11)
    lines = [
        f"Candidate: {candidate.full_name}",
        f"Email: {candidate.email or 'Not provided'}",
        f"Education: {candidate.education or 'Not provided'}",
        f"Current status: {candidate.status}",
        f"Created: {candidate.created_at.strftime('%Y-%m-%d')}",
    ]
    if match:
        lines += [
            f"Latest job match score: {match.score:.1f}%",
            f"Matched required skills: {match.matched_skills or 'None recorded'}",
            f"Missing required skills: {match.missing_skills or 'None recorded'}",
            f"Preferred skills found: {match.preferred_matches or 'None recorded'}",
            f"Scoring explanation: {match.explanation}",
        ]
    lines += ["", "Important: This report is decision-support only. It is not a validated",
              "measure of candidate ability and must not be used as the sole basis",
              "for employment decisions. Verify information with the candidate."]
    for line in lines:
        if y < 60:
            p.showPage()
            y = height - 55
        p.drawString(48, y, line[:110])
        y -= 19
    p.save()
    buffer.seek(0)
    return buffer.getvalue()
