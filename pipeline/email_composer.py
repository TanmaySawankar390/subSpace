from pipeline.models import Contact


def compose_email(contact: Contact, sender_name: str) -> dict:
    first = contact.first_name
    company = contact.company.name or contact.company.domain
    industry = contact.company.industry or "your industry"
    title = contact.title

    subject = f"{first}, quick question about {company}'s growth"

    body_text = f"""Hi {first},

I came across {company} while researching teams doing interesting work in {industry} — and given your role as {title}, I thought you'd be the right person to reach out to.

We help {industry} companies automate their sales outreach — specifically the sourcing-to-email pipeline that most teams are still doing manually. The result is usually 3–5x more qualified conversations per week without adding headcount.

Would a 15-minute call next week make sense to see if there's a fit?

Best,
{sender_name}"""

    body_html = f"""
<div style="font-family: Georgia, serif; font-size: 15px; color: #1a1a1a; max-width: 560px; line-height: 1.7;">
  <p>Hi {first},</p>
  <p>
    I came across <strong>{company}</strong> while researching teams doing interesting work in {industry} —
    and given your role as <strong>{title}</strong>, I thought you'd be the right person to reach out to.
  </p>
  <p>
    We help {industry} companies automate their sales outreach — specifically the sourcing-to-email
    pipeline that most teams are still doing manually. The result is usually <strong>3–5x more qualified
    conversations per week</strong> without adding headcount.
  </p>
  <p>Would a 15-minute call next week make sense to see if there's a fit?</p>
  <p>Best,<br><strong>{sender_name}</strong></p>
</div>
"""

    return {
        "subject": subject,
        "body_html": body_html,
        "body_text": body_text,
    }
