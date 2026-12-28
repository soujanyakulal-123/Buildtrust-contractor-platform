"""
app/core/email.py
─────────────────
Email notification service for BuildTrust.
Handles all outgoing emails — reviews, messages,
badge awards, and welcome emails.
"""

import os
from fastapi_mail import FastMail, MessageSchema, ConnectionConfig, MessageType
from pydantic import EmailStr

# ── Email config from environment ─────────────────────────
conf = ConnectionConfig(
    MAIL_USERNAME   = os.getenv("MAIL_USERNAME", ""),
    MAIL_PASSWORD   = os.getenv("MAIL_PASSWORD", ""),
    MAIL_FROM       = os.getenv("MAIL_FROM", "noreply@buildtrust.com"),
    MAIL_PORT       = int(os.getenv("MAIL_PORT", "587")),
    MAIL_SERVER     = os.getenv("MAIL_SERVER", "smtp.gmail.com"),
    MAIL_FROM_NAME  = os.getenv("MAIL_FROM_NAME", "BuildTrust"),
    MAIL_STARTTLS   = True,
    MAIL_SSL_TLS    = False,
    USE_CREDENTIALS = True,
    VALIDATE_CERTS  = True,
)

mail = FastMail(conf)


# ── Helper ─────────────────────────────────────────────────
async def send_email(
    to: str,
    subject: str,
    body: str
):
    """Send a plain HTML email."""
    try:
        message = MessageSchema(
            subject    = subject,
            recipients = [to],
            body       = body,
            subtype    = MessageType.html,
        )
        await mail.send_message(message)
        print(f"✅ Email sent to {to}: {subject}")
    except Exception as e:
        print(f"❌ Email failed to {to}: {e}")


# ══════════════════════════════════════════════════════════
# EMAIL TEMPLATES
# ══════════════════════════════════════════════════════════

def base_template(content: str) -> str:
    """Wrap content in a branded HTML email template."""
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="UTF-8">
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <style>
        body {{
          margin: 0; padding: 0;
          background: #f4f4f4;
          font-family: Arial, Helvetica, sans-serif;
          font-size: 15px;
          color: #333;
        }}
        .wrapper {{
          max-width: 560px;
          margin: 40px auto;
          background: #ffffff;
          border-radius: 6px;
          overflow: hidden;
          box-shadow: 0 2px 8px rgba(0,0,0,0.08);
        }}
        .header {{
          background: #0b0e15;
          padding: 24px 32px;
          display: flex;
          align-items: center;
        }}
        .logo {{
          font-size: 22px;
          font-weight: bold;
          color: #c8973a;
          letter-spacing: 1px;
        }}
        .body {{
          padding: 32px;
        }}
        h2 {{
          margin: 0 0 16px;
          font-size: 22px;
          color: #0b0e15;
        }}
        p {{
          margin: 0 0 14px;
          line-height: 1.65;
          color: #555;
        }}
        .btn {{
          display: inline-block;
          background: #c8973a;
          color: #ffffff !important;
          padding: 12px 28px;
          border-radius: 4px;
          text-decoration: none;
          font-weight: bold;
          margin: 8px 0 16px;
        }}
        .info-box {{
          background: #f8f6f2;
          border-left: 3px solid #c8973a;
          padding: 14px 18px;
          border-radius: 0 4px 4px 0;
          margin: 16px 0;
        }}
        .info-box p {{ margin: 4px 0; color: #444; font-size: 14px; }}
        .info-box .label {{
          font-size: 10px;
          letter-spacing: 1.5px;
          text-transform: uppercase;
          color: #999;
          margin-bottom: 2px !important;
        }}
        .stars {{ color: #c8973a; font-size: 18px; }}
        .footer {{
          background: #f8f8f8;
          padding: 20px 32px;
          border-top: 1px solid #eee;
          font-size: 12px;
          color: #aaa;
          text-align: center;
          line-height: 1.6;
        }}
        .footer a {{ color: #c8973a; }}
        .divider {{
          height: 1px;
          background: #eee;
          margin: 20px 0;
        }}
      </style>
    </head>
    <body>
      <div class="wrapper">
        <div class="header">
          <div class="logo">⬡ BuildTrust</div>
        </div>
        <div class="body">
          {content}
        </div>
        <div class="footer">
          © 2025 BuildTrust. All rights reserved.<br>
          <a href="http://127.0.0.1:8000">Visit BuildTrust</a> ·
          <a href="http://127.0.0.1:8000/login">Login</a>
        </div>
      </div>
    </body>
    </html>
    """


# ── 1. Welcome email after signup ─────────────────────────
async def send_welcome_email(to: str, full_name: str, role: str):
    role_msg = (
        "Start by creating your contractor profile to attract clients."
        if role == "contractor"
        else "Start by browsing verified contractors for your next project."
    )
    content = f"""
        <h2>Welcome to BuildTrust, {full_name}! 🏗️</h2>
        <p>Your account has been created successfully.
           You're registered as a <strong>{role.title()}</strong>.</p>
        <p>{role_msg}</p>
        <div class="divider"></div>
        <a href="http://127.0.0.1:8000/contractors" class="btn">
          Browse Contractors →
        </a>
        <p style="font-size:13px; color:#999; margin-top:16px">
          If you did not create this account, please ignore this email.
        </p>
    """
    await send_email(
        to      = to,
        subject = "Welcome to BuildTrust 🏗️",
        body    = base_template(content)
    )


# ── 2. New review notification ────────────────────────────
async def send_review_notification(
    to: str,
    contractor_name: str,
    reviewer_name: str,
    rating: int,
    review_text: str,
    contractor_id: int
):
    stars = "★" * rating + "☆" * (5 - rating)
    short_review = review_text[:200] + ("…" if len(review_text) > 200 else "")
    content = f"""
        <h2>You received a new review! ⭐</h2>
        <p>A client has left a review for
           <strong>{contractor_name}</strong>.</p>
        <div class="info-box">
          <p class="label">Reviewer</p>
          <p><strong>{reviewer_name}</strong></p>
          <p class="label" style="margin-top:10px">Rating</p>
          <p class="stars">{stars}</p>
          <p class="label" style="margin-top:10px">Review</p>
          <p>"{short_review}"</p>
        </div>
        <a href="http://127.0.0.1:8000/contractors/{contractor_id}"
           class="btn">
          View Your Profile →
        </a>
        <p style="font-size:13px; color:#999; margin-top:16px">
          You can respond to this review from your profile page.
        </p>
    """
    await send_email(
        to      = to,
        subject = f"New {rating}★ Review — {contractor_name}",
        body    = base_template(content)
    )


# ── 3. New message notification ───────────────────────────
async def send_message_notification(
    to: str,
    contractor_name: str,
    sender_name: str,
    sender_email: str,
    subject: str,
    message: str,
    contractor_id: int
):
    short_msg = message[:300] + ("…" if len(message) > 300 else "")
    content = f"""
        <h2>New Message from a Client 💬</h2>
        <p>Someone is interested in working with
           <strong>{contractor_name}</strong>.</p>
        <div class="info-box">
          <p class="label">From</p>
          <p><strong>{sender_name}</strong> — {sender_email}</p>
          <p class="label" style="margin-top:10px">Subject</p>
          <p><strong>{subject}</strong></p>
          <p class="label" style="margin-top:10px">Message</p>
          <p>"{short_msg}"</p>
        </div>
        <a href="http://127.0.0.1:8000/contractor/dashboard"
           class="btn">
          View in Dashboard →
        </a>
        <p style="font-size:13px; color:#999; margin-top:16px">
          Reply directly to this client at:
          <a href="mailto:{sender_email}">{sender_email}</a>
        </p>
    """
    await send_email(
        to      = to,
        subject = f"New Enquiry: {subject}",
        body    = base_template(content)
    )


# ── 4. Profile verified notification ─────────────────────
async def send_verified_notification(
    to: str,
    contractor_name: str,
    contractor_id: int
):
    content = f"""
        <h2>Your Profile is Now Verified! ✓</h2>
        <p>Congratulations — <strong>{contractor_name}</strong>
           has been verified by the BuildTrust team.</p>
        <div class="info-box">
          <p>Your profile now displays the
             <strong>✓ Verified</strong> badge, which helps
             you rank higher in search results and builds
             client trust.</p>
        </div>
        <a href="http://127.0.0.1:8000/contractors/{contractor_id}"
           class="btn">
          View Your Profile →
        </a>
        <p style="font-size:13px; color:#999; margin-top:16px">
          Keep your license and insurance documents up to date
          to maintain your verified status.
        </p>
    """
    await send_email(
        to      = to,
        subject = "✓ Your BuildTrust Profile is Verified",
        body    = base_template(content)
    )


# ── 5. Password reset email ───────────────────────────────
async def send_password_reset_email(
    to: str,
    full_name: str,
    reset_token: str
):
    reset_url = f"http://127.0.0.1:8000/reset-password?token={reset_token}"
    content = f"""
        <h2>Password Reset Request 🔑</h2>
        <p>Hi <strong>{full_name}</strong>,</p>
        <p>We received a request to reset your BuildTrust password.
           Click the button below to set a new password.
           This link expires in <strong>30 minutes</strong>.</p>
        <a href="{reset_url}" class="btn">
          Reset My Password →
        </a>
        <div class="divider"></div>
        <p style="font-size:13px; color:#999">
          If you did not request a password reset,
          please ignore this email. Your password will not change.
        </p>
        <p style="font-size:12px; color:#bbb">
          Link: {reset_url}
        </p>
    """
    await send_email(
        to      = to,
        subject = "Reset Your BuildTrust Password",
        body    = base_template(content)
    )


# ── 6. New contractor registration (admin alert) ──────────
async def send_admin_new_contractor_alert(
    admin_email: str,
    contractor_name: str,
    contractor_email: str,
    specialty: str,
    contractor_id: int
):
    content = f"""
        <h2>New Contractor Registered 🏗️</h2>
        <p>A new contractor has created a profile and
           is awaiting verification.</p>
        <div class="info-box">
          <p class="label">Business Name</p>
          <p><strong>{contractor_name}</strong></p>
          <p class="label" style="margin-top:10px">Email</p>
          <p>{contractor_email}</p>
          <p class="label" style="margin-top:10px">Specialty</p>
          <p>{specialty}</p>
        </div>
        <a href="http://127.0.0.1:8000/admin/contractors"
           class="btn">
          Review in Admin Panel →
        </a>
    """
    await send_email(
        to      = admin_email,
        subject = f"New Contractor: {contractor_name} — Needs Review",
        body    = base_template(content)
    )