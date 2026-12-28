"""
main.py
───────
BuildTrust — Construction Contractor Aggregator
FastAPI application entry point.
"""

import json
import os
import secrets
import shutil
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import List

from fastapi import Cookie, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from itsdangerous import URLSafeTimedSerializer
from passlib.context import CryptContext
from app.tasks.badges import (
    check_badges_for_all_contractors,
    check_all_badges_for_contractor,
    BADGE_DEFINITIONS,
)
from app.core.database import (
    get_db_connection,
    create_tables,
    seed_sample_data,
    create_admin_user,
    update_trust_score
)

# ── App factory ───────────────────────────────────────────
app = FastAPI(title="BuildTrust", version="1.0.0")

# Static files
app.mount("/static", StaticFiles(directory="static"), name="static")
os.makedirs("static/uploads", exist_ok=True)

# Templates
templates = Jinja2Templates(directory="templates")

# Allowed image types and the extension each is saved with
IMAGE_EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}

# Licence documents are private, so they live outside /static
LICENCE_DIR = "private/licences"

# Auth helpers
pwd_context = CryptContext(
    schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=12
)
from dotenv import load_dotenv
load_dotenv()

# Imported after load_dotenv so the mail settings are available
from app.core.email import send_password_reset_email

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError(
        "SECRET_KEY is not set. Add SECRET_KEY=<a long random value> to your .env file."
    )
serializer = URLSafeTimedSerializer(SECRET_KEY)

# Startup
create_tables()
seed_sample_data()
create_admin_user()
check_badges_for_all_contractors()


# ══════════════════════════════════════════════════════════
# SESSION HELPERS
# ══════════════════════════════════════════════════════════

def create_session(user_id: int, username: str, role: str) -> str:
    return serializer.dumps(
        {"user_id": user_id, "username": username, "role": role}
    )


def get_session(session_token: str = None) -> dict | None:
    if not session_token:
        return None
    try:
        return serializer.loads(session_token, max_age=60 * 60 * 24 * 30)
    except Exception:
        return None


def require_admin_session(session_token: str) -> dict | None:
    user = get_session(session_token)
    if not user or user.get("role") != "admin":
        return None
    return user


# ══════════════════════════════════════════════════════════
# PUBLIC PAGES
# ══════════════════════════════════════════════════════════

@app.get("/", response_class=HTMLResponse)
async def index(
    request: Request,
    session_token: str = Cookie(default=None)
):
    conn = get_db_connection()
    featured = conn.execute(
        "SELECT * FROM contractors ORDER BY avg_rating DESC LIMIT 3"
    ).fetchall()
    total_contractors = conn.execute(
        "SELECT COUNT(*) FROM contractors"
    ).fetchone()[0]
    total_users = conn.execute(
        "SELECT COUNT(*) FROM users"
    ).fetchone()[0]
    conn.close()
    user = get_session(session_token)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "page_title":         "BuildTrust — Home",
            "user":               user,
            "featured_contractors": featured,
            "total_contractors":  total_contractors,
            "total_users":        total_users,
        },
    )


@app.get("/contractors", response_class=HTMLResponse)
async def contractors_page(
    request: Request,
    q: str = "",
    specialty: str = "",
    location: str = "",
    min_budget: str = "",
    max_budget: str = "",
    safety_level: str = "",
    sort: str = "rating",
    session_token: str = Cookie(default=None)
):
    conn = get_db_connection()
    query  = "SELECT * FROM contractors WHERE 1=1"
    params = []

    # Name search
    if q:
        query += " AND business_name LIKE ?"
        params.append(f"%{q}%")

    # Specialty
    if specialty:
        query += " AND specialty = ?"
        params.append(specialty)

    # Location
    if location:
        query += " AND (location LIKE ? OR city LIKE ? OR state LIKE ?)"
        params.extend([f"%{location}%", f"%{location}%", f"%{location}%"])

    # Safety level
    if safety_level:
        query += " AND safety_badge_level >= ?"
        params.append(int(safety_level))

    # ── Budget filter logic ────────────────────────────
    # Client enters budget in lakhs
    # We match against contractor's min/max range
    # Rule: show contractor if client budget OVERLAPS
    #       with contractor's accepted range

    if min_budget:
        try:
            # Client's minimum budget in cents
            client_min_cents = int(float(min_budget) * 100_000 * 100)

            # Show contractors whose MAX budget >= client's min
            # (contractor can handle at least what client wants to spend)
            query += """ AND (
                max_project_budget_cents = 0
                OR max_project_budget_cents >= ?
            )"""
            params.append(client_min_cents)
        except ValueError:
            pass

    if max_budget:
        try:
            # Client's maximum budget in cents
            client_max_cents = int(float(max_budget) * 100_000 * 100)

            # Show contractors whose MIN budget <= client's max
            # (contractor accepts projects within client's price range)
            query += """ AND (
                min_project_budget_cents = 0
                OR min_project_budget_cents <= ?
            )"""
            params.append(client_max_cents)
        except ValueError:
            pass

    # Sort
    order_map = {
        "rating":     "avg_rating DESC",
        "experience": "years_experience DESC",
        "safety":     "safety_badge_level DESC",
        "reviews":    "review_count DESC",
        "trust":      "trust_score DESC",
        "name":       "business_name ASC",
    }
    query += f" ORDER BY {order_map.get(sort, 'avg_rating DESC')}"

    contractors = conn.execute(query, params).fetchall()

    # Distinct locations for autocomplete
    locations = conn.execute("""
        SELECT DISTINCT location FROM contractors
        WHERE location IS NOT NULL AND location != ''
        ORDER BY location
    """).fetchall()

    conn.close()
    user = get_session(session_token)

    return templates.TemplateResponse(
        request=request,
        name="contractors.html",
        context={
            "page_title":   "Find Contractors — BuildTrust",
            "user":         user,
            "contractors":  contractors,
            "total":        len(contractors),
            "q":            q,
            "specialty":    specialty,
            "location":     location,
            "min_budget":   min_budget,
            "max_budget":   max_budget,
            "safety_level": safety_level,
            "sort":         sort,
            "locations":    locations,
        },
    )
@app.get("/contractors/{contractor_id}", response_class=HTMLResponse)
async def contractor_detail(
    request: Request,
    contractor_id: int,
    session_token: str = Cookie(default=None)
):
    conn = get_db_connection()
    contractor = conn.execute(
        "SELECT * FROM contractors WHERE id = ?", (contractor_id,)
    ).fetchone()
    if not contractor:
        conn.close()
        return templates.TemplateResponse(
            request=request,
            name="404.html",
            context={"page_title": "Not Found"},
            status_code=404,
        )
    reviews = conn.execute(
        """SELECT r.*, u.full_name FROM reviews r
           JOIN users u ON r.user_id = u.id
           WHERE r.contractor_id = ?
           ORDER BY r.created_at DESC""",
        (contractor_id,),
    ).fetchall()
    photos = conn.execute(
        """SELECT * FROM project_photos
           WHERE contractor_id = ? AND is_deleted = 0
           ORDER BY uploaded_at DESC""",
        (contractor_id,),
    ).fetchall()
    badges = conn.execute(
        """SELECT * FROM milestone_badges
           WHERE contractor_id=? AND is_active=1
           ORDER BY awarded_at DESC""",
        (contractor_id,),
    ).fetchall()
    # Get complaint count and project count
    project_count = conn.execute(
        "SELECT COUNT(*) FROM projects WHERE contractor_id=? AND status='completed'",
        (contractor_id,)
    ).fetchone()[0]

    complaints_count = conn.execute(
        "SELECT COUNT(*) FROM complaints WHERE contractor_id=? AND status='pending'",
        (contractor_id,)
    ).fetchone()[0]
    conn.close()
    user = get_session(session_token)
    is_owner = user is not None and contractor["user_id"] == user["user_id"]
    return templates.TemplateResponse(
        request=request,
        name="contractor_detail.html",
        context={
            "page_title":  f"{contractor['business_name']} — BuildTrust",
            "user":        user,
            "contractor":  contractor,
            "reviews":     reviews,
            "photos":      photos,
            "is_owner":    is_owner,
            "badges": badges,
            "project_count": project_count,
            "complaints_count":complaints_count
        },
    )


# ══════════════════════════════════════════════════════════
# AUTH PAGES
# ══════════════════════════════════════════════════════════

@app.get("/login", response_class=HTMLResponse)
async def login_page(
    request: Request,
    session_token: str = Cookie(default=None)
):
    if get_session(session_token):
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"page_title": "Login — BuildTrust"},
    )


@app.get("/signup", response_class=HTMLResponse)
async def signup_page(
    request: Request,
    session_token: str = Cookie(default=None)
):
    if get_session(session_token):
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="signup.html",
        context={"page_title": "Sign Up — BuildTrust"},
    )


# ── Forgot Password ───────────────────────────────────────
@app.get("/forgot-password", response_class=HTMLResponse)
async def forgot_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="forgot_password.html",
        context={"page_title": "Forgot Password — BuildTrust"},
    )


@app.post("/api/forgot-password")
async def handle_forgot(request: Request, username: str = Form(...)):
    conn = get_db_connection()
    user = conn.execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()

    if user and user["email"]:
        token = secrets.token_urlsafe(32)
        expiry = (datetime.now() + timedelta(minutes=30)).isoformat()
        conn.execute(
            "UPDATE users SET reset_token = ?, reset_token_expiry = ? WHERE id = ?",
            (token, expiry, user["id"]),
        )
        conn.commit()
        await send_password_reset_email(user["email"], user["full_name"], token)
    conn.close()

    # Same message either way, so nobody can discover which usernames exist
    return templates.TemplateResponse(
        request=request,
        name="forgot_password.html",
        context={"page_title": "Forgot Password — BuildTrust", "success": True},
    )


# ── Reset Password ────────────────────────────────────────
@app.get("/reset-password", response_class=HTMLResponse)
async def reset_password_page(
    request: Request,
    token: str = ""
):
    if not token:
        return RedirectResponse(url="/forgot-password", status_code=302)

    conn = get_db_connection()
    user_data = conn.execute(
        "SELECT * FROM users WHERE reset_token = ?", (token,)
    ).fetchone()
    conn.close()

    # Check token exists and is not expired
    if not user_data:
        return templates.TemplateResponse(
            request=request,
            name="reset_password.html",
            context={
                "page_title": "Reset Password — BuildTrust",
                "error":      "Invalid or expired reset link. Please request a new one.",
                "token":      "",
            },
        )

    expiry = datetime.fromisoformat(user_data["reset_token_expiry"])
    if datetime.now() > expiry:
        return templates.TemplateResponse(
            request=request,
            name="reset_password.html",
            context={
                "page_title": "Reset Password — BuildTrust",
                "error":      "This reset link has expired. Please request a new one.",
                "token":      "",
            },
        )

    return templates.TemplateResponse(
        request=request,
        name="reset_password.html",
        context={
            "page_title": "Reset Password — BuildTrust",
            "token":      token,
            "username":   user_data["username"],
        },
    )


@app.post("/api/reset-password")
async def handle_reset_password(
    request: Request,
    token: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
):
    # Check passwords match
    if new_password != confirm_password:
        return templates.TemplateResponse(
            request=request,
            name="reset_password.html",
            context={
                "page_title": "Reset Password — BuildTrust",
                "error":      "Passwords do not match. Please try again.",
                "token":      token,
            },
        )

    # Check password length
    if len(new_password) < 8:
        return templates.TemplateResponse(
            request=request,
            name="reset_password.html",
            context={
                "page_title": "Reset Password — BuildTrust",
                "error":      "Password must be at least 8 characters.",
                "token":      token,
            },
        )

    conn = get_db_connection()
    user_data = conn.execute(
        "SELECT * FROM users WHERE reset_token = ?", (token,)
    ).fetchone()

    if not user_data:
        conn.close()
        return templates.TemplateResponse(
            request=request,
            name="reset_password.html",
            context={
                "page_title": "Reset Password — BuildTrust",
                "error":      "Invalid reset link. Please request a new one.",
                "token":      "",
            },
        )

    # Check token not expired
    expiry = datetime.fromisoformat(user_data["reset_token_expiry"])
    if datetime.now() > expiry:
        conn.close()
        return templates.TemplateResponse(
            request=request,
            name="reset_password.html",
            context={
                "page_title": "Reset Password — BuildTrust",
                "error":      "This reset link has expired. Please request a new one.",
                "token":      "",
            },
        )

    # Hash new password and clear token
    hashed = pwd_context.hash(new_password[:72])
    conn.execute(
        """UPDATE users
           SET password = ?, reset_token = NULL, reset_token_expiry = NULL
           WHERE reset_token = ?""",
        (hashed, token)
    )
    conn.commit()
    conn.close()

    print(f"✅ Password reset successful for: {user_data['username']}")

    return templates.TemplateResponse(
        request=request,
        name="reset_password.html",
        context={
            "page_title": "Reset Password — BuildTrust",
            "success":    True,
            "username":   user_data["username"],
        },
    )


# ══════════════════════════════════════════════════════════
# AUTH ROUTES (POST)
# ══════════════════════════════════════════════════════════

@app.post("/api/signup")
async def handle_signup(
    request: Request,
    full_name: str = Form(...),
    username: str = Form(...),
    email: str = Form(default=""),
    password: str = Form(...),
    role: str = Form(default="owner"),
):
    # Never trust the role sent by the browser
    if role not in ("owner", "contractor"):
        role = "owner"
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        existing = cursor.execute(
            "SELECT id FROM users WHERE username = ?", (username,)
        ).fetchone()
        if existing:
            conn.close()
            return templates.TemplateResponse(
                request=request,
                name="signup.html",
                context={
                    "page_title": "Sign Up — BuildTrust",
                    "error": "Username already taken. Please choose another.",
                },
            )
        hashed = pwd_context.hash(password[:72])
        cursor.execute(
            """INSERT INTO users
               (full_name, username, email, password, role)
               VALUES (?,?,?,?,?)""",
            (full_name, username, email, hashed, role),
        )
        conn.commit()
        user_id = cursor.lastrowid
        conn.close()
        token = create_session(user_id, username, role)
        redirect_url = "/contractor-register" if role == "contractor" else "/client/dashboard"
        response = RedirectResponse(url=redirect_url, status_code=302)
        response.set_cookie(
            key="session_token", value=token,
            httponly=True, max_age=60 * 60 * 24 * 30
        )
        return response
    except Exception as e:
        return templates.TemplateResponse(
            request=request,
            name="signup.html",
            context={
                "page_title": "Sign Up — BuildTrust",
                "error": f"Something went wrong: {str(e)}",
            },
        )


@app.post("/api/login")
async def handle_login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    try:
        conn = get_db_connection()
        user = conn.execute(
             "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        conn.close()
        if not user or not pwd_context.verify(password[:72], user["password"]):
            return templates.TemplateResponse(
                request=request,
                name="login.html",
                context={
                    "page_title": "Login — BuildTrust",
                    "error": "Incorrect username or password.",
                },
            )
        token = create_session(user["id"], user["username"], user["role"])
        if user["role"] == "admin":
            redirect_url = "/admin"
        elif user["role"] == "contractor":
            redirect_url = "/contractor/dashboard"
        else:
            redirect_url = "/client/dashboard"
        response = RedirectResponse(url=redirect_url, status_code=302)
        response.set_cookie(
            key="session_token", value=token,
            httponly=True, max_age=60 * 60 * 24 * 30
        )
        return response
    except Exception as e:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "page_title": "Login — BuildTrust",
                "error": f"Something went wrong: {str(e)}",
            },
        )


@app.get("/logout")
async def logout():
    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie("session_token")
    return response


# ══════════════════════════════════════════════════════════
# REVIEWS
# ══════════════════════════════════════════════════════════

@app.post("/api/reviews/{contractor_id}")
async def submit_review(
    request: Request,
    contractor_id: int,
    rating: int = Form(...),
    review_text: str = Form(...),
    session_token: str = Cookie(default=None),
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        existing = cursor.execute(
            "SELECT id FROM reviews WHERE user_id=? AND contractor_id=?",
            (user["user_id"], contractor_id),
        ).fetchone()
        if existing:
            conn.close()
            return RedirectResponse(
                url=f"/contractors/{contractor_id}?error=already_reviewed",
                status_code=302,
            )
        cursor.execute(
            "INSERT INTO reviews (contractor_id, user_id, rating, review_text) VALUES (?,?,?,?)",
            (contractor_id, user["user_id"], rating, review_text),
        )
        avg = cursor.execute(
            "SELECT AVG(CAST(rating AS REAL)), COUNT(*) FROM reviews WHERE contractor_id=?",
            (contractor_id,),
        ).fetchone()
        cursor.execute(
            "UPDATE contractors SET avg_rating=?, review_count=? WHERE id=?",
            (round(avg[0], 1), avg[1], contractor_id),
        )
        conn.commit()
        # Prevent contractor from reviewing themselves
        conn = get_db_connection()
        contractor_check = conn.execute(
            "SELECT user_id FROM contractors WHERE id=?",
            (contractor_id,)
        ).fetchone()

        if contractor_check and contractor_check["user_id"] == user["user_id"]:
            conn.close()
            return RedirectResponse(
                url=f"/contractors/{contractor_id}?error=self_review",
                status_code=302
            )

        # Prevent contractors from reviewing anyone
        if user["role"] == "contractor":
            conn.close()
            return RedirectResponse(
                url=f"/contractors/{contractor_id}?error=contractor_review",
                status_code=302
            )
        conn.close()

    except Exception as e:
        print(f"Review error: {e}")
    return RedirectResponse(url=f"/contractors/{contractor_id}", status_code=302)


# ══════════════════════════════════════════════════════════
# CONTACT
# ══════════════════════════════════════════════════════════

@app.post("/api/contact/{contractor_id}")
async def contact_contractor(
    request: Request,
    contractor_id: int,
    subject: str = Form(...),
    message: str = Form(...),
    session_token: str = Cookie(default=None),
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    conn.execute(
        "INSERT INTO messages (contractor_id, sender_user_id, subject, message) VALUES (?,?,?,?)",
        (contractor_id, user["user_id"], subject, message),
    )
    conn.commit()
    # Prevent self-contact
    contractor_check = conn.execute(
        "SELECT user_id FROM contractors WHERE id=?",
        (contractor_id,)
    ).fetchone()

    if contractor_check and contractor_check["user_id"] == user["user_id"]:
        conn.close()
        return RedirectResponse(
            url=f"/contractors/{contractor_id}?error=self_contact",
            status_code=302
        )

    # Prevent contractors contacting other contractors
    if user["role"] == "contractor":
        conn.close()
        return RedirectResponse(
            url=f"/contractors/{contractor_id}?error=contractor_contact",
            status_code=302
        )
    conn.close()
    return RedirectResponse(
        url=f"/contractors/{contractor_id}?msg=sent", status_code=302
    )


# ══════════════════════════════════════════════════════════
# CONTRACTOR REGISTRATION
# ══════════════════════════════════════════════════════════

@app.get("/contractor-register", response_class=HTMLResponse)
async def contractor_register_page(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    existing = conn.execute(
        "SELECT id FROM contractors WHERE user_id=?", (user["user_id"],)
    ).fetchone()
    conn.close()
    if existing:
        return RedirectResponse(
            url=f"/contractors/{existing['id']}", status_code=302
        )
    return templates.TemplateResponse(
        request=request,
        name="contractor_register.html",
        context={"page_title": "Register as Contractor — BuildTrust", "user": user},
    )


@app.post("/api/contractor-register")
async def handle_contractor_register(
    request: Request,
    business_name: str = Form(...),
    specialty: str = Form(...),
    years_experience: int = Form(...),
    bio: str = Form(default=""),
    phone: str = Form(default=""),
    location: str = Form(default=""),
    website: str = Form(default=""),
    license_number: str = Form(default=""),
    license_class: str = Form(default=""),
    license_authority: str = Form(default=""),
    license_expiry: str = Form(default=""),
    gst_number: str = Form(default=""),
    pan_number: str = Form(default=""),
    safety_badge_level: int = Form(default=0),
    min_budget_lakhs: float = Form(default=0),
    max_budget_lakhs: float = Form(default=0),
    photo_caption: str = Form(default=""),
    photos: List[UploadFile] = File(default=[]),
    license_document: UploadFile = File(default=None),
    session_token: str = Cookie(default=None),
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        existing = cursor.execute(
            "SELECT id FROM contractors WHERE user_id=?",
            (user["user_id"],)
        ).fetchone()

        if existing:
            conn.close()
            return templates.TemplateResponse(
                request=request,
                name="contractor_register.html",
                context={
                    "page_title": "Register — BuildTrust",
                    "user": user,
                    "error": "You already have a contractor profile.",
                },
            )

        # 1. Convert lakhs values safely to Paise (Cents)
        try:
            min_cents = int(float(min_budget_lakhs) * 100000 * 100)
        except (ValueError, TypeError):
            min_cents = 0

        try:
            max_cents = int(float(max_budget_lakhs) * 100000 * 100)
        except (ValueError, TypeError):
            max_cents = 0

        # 2. Save licence document if uploaded
        ALLOWED_LICENSE_TYPES = {
            "image/jpeg": "jpg",
            "image/png": "png",
            "application/pdf": "pdf",
        }
        license_doc_filename = None
        if license_document and license_document.filename:
            if license_document.content_type not in ALLOWED_LICENSE_TYPES:
                conn.close()
                return templates.TemplateResponse(
                    request=request,
                    name="contractor_register.html",
                    context={
                        "page_title": "Register — BuildTrust",
                        "user": user,
                        "error": "License document must be a JPG, PNG, or PDF file.",
                    },
                )
            os.makedirs(LICENCE_DIR, exist_ok=True)
            ext = ALLOWED_LICENSE_TYPES[license_document.content_type]
            license_doc_filename = f"lic_{uuid.uuid4()}.{ext}"
            filepath = f"{LICENCE_DIR}/{license_doc_filename}"
            with open(filepath, "wb") as f:
                shutil.copyfileobj(license_document.file, f)

        # 3. Corrected SQL Insert matching database schema exactly
        cursor.execute("""
            INSERT INTO contractors (
                user_id, business_name, specialty,
                years_experience, bio, phone, location,
                website, license_number, license_class,
                license_authority, license_expiry,
                gst_number, pan_number,
                safety_badge_level, 
                min_project_budget_cents, max_project_budget_cents,
                avg_rating, review_count, is_verified,
                is_license_verified, is_gst_verified,
                license_document
            ) VALUES (
                ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0.0,0,0,0,0,?
            )
        """, (
            user["user_id"],
            business_name,
            specialty,
            years_experience,
            bio,
            phone,
            location,
            website,
            license_number,
            license_class,       # Added to match columns list order
            license_authority,   # Added to match columns list order
            license_expiry or None,
            gst_number,
            pan_number,
            safety_badge_level,
            min_cents,
            max_cents,
            license_doc_filename
        ))

        contractor_id = cursor.lastrowid

        # 4. Upload project photos
        os.makedirs("static/uploads", exist_ok=True)
        valid_photos = [
            p for p in photos
            if p.filename and p.content_type in ["image/jpeg","image/png"]
        ]
        for photo in valid_photos[:5]:
            ext = IMAGE_EXTENSIONS[photo.content_type]
            filename = f"{uuid.uuid4()}.{ext}"
            with open(f"static/uploads/{filename}", "wb") as f:
                shutil.copyfileobj(photo.file, f)
            cursor.execute(
                "INSERT INTO project_photos (contractor_id,filename,caption) VALUES (?,?,?)",
                (contractor_id, filename, photo_caption)
            )

        conn.commit()

        # 5. Calculate initial trust score
        from app.core.database import update_trust_score
        update_trust_score(contractor_id)

        conn.close()
        return RedirectResponse(
            url=f"/contractors/{contractor_id}", status_code=302
        )

    except Exception as e:
        print(f"❌ Registration error: {e}")
        return templates.TemplateResponse(
            request=request,
            name="contractor_register.html",
            context={
                "page_title": "Register — BuildTrust",
                "user": user,
                "error": f"Something went wrong: {str(e)}",
            },
        )
@app.post("/api/upload-photos/{contractor_id}")
async def upload_photos(
    request: Request,
    contractor_id: int,
    caption: str = Form(default=""),
    photos: List[UploadFile] = File(...),
    session_token: str = Cookie(default=None),
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        contractor = cursor.execute(
            "SELECT id FROM contractors WHERE id=? AND user_id=?",
            (contractor_id, user["user_id"]),
        ).fetchone()
        if not contractor:
            conn.close()
            return RedirectResponse(url=f"/contractors/{contractor_id}", status_code=302)
        os.makedirs("static/uploads", exist_ok=True)
        valid_photos = [
            p for p in photos
            if p.filename and p.content_type in ["image/jpeg", "image/png"]
        ]
        for photo in valid_photos[:5]:
            ext = IMAGE_EXTENSIONS[photo.content_type]
            filename = f"{uuid.uuid4()}.{ext}"
            with open(f"static/uploads/{filename}", "wb") as f:
                shutil.copyfileobj(photo.file, f)
            cursor.execute(
                "INSERT INTO project_photos (contractor_id, filename, caption) VALUES (?,?,?)",
                (contractor_id, filename, caption),
            )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"❌ Upload error: {e}")
    return RedirectResponse(url=f"/contractors/{contractor_id}", status_code=302)


# ══════════════════════════════════════════════════════════
# CLIENT DASHBOARD
# ══════════════════════════════════════════════════════════

@app.get("/client/dashboard", response_class=HTMLResponse)
async def client_dashboard(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()
    my_reviews = conn.execute(
        """SELECT r.*, c.business_name, c.specialty
           FROM reviews r
           JOIN contractors c ON r.contractor_id=c.id
           WHERE r.user_id=? ORDER BY r.created_at DESC""",
        (user["user_id"],),
    ).fetchall()
    my_messages = conn.execute(
        """SELECT m.*, c.business_name FROM messages m
           JOIN contractors c ON m.contractor_id=c.id
           WHERE m.sender_user_id=? ORDER BY m.created_at DESC""",
        (user["user_id"],),
    ).fetchall()
    recommended = conn.execute(
        "SELECT * FROM contractors WHERE is_verified=1 ORDER BY avg_rating DESC LIMIT 3"
    ).fetchall()
    user_data = conn.execute(
        "SELECT * FROM users WHERE id=?", (user["user_id"],)
    ).fetchone()
    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="client_dashboard.html",
        context={
            "page_title":   "My Dashboard — BuildTrust",
            "user":         user,
            "user_data":    user_data,
            "my_reviews":   my_reviews,
            "my_messages":  my_messages,
            "recommended":  recommended,
        },
    )


# ══════════════════════════════════════════════════════════
# CONTRACTOR DASHBOARD
# ══════════════════════════════════════════════════════════

@app.get("/contractor/dashboard", response_class=HTMLResponse)
async def contractor_dashboard(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    if user["role"] != "contractor":
        return RedirectResponse(url="/client/dashboard", status_code=302)

    conn = get_db_connection()
    profile = conn.execute(
        "SELECT * FROM contractors WHERE user_id=?", (user["user_id"],)
    ).fetchone()

    reviews  = []
    photos   = []
    messages = []

    if profile:
        reviews = conn.execute(
            """SELECT r.*, u.full_name FROM reviews r
               JOIN users u ON r.user_id=u.id
               WHERE r.contractor_id=? ORDER BY r.created_at DESC""",
            (profile["id"],),
        ).fetchall()
        photos = conn.execute(
            """SELECT * FROM project_photos
               WHERE contractor_id = ? AND is_deleted = 0
               ORDER BY uploaded_at DESC""",
            (profile["id"],),
        ).fetchall()
        messages = conn.execute(
            """SELECT m.*, u.full_name, u.email FROM messages m
               JOIN users u ON m.sender_user_id=u.id
               WHERE m.contractor_id=? ORDER BY m.created_at DESC""",
            (profile["id"],),
        ).fetchall()

    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="contractor_dashboard.html",
        context={
            "page_title":      "Contractor Dashboard — BuildTrust",
            "user":            user,
            "profile":         profile,
            "reviews":         reviews,
            "photos":          photos,
            "messages":        messages,
            "total_reviews":   len(reviews),
            "total_photos":    len(photos),
            "total_messages":  len(messages),
        },
    )


# ══════════════════════════════════════════════════════════
# PROFILE PAGE
# ══════════════════════════════════════════════════════════

@app.get("/profile", response_class=HTMLResponse)
async def profile_page(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    user_data = conn.execute(
        "SELECT * FROM users WHERE id=?", (user["user_id"],)
    ).fetchone()
    my_reviews = conn.execute(
        """SELECT r.*, c.business_name FROM reviews r
           JOIN contractors c ON r.contractor_id=c.id
           WHERE r.user_id=? ORDER BY r.created_at DESC""",
        (user["user_id"],),
    ).fetchall()
    conn.close()
    return templates.TemplateResponse(
        request=request,
        name="profile.html",
        context={
            "page_title": "My Profile — BuildTrust",
            "user":       user,
            "user_data":  user_data,
            "my_reviews": my_reviews,
        },
    )


# ══════════════════════════════════════════════════════════
# ADMIN PANEL
# ══════════════════════════════════════════════════════════

@app.get("/admin", response_class=HTMLResponse)
async def admin_panel(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    total_users        = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    total_contractors  = conn.execute("SELECT COUNT(*) FROM contractors").fetchone()[0]
    total_verified     = conn.execute("SELECT COUNT(*) FROM contractors WHERE is_verified=1").fetchone()[0]
    total_reviews      = conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
    total_messages     = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    pending_contractors = conn.execute("SELECT COUNT(*) FROM contractors WHERE is_verified=0").fetchone()[0]
    recent_users = conn.execute(
        "SELECT * FROM users ORDER BY created_at DESC LIMIT 5"
    ).fetchall()
    recent_reviews = conn.execute(
        """SELECT r.*, u.full_name, c.business_name FROM reviews r
           JOIN users u ON r.user_id=u.id
           JOIN contractors c ON r.contractor_id=c.id
           ORDER BY r.created_at DESC LIMIT 5""",
    ).fetchall()
    conn.close()
    return templates.TemplateResponse(
        request=request,
        name="admin_panel.html",
        context={
            "page_title":           "Admin Panel — BuildTrust",
            "user":                 user,
            "total_users":          total_users,
            "total_contractors":    total_contractors,
            "total_verified":       total_verified,
            "total_reviews":        total_reviews,
            "total_messages":       total_messages,
            "pending_contractors":  pending_contractors,
            "recent_users":         recent_users,
            "recent_reviews":       recent_reviews,
        },
    )


@app.get("/admin/contractors", response_class=HTMLResponse)
async def admin_contractors(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    contractors = conn.execute(
        """SELECT c.*, u.email, u.full_name FROM contractors c
           LEFT JOIN users u ON c.user_id=u.id
           ORDER BY c.created_at DESC"""
    ).fetchall()
    conn.close()
    return templates.TemplateResponse(
        request=request,
        name="admin_contractors.html",
        context={"page_title": "Manage Contractors — Admin", "user": user, "contractors": contractors},
    )


@app.get("/admin/users", response_class=HTMLResponse)
async def admin_users(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    users = conn.execute(
        """SELECT u.*,
           (SELECT COUNT(*) FROM reviews r WHERE r.user_id=u.id) AS review_count
           FROM users u ORDER BY u.created_at DESC"""
    ).fetchall()
    conn.close()
    return templates.TemplateResponse(
        request=request,
        name="admin_users.html",
        context={"page_title": "Manage Users — Admin", "user": user, "users": users},
    )


@app.get("/admin/reviews", response_class=HTMLResponse)
async def admin_reviews(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    reviews = conn.execute(
        """SELECT r.*, u.full_name, u.email, c.business_name FROM reviews r
           JOIN users u ON r.user_id=u.id
           JOIN contractors c ON r.contractor_id=c.id
           ORDER BY r.created_at DESC"""
    ).fetchall()
    conn.close()
    return templates.TemplateResponse(
        request=request,
        name="admin_reviews.html",
        context={"page_title": "Manage Reviews — Admin", "user": user, "reviews": reviews},
    )


@app.get("/admin/messages", response_class=HTMLResponse)
async def admin_messages(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    messages = conn.execute(
        """SELECT m.*, u.full_name, u.email, c.business_name FROM messages m
           JOIN users u ON m.sender_user_id=u.id
           JOIN contractors c ON m.contractor_id=c.id
           ORDER BY m.created_at DESC"""
    ).fetchall()
    conn.close()
    return templates.TemplateResponse(
        request=request,
        name="admin_messages.html",
        context={"page_title": "Messages — Admin", "user": user, "messages": messages},
    )


# ══════════════════════════════════════════════════════════
# ADMIN ANALYTICS
# ══════════════════════════════════════════════════════════

@app.get("/admin/analytics", response_class=HTMLResponse)
async def analytics(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()

    # ── KPI counts ────────────────────────────────────────
    total_contractors = conn.execute("SELECT COUNT(*) FROM contractors").fetchone()[0]
    total_users       = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    total_reviews     = conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
    total_verified    = conn.execute("SELECT COUNT(*) FROM contractors WHERE is_verified=1").fetchone()[0]
    total_messages    = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    total_pending     = conn.execute("SELECT COUNT(*) FROM contractors WHERE is_verified=0").fetchone()[0]

    verified_rate = (
        round((total_verified / total_contractors) * 100)
        if total_contractors > 0 else 0
    )

    avg_row = conn.execute(
        "SELECT ROUND(AVG(CAST(rating AS REAL)),1) FROM reviews"
    ).fetchone()[0]
    avg_platform_rating = float(avg_row) if avg_row else 0.0

    # ── Specialty breakdown ───────────────────────────────
    spec_rows = conn.execute(
        """SELECT specialty, COUNT(*) AS cnt FROM contractors
           WHERE specialty IS NOT NULL
           GROUP BY specialty ORDER BY cnt DESC"""
    ).fetchall()
    specialties = [{"name": r["specialty"], "count": r["cnt"]} for r in spec_rows]

    # ── Rating distribution — plain Python dict ───────────
    rating_dist = {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0}
    for row in conn.execute(
        "SELECT rating, COUNT(*) AS cnt FROM reviews GROUP BY rating"
    ).fetchall():
        key = str(row["rating"])
        if key in rating_dist:
            rating_dist[key] = row["cnt"]

    # ── Safety levels — plain Python dict ────────────────
    safety_levels = {"0": 0, "1": 0, "2": 0, "3": 0, "4": 0, "5": 0}
    for row in conn.execute(
        "SELECT safety_badge_level, COUNT(*) AS cnt FROM contractors GROUP BY safety_badge_level"
    ).fetchall():
        key = str(row["safety_badge_level"])
        if key in safety_levels:
            safety_levels[key] = row["cnt"]

    # ── Monthly data (last 8 months) ──────────────────────
    monthly_labels_list:      list[str] = []
    monthly_reviews_list:     list[int] = []
    monthly_users_list:       list[int] = []
    monthly_contractors_list: list[int] = []

    for i in range(7, -1, -1):
        d   = datetime.now() - timedelta(days=i * 30)
        mon = d.strftime("%Y-%m")
        monthly_labels_list.append(d.strftime("%b"))
        monthly_reviews_list.append(
            conn.execute(
                "SELECT COUNT(*) FROM reviews WHERE strftime('%Y-%m',created_at)=?",
                (mon,)
            ).fetchone()[0]
        )
        monthly_users_list.append(
            conn.execute(
                "SELECT COUNT(*) FROM users WHERE strftime('%Y-%m',created_at)=?",
                (mon,)
            ).fetchone()[0]
        )
        monthly_contractors_list.append(
            conn.execute(
                "SELECT COUNT(*) FROM contractors WHERE strftime('%Y-%m',created_at)=?",
                (mon,)
            ).fetchone()[0]
        )
        # ── Complaint stats ───────────────────────────────────
        total_complaints = conn.execute(
            "SELECT COUNT(*) FROM complaints"
        ).fetchone()[0]

        complaints_pending = conn.execute(
            "SELECT COUNT(*) FROM complaints WHERE status='pending'"
        ).fetchone()[0]

        complaints_resolved = conn.execute(
            "SELECT COUNT(*) FROM complaints WHERE status='resolved'"
        ).fetchone()[0]

        complaints_high = conn.execute(
            "SELECT COUNT(*) FROM complaints WHERE severity='high'"
        ).fetchone()[0]

        # Most complained contractors
        most_complained = conn.execute("""
                SELECT c.business_name, COUNT(comp.id) AS complaint_count
                FROM complaints comp
                JOIN contractors c ON comp.contractor_id = c.id
                GROUP BY comp.contractor_id
                ORDER BY complaint_count DESC
                LIMIT 5
            """).fetchall()

        # Monthly complaints (last 8 months)
        monthly_complaints = []
        for i in range(7, -1, -1):
            d = datetime.now() - timedelta(days=i * 30)
            mon = d.strftime("%Y-%m")
            cnt = conn.execute("""
                    SELECT COUNT(*) FROM complaints
                    WHERE strftime('%Y-%m', created_at) = ?
                """, (mon,)).fetchone()[0]
            monthly_complaints.append(cnt)

    # ── Top contractors ───────────────────────────────────
    top_contractors = conn.execute(
        """SELECT id, business_name, specialty, avg_rating,
                  review_count, safety_badge_level, is_verified
           FROM contractors
           ORDER BY avg_rating DESC, review_count DESC LIMIT 5"""
    ).fetchall()

    # ── Activity feed ─────────────────────────────────────
    activity: list[dict] = []

    for r in conn.execute(
        """SELECT r.created_at, u.full_name, c.business_name, r.rating
           FROM reviews r
           JOIN users u ON r.user_id=u.id
           JOIN contractors c ON r.contractor_id=c.id
           ORDER BY r.created_at DESC LIMIT 5"""
    ).fetchall():
        activity.append({
            "color": "gold",
            "text":  f"{r['full_name']} left a {r['rating']}★ review for {r['business_name']}",
            "time":  r["created_at"][:10],
        })

    for m in conn.execute(
        """SELECT m.created_at, u.full_name, c.business_name
           FROM messages m
           JOIN users u ON m.sender_user_id=u.id
           JOIN contractors c ON m.contractor_id=c.id
           ORDER BY m.created_at DESC LIMIT 3"""
    ).fetchall():
        activity.append({
            "color": "teal",
            "text":  f"{m['full_name']} sent a message to {m['business_name']}",
            "time":  m["created_at"][:10],
        })

    for u_row in conn.execute(
        "SELECT full_name, role, created_at FROM users ORDER BY created_at DESC LIMIT 3"
    ).fetchall():
        activity.append({
            "color": "blue",
            "text":  f"New {u_row['role']} registered: {u_row['full_name']}",
            "time":  u_row["created_at"][:10],
        })

    activity.sort(key=lambda x: x["time"], reverse=True)

    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="analytics.html",
        context={
            "page_title":                "Analytics — BuildTrust",
            "user":                      user,
            "total_contractors":         total_contractors,
            "total_users":               total_users,
            "total_reviews":             total_reviews,
            "total_verified":            total_verified,
            "total_messages":            total_messages,
            "total_pending":             total_pending,
            "verified_rate":             verified_rate,
            "avg_platform_rating":       avg_platform_rating,
            "specialties":               specialties,
            "rating_dist":               rating_dist,
            "safety_levels":             safety_levels,
            "monthly_labels_list":       monthly_labels_list,
            "monthly_reviews_list":      monthly_reviews_list,
            "monthly_users_list":        monthly_users_list,
            "monthly_contractors_list":  monthly_contractors_list,
            "top_contractors":           top_contractors,
            "activity":                  activity,
            "total_complaints": total_complaints,
            "complaints_pending": complaints_pending,
            "complaints_resolved": complaints_resolved,
            "complaints_high": complaints_high,
            "most_complained": most_complained,
            "monthly_complaints_list": monthly_complaints,
        },
    )


# ── Live stats API ────────────────────────────────────────
@app.get("/api/analytics/stats")
async def analytics_stats(session_token: str = Cookie(default=None)):
    user = require_admin_session(session_token)
    if not user:
        return {"error": "unauthorized"}
    conn = get_db_connection()
    stats = {
        "total_contractors": conn.execute("SELECT COUNT(*) FROM contractors").fetchone()[0],
        "total_users":       conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "total_reviews":     conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0],
        "total_verified":    conn.execute("SELECT COUNT(*) FROM contractors WHERE is_verified=1").fetchone()[0],
        "total_messages":    conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
    }
    conn.close()
    return stats


# ══════════════════════════════════════════════════════════
# ADMIN ACTIONS
# ══════════════════════════════════════════════════════════

@app.get("/admin/licence/{filename}")
async def view_licence(filename: str, session_token: str = Cookie(default=None)):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    # Only an admin, or the contractor who uploaded it, may view it
    if user["role"] != "admin":
        conn = get_db_connection()
        owner = conn.execute(
            "SELECT id FROM contractors WHERE user_id = ? AND license_document = ?",
            (user["user_id"], filename),
        ).fetchone()
        conn.close()
        if not owner:
            return HTMLResponse("Not allowed", status_code=403)
    path = os.path.join(LICENCE_DIR, os.path.basename(filename))
    if not os.path.isfile(path):
        return HTMLResponse("File not found", status_code=404)
    return FileResponse(path)


@app.post("/admin/verify/{contractor_id}")
async def admin_verify(
    contractor_id: int,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    conn.execute(
        "UPDATE contractors SET is_verified=1 WHERE id=?", (contractor_id,)
    )
    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin/contractors", status_code=302)


@app.post("/admin/unverify/{contractor_id}")
async def admin_unverify(
    contractor_id: int,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    conn.execute(
        "UPDATE contractors SET is_verified=0 WHERE id=?", (contractor_id,)
    )
    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin/contractors", status_code=302)
# ── Admin licence verification ─────────────────────────────
@app.post("/admin/verify-licence/{contractor_id}")
async def admin_verify_licence(
    contractor_id: int,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()
    conn.execute(
        "UPDATE contractors SET is_license_verified=1 WHERE id=?",
        (contractor_id,)
    )
    conn.commit()
    conn.close()

    # Recalculate trust score
    from app.core.database import update_trust_score
    update_trust_score(contractor_id)

    print(f"✅ Licence verified for contractor {contractor_id}")
    return RedirectResponse(url="/admin/contractors", status_code=302)


@app.post("/admin/revoke-licence/{contractor_id}")
async def admin_revoke_licence(
    contractor_id: int,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()
    conn.execute(
        "UPDATE contractors SET is_license_verified=0 WHERE id=?",
        (contractor_id,)
    )
    conn.commit()
    conn.close()

    from app.core.database import update_trust_score
    update_trust_score(contractor_id)

    return RedirectResponse(url="/admin/contractors", status_code=302)


@app.post("/admin/verify-gst/{contractor_id}")
async def admin_verify_gst(
    contractor_id: int,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()
    conn.execute(
        "UPDATE contractors SET is_gst_verified=1 WHERE id=?",
        (contractor_id,)
    )
    conn.commit()
    conn.close()

    from app.core.database import update_trust_score
    update_trust_score(contractor_id)

    return RedirectResponse(url="/admin/contractors", status_code=302)

@app.post("/admin/revoke-gst/{contractor_id}")
async def admin_revoke_gst(
    contractor_id: int,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()
    conn.execute(
        "UPDATE contractors SET is_gst_verified=0 WHERE id=?",
        (contractor_id,)
    )
    conn.commit()
    conn.close()

    from app.core.database import update_trust_score
    update_trust_score(contractor_id)

    print(f"✅ GST revoked for contractor {contractor_id}")
    return RedirectResponse(url="/admin/contractors", status_code=302)

@app.post("/admin/delete-review/{review_id}")
async def admin_delete_review(
    review_id: int,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    review = conn.execute(
        "SELECT contractor_id FROM reviews WHERE id=?", (review_id,)
    ).fetchone()
    if review:
        conn.execute("DELETE FROM reviews WHERE id=?", (review_id,))
        avg = conn.execute(
            "SELECT AVG(CAST(rating AS REAL)), COUNT(*) FROM reviews WHERE contractor_id=?",
            (review["contractor_id"],),
        ).fetchone()
        conn.execute(
            "UPDATE contractors SET avg_rating=?, review_count=? WHERE id=?",
            (round(avg[0], 1) if avg[0] else 0.0, avg[1], review["contractor_id"]),
        )
    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin/reviews", status_code=302)


@app.post("/admin/delete-user/{user_id}")
async def admin_delete_user(
    user_id: int,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    conn = get_db_connection()
    conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin/users", status_code=302)

# ══════════════════════════════════════════════════════════
# BADGE ROUTES
# ══════════════════════════════════════════════════════════

@app.get("/badges", response_class=HTMLResponse)
async def badges_page(
    request: Request,
    session_token: str = Cookie(default=None)
):
    """Public page showing all badge definitions."""
    user = get_session(session_token)
    conn = get_db_connection()

    # Top badge holders
    top_holders = conn.execute("""
        SELECT c.id, c.business_name, c.specialty,
               COUNT(mb.id) AS badge_count
        FROM contractors c
        JOIN milestone_badges mb ON mb.contractor_id = c.id
        WHERE mb.is_active = 1
        GROUP BY c.id
        ORDER BY badge_count DESC
        LIMIT 5
    """).fetchall()

    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="badges.html",
        context={
            "page_title":    "Milestone Badges — BuildTrust",
            "user":          user,
            "badge_defs":    BADGE_DEFINITIONS,
            "top_holders":   top_holders,
        },
    )


@app.get("/contractors/{contractor_id}/badges", response_class=HTMLResponse)
async def contractor_badges(
    request: Request,
    contractor_id: int,
    session_token: str = Cookie(default=None)
):
    """Show all badges for a specific contractor."""
    user = get_session(session_token)
    conn = get_db_connection()
    contractor = conn.execute(
        "SELECT * FROM contractors WHERE id=?", (contractor_id,)
    ).fetchone()
    if not contractor:
        conn.close()
        return RedirectResponse(url="/contractors", status_code=302)
    badges = conn.execute(
        """SELECT * FROM milestone_badges
           WHERE contractor_id=? AND is_active=1
           ORDER BY awarded_at DESC""",
        (contractor_id,)
    ).fetchall()
    conn.close()
    return templates.TemplateResponse(
        request=request,
        name="contractor_badges.html",
        context={
            "page_title":  f"Badges — {contractor['business_name']}",
            "user":        user,
            "contractor":  contractor,
            "badges":      badges,
        },
    )


@app.post("/admin/check-badges")
async def admin_check_all_badges(
    session_token: str = Cookie(default=None)
):
    """Manually trigger badge check for all contractors."""
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    check_badges_for_all_contractors()
    return RedirectResponse(url="/admin/badges", status_code=302)


@app.post("/admin/check-badges/{contractor_id}")
async def admin_check_contractor_badges(
    contractor_id: int,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    # No open connection here — badges.py opens its own
    check_all_badges_for_contractor(contractor_id)

    return RedirectResponse(
        url=f"/contractors/{contractor_id}",
        status_code=302
    )

@app.get("/admin/badges", response_class=HTMLResponse)
async def admin_badges_page(
    request: Request,
    session_token: str = Cookie(default=None)
):
    """Admin view of all awarded badges."""
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()
    all_badges = conn.execute(
        """SELECT mb.*, c.business_name FROM milestone_badges mb
           JOIN contractors c ON mb.contractor_id = c.id
           WHERE mb.is_active = 1
           ORDER BY mb.awarded_at DESC"""
    ).fetchall()

    badge_counts = conn.execute(
        """SELECT badge_slug, COUNT(*) AS cnt
           FROM milestone_badges WHERE is_active=1
           GROUP BY badge_slug ORDER BY cnt DESC"""
    ).fetchall()

    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="admin_badges.html",
        context={
            "page_title":   "Manage Badges — Admin",
            "user":         user,
            "all_badges":   all_badges,
            "badge_counts": badge_counts,
            "badge_defs":   BADGE_DEFINITIONS,
        },
    )
# ── Delete photo ──────────────────────────────────────────
@app.post("/api/photos/delete/{photo_id}")
async def delete_photo(
    photo_id: int,
    session_token: str = Cookie(default=None)
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()

    # Verify ownership — only the contractor who owns
    # this photo can delete it
    photo = conn.execute("""
        SELECT p.*, c.user_id, c.id AS contractor_id
        FROM project_photos p
        JOIN contractors c ON p.contractor_id = c.id
        WHERE p.id = ?
    """, (photo_id,)).fetchone()

    if not photo:
        conn.close()
        return RedirectResponse(url="/", status_code=302)

    if photo["user_id"] != user["user_id"]:
        conn.close()
        return RedirectResponse(
            url=f"/contractors/{photo['contractor_id']}",
            status_code=302
        )

    contractor_id = photo["contractor_id"]
    filename      = photo["filename"]

    # Soft delete in database
    conn.execute(
        "UPDATE project_photos SET is_deleted = 1 WHERE id = ?",
        (photo_id,)
    )
    conn.commit()
    conn.close()

    # Delete physical file from disk
    filepath = f"static/uploads/{filename}"
    if os.path.exists(filepath):
        os.remove(filepath)
        print(f"✅ Photo deleted: {filename}")

    return RedirectResponse(
        url=f"/contractor/dashboard",
        status_code=302
    )


# ── Search with location + budget ─────────────────────────
@app.get("/search", response_class=HTMLResponse)
async def search_page(
    request: Request,
    q: str = "",
    specialty: str = "",
    location: str = "",
    min_budget: str = "",
    max_budget: str = "",
    safety_level: str = "",
    sort: str = "rating",
    session_token: str = Cookie(default=None)
):
    conn = get_db_connection()
    query  = "SELECT * FROM contractors WHERE 1=1"
    params = []

    # Name search
    if q:
        query += " AND business_name LIKE ?"
        params.append(f"%{q}%")

    # Specialty filter
    if specialty:
        query += " AND specialty = ?"
        params.append(specialty)

    # Location filter
    if location:
        query += " AND location LIKE ?"
        params.append(f"%{location}%")

    # Safety level filter
    if safety_level:
        query += " AND safety_badge_level >= ?"
        params.append(int(safety_level))

    # Budget filters (stored in cents)
    if min_budget:
        try:
            min_cents = int(float(min_budget) * 100)
            query += " AND (max_project_budget_cents IS NULL OR max_project_budget_cents >= ?)"
            params.append(min_cents)
        except ValueError:
            pass

    if max_budget:
        try:
            max_cents = int(float(max_budget) * 100)
            query += " AND (min_project_budget_cents IS NULL OR min_project_budget_cents <= ?)"
            params.append(max_cents)
        except ValueError:
            pass

    # Sorting
    order_map = {
        "rating":     "avg_rating DESC",
        "experience": "years_experience DESC",
        "safety":     "safety_badge_level DESC",
        "reviews":    "review_count DESC",
        "name":       "business_name ASC",
    }
    query += f" ORDER BY {order_map.get(sort, 'avg_rating DESC')}"

    contractors = conn.execute(query, params).fetchall()

    # Get distinct locations for filter dropdown
    locations = conn.execute(
        "SELECT DISTINCT location FROM contractors WHERE location IS NOT NULL AND location != '' ORDER BY location"
    ).fetchall()

    conn.close()
    user = get_session(session_token)

    return templates.TemplateResponse(
        request=request,
        name="search.html",
        context={
            "page_title":    "Search Contractors — BuildTrust",
            "user":          user,
            "contractors":   contractors,
            "total":         len(contractors),
            "q":             q,
            "specialty":     specialty,
            "location":      location,
            "min_budget":    min_budget,
            "max_budget":    max_budget,
            "safety_level":  safety_level,
            "sort":          sort,
            "locations":     locations,
        },
    )
# ══════════════════════════════════════════════════════════
# PROJECT TRACKER
# ══════════════════════════════════════════════════════════

@app.get("/contractor/projects", response_class=HTMLResponse)
async def contractor_projects_page(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    if user["role"] != "contractor":
        return RedirectResponse(url="/client/dashboard", status_code=302)

    conn = get_db_connection()
    profile = conn.execute(
        "SELECT * FROM contractors WHERE user_id=?",
        (user["user_id"],)
    ).fetchone()

    if not profile:
        conn.close()
        return RedirectResponse(url="/contractor-register", status_code=302)

    # Get projects with their photos
    projects_raw = conn.execute(
        """SELECT * FROM projects
           WHERE contractor_id=?
           ORDER BY end_date DESC, created_at DESC""",
        (profile["id"],)
    ).fetchall()

    # Attach photos to each project
    projects = []
    for p in projects_raw:
        photos = conn.execute(
            """SELECT * FROM project_photos
               WHERE project_id=? AND is_deleted=0
               ORDER BY uploaded_at""",
            (p["id"],)
        ).fetchall()

        project_dict = dict(p)
        project_dict["photos"]      = photos
        project_dict["photo_count"] = len(photos)
        projects.append(project_dict)

    total_projects    = len(projects)
    completed_count   = sum(1 for p in projects if p["status"] == "completed")
    in_progress_count = sum(1 for p in projects if p["status"] == "in_progress")
    total_value       = sum(
        p["project_value_cents"] for p in projects
        if p["project_value_cents"] and p["status"] == "completed"
    )

    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="contractor_projects.html",
        context={
            "page_title":          "My Projects — BuildTrust",
            "user":                user,
            "profile":             profile,
            "projects":            projects,
            "total_projects":      total_projects,
            "completed_count":     completed_count,
            "in_progress_count":   in_progress_count,
            "total_value":         total_value,
        },
    )

@app.post("/api/projects/add")
async def add_project(
    request: Request,
    project_title: str = Form(...),
    project_type: str = Form(...),
    location: str = Form(default=""),
    client_name: str = Form(default=""),
    project_value: str = Form(default="0"),
    start_date: str = Form(default=""),
    end_date: str = Form(default=""),
    status: str = Form(default="completed"),
    description: str = Form(default=""),
    photos: List[UploadFile] = File(default=[]),
    session_token: str = Cookie(default=None),
):
    user = get_session(session_token)
    if not user or user["role"] != "contractor":
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()
    profile = conn.execute(
        "SELECT id FROM contractors WHERE user_id=?",
        (user["user_id"],)
    ).fetchone()

    if not profile:
        conn.close()
        return RedirectResponse(url="/contractor-register", status_code=302)

    try:
        value_cents = int(float(project_value) * 100)
    except (ValueError, TypeError):
        value_cents = 0

    cursor = conn.cursor()

    # Insert project
    cursor.execute("""
        INSERT INTO projects
        (contractor_id, project_title, project_type, location,
         client_name, project_value_cents, start_date, end_date,
         status, description)
        VALUES (?,?,?,?,?,?,?,?,?,?)
    """, (
        profile["id"], project_title, project_type,
        location, client_name, value_cents,
        start_date or None, end_date or None,
        status, description
    ))

    project_id = cursor.lastrowid

    # Upload photos linked to this project
    os.makedirs("static/uploads", exist_ok=True)
    valid_photos = [
        p for p in photos
        if p.filename and
        p.content_type in ["image/jpeg", "image/png", "image/webp"]
    ]

    for photo in valid_photos[:10]:
        ext = IMAGE_EXTENSIONS[photo.content_type]
        filename = f"{uuid.uuid4()}.{ext}"
        filepath = f"static/uploads/{filename}"
        with open(filepath, "wb") as f:
            shutil.copyfileobj(photo.file, f)

        # Link photo to both contractor AND project
        cursor.execute("""
            INSERT INTO project_photos
            (contractor_id, project_id, filename, caption)
            VALUES (?,?,?,?)
        """, (profile["id"], project_id, filename, project_title))

    conn.commit()
    conn.close()

    return RedirectResponse(url="/contractor/projects", status_code=302)

@app.post("/api/projects/delete/{project_id}")
async def delete_project(
    project_id: int,
    session_token: str = Cookie(default=None)
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()

    # Verify ownership
    project = conn.execute(
        """SELECT p.* FROM projects p
           JOIN contractors c ON p.contractor_id = c.id
           WHERE p.id = ? AND c.user_id = ?""",
        (project_id, user["user_id"])
    ).fetchone()

    if project:
        conn.execute(
            "DELETE FROM projects WHERE id = ?", (project_id,)
        )
        conn.commit()

    conn.close()
    return RedirectResponse(url="/contractor/projects", status_code=302)


@app.get("/contractors/{contractor_id}/projects",
         response_class=HTMLResponse)
async def public_contractor_projects(
    request: Request,
    contractor_id: int,
    session_token: str = Cookie(default=None)
):
    user = get_session(session_token)
    conn = get_db_connection()

    contractor = conn.execute(
        "SELECT * FROM contractors WHERE id=?",
        (contractor_id,)
    ).fetchone()

    if not contractor:
        conn.close()
        return RedirectResponse(url="/contractors", status_code=302)

    projects_raw = conn.execute(
        """SELECT * FROM projects
           WHERE contractor_id=? AND status='completed'
           ORDER BY end_date DESC""",
        (contractor_id,)
    ).fetchall()

    # Attach photos to each project
    projects = []
    for p in projects_raw:
        photos = conn.execute(
            """SELECT * FROM project_photos
               WHERE project_id=? AND is_deleted=0
               ORDER BY uploaded_at""",
            (p["id"],)
        ).fetchall()
        project_dict          = dict(p)
        project_dict["photos"]= photos
        projects.append(project_dict)

    total_value = sum(
        p["project_value_cents"] for p in projects
        if p["project_value_cents"]
    )

    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="public_projects.html",
        context={
            "page_title":  f"Projects — {contractor['business_name']}",
            "user":        user,
            "contractor":  contractor,
            "projects":    projects,
            "total_value": total_value,
        },
    )
# ══════════════════════════════════════════════════════════
# TRUST SCORE
# ══════════════════════════════════════════════════════════

# ── Trust Score API ───────────────────────────────────────
@app.get("/api/trust-score/{contractor_id}")
async def get_trust_score(contractor_id: int):
    """Returns live trust score for a contractor."""
    from app.core.database import calculate_trust_score, update_trust_score

    # Recalculate and update
    update_trust_score(contractor_id)

    conn = get_db_connection()
    contractor = conn.execute(
        """SELECT business_name, trust_score,
                  is_verified, is_license_verified,
                  is_gst_verified, avg_rating,
                  review_count, years_experience,
                  complaint_count, safety_badge_level
           FROM contractors WHERE id=?""",
        (contractor_id,)
    ).fetchone()
    conn.close()

    if not contractor:
        return {"error": "Contractor not found"}

    score = contractor["trust_score"] or 0

    # Score breakdown
    breakdown = []

    if contractor["is_license_verified"]:
        breakdown.append({"label": "Licence Verified",  "pts": 30, "status": True})
    else:
        breakdown.append({"label": "Licence Verified",  "pts": 0,  "status": False})

    if contractor["is_gst_verified"]:
        breakdown.append({"label": "GST Verified",      "pts": 20, "status": True})
    else:
        breakdown.append({"label": "GST Verified",      "pts": 0,  "status": False})

    if contractor["review_count"] >= 10 and float(contractor["avg_rating"] or 0) >= 4.5:
        breakdown.append({"label": "Review Score",      "pts": 25, "status": True})
    elif contractor["review_count"] >= 5:
        breakdown.append({"label": "Review Score",      "pts": 18, "status": True})
    else:
        breakdown.append({"label": "Review Score",      "pts": 10, "status": False})

    exp = contractor["years_experience"] or 0
    exp_pts = 15 if exp >= 15 else 12 if exp >= 10 else 8 if exp >= 5 else 4
    breakdown.append({"label": "Experience",            "pts": exp_pts, "status": True})

    if (contractor["complaint_count"] or 0) == 0:
        breakdown.append({"label": "No Complaints",     "pts": 10, "status": True})
    else:
        breakdown.append({"label": "No Complaints",     "pts": 0,  "status": False})

    return {
        "contractor_id":   contractor_id,
        "business_name":   contractor["business_name"],
        "trust_score":     score,
        "trust_level":     (
            "Highly Trusted" if score >= 80 else
            "Trusted"        if score >= 60 else
            "Moderate"       if score >= 40 else
            "Low Trust"
        ),
        "breakdown":       breakdown,
        "max_score":       100,
    }
# ══════════════════════════════════════════════════════════
# COMPLAINTS
# ══════════════════════════════════════════════════════════





@app.post("/admin/complaints/resolve/{complaint_id}")
async def resolve_complaint(
    complaint_id: int,
    admin_notes: str = Form(default=""),
    session_token: str = Cookie(default=None),
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()
    comp = conn.execute(
        "SELECT * FROM complaints WHERE id = ?", (complaint_id,)
    ).fetchone()

    if comp:
        conn.execute(
            """UPDATE complaints
               SET status = 'resolved', admin_notes = ?,
                   resolved_at = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (admin_notes, complaint_id)
        )
        conn.commit()
        # Recalculate trust score
        update_trust_score(comp["contractor_id"])

    conn.close()
    return RedirectResponse(url="/admin/complaints", status_code=302)


# ══════════════════════════════════════════════════════════
# CONTRACTOR COMPARISON
# ══════════════════════════════════════════════════════════

@app.get("/compare", response_class=HTMLResponse)
async def compare_page(
    request: Request,
    ids: str = "",
    session_token: str = Cookie(default=None)
):
    user = get_session(session_token)
    contractors = []

    if ids:
        id_list = [i.strip() for i in ids.split(",") if i.strip().isdigit()][:3]
        conn = get_db_connection()
        for cid in id_list:
            c = conn.execute(
                "SELECT * FROM contractors WHERE id = ?", (cid,)
            ).fetchone()
            if c:
                contractors.append(c)
        conn.close()

    return templates.TemplateResponse(
        request=request,
        name="compare.html",
        context={
            "page_title":   "Compare Contractors — BuildTrust",
            "user":         user,
            "contractors":  contractors,
            "ids":          ids,
        },
    )
# ══════════════════════════════════════════════════════════
# COMPLAINT ROUTES
# ══════════════════════════════════════════════════════════

@app.get("/complaints", response_class=HTMLResponse)
async def complaints_page(
    request: Request,
    session_token: str = Cookie(default=None)
):
    """Client views and submits their own complaints."""
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()

    # Get all contractors for dropdown
    all_contractors = conn.execute(
        "SELECT id, business_name FROM contractors ORDER BY business_name"
    ).fetchall()

    # Get this user's complaints
    complaints = conn.execute("""
        SELECT comp.*, c.business_name
        FROM complaints comp
        JOIN contractors c ON comp.contractor_id = c.id
        WHERE comp.user_id = ?
        ORDER BY comp.created_at DESC
    """, (user["user_id"],)).fetchall()

    pending_count      = sum(1 for c in complaints if c["status"] == "pending")
    investigating_count= sum(1 for c in complaints if c["status"] == "investigating")
    resolved_count     = sum(1 for c in complaints if c["status"] == "resolved")

    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="complaints.html",
        context={
            "page_title":           "My Complaints — BuildTrust",
            "user":                 user,
            "complaints":           complaints,
            "all_contractors":      all_contractors,
            "pending_count":        pending_count,
            "investigating_count":  investigating_count,
            "resolved_count":       resolved_count,
        },
    )


@app.post("/api/complaints/submit")
async def submit_complaint(
    request: Request,
    contractor_id: int = Form(...),
    subject: str = Form(...),
    description: str = Form(...),
    severity: str = Form(default="medium"),
    session_token: str = Cookie(default=None),
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    # Only owners can submit complaints
    if user["role"] == "admin":
        return RedirectResponse(url="/complaints", status_code=302)

    conn = get_db_connection()

    # Prevent contractors from complaining about themselves
    own = conn.execute(
        "SELECT id FROM contractors WHERE id=? AND user_id=?",
        (contractor_id, user["user_id"])
    ).fetchone()

    if own:
        conn.close()
        return RedirectResponse(url="/complaints", status_code=302)

    conn.execute("""
        INSERT INTO complaints
        (contractor_id, user_id, subject, description, severity, status)
        VALUES (?,?,?,?,?,'pending')
    """, (
        contractor_id, user["user_id"],
        subject, description, severity
    ))
    conn.commit()
    conn.close()

    print(f"📋 New complaint submitted by user {user['user_id']}")
    return RedirectResponse(url="/complaints", status_code=302)


# ── Admin complaint management ────────────────────────────
@app.get("/admin/complaints", response_class=HTMLResponse)
async def admin_complaints_page(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()

    complaints = conn.execute("""
        SELECT
            comp.*,
            c.business_name,
            u.full_name AS client_name,
            u.username  AS client_username
        FROM complaints comp
        JOIN contractors c ON comp.contractor_id = c.id
        JOIN users u ON comp.user_id = u.id
        ORDER BY comp.created_at DESC
    """).fetchall()

    total_pending       = sum(1 for c in complaints if c["status"] == "pending")
    total_investigating = sum(1 for c in complaints if c["status"] == "investigating")
    total_resolved      = sum(1 for c in complaints if c["status"] == "resolved")
    total_high          = sum(1 for c in complaints if c["severity"] == "high")

    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="admin_complaints.html",
        context={
            "page_title":           "Manage Complaints — Admin",
            "user":                 user,
            "complaints":           complaints,
            "total_pending":        total_pending,
            "total_investigating":  total_investigating,
            "total_resolved":       total_resolved,
            "total_high":           total_high,
        },
    )


@app.post("/admin/complaints/respond/{complaint_id}")
async def admin_respond_complaint(
    complaint_id: int,
    admin_response: str = Form(...),
    new_status: str = Form(...),
    session_token: str = Cookie(default=None),
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()

    resolved_at = None
    contractor_id = None

    if new_status == "resolved":
        resolved_at = datetime.now().isoformat()

        complaint = conn.execute(
            "SELECT contractor_id FROM complaints WHERE id=?",
            (complaint_id,)
        ).fetchone()

        if complaint:
            contractor_id = complaint["contractor_id"]
            conn.execute(
                """UPDATE contractors
                   SET complaint_count = complaint_count + 1
                   WHERE id=?""",
                (contractor_id,)
            )

    conn.execute("""
        UPDATE complaints
        SET admin_response = ?,
            status         = ?,
            resolved_at    = ?
        WHERE id = ?
    """, (admin_response, new_status, resolved_at, complaint_id))

    conn.commit()
    conn.close()  # ← MUST close before calling update_trust_score

    # Now safe to open a new connection
    if contractor_id:
        from app.core.database import update_trust_score
        update_trust_score(contractor_id)

    print(f"✅ Admin responded to complaint #{complaint_id} — status: {new_status}")
    return RedirectResponse(url="/admin/complaints", status_code=302)

@app.post("/admin/complaints/delete/{complaint_id}")
async def admin_delete_complaint(
    complaint_id: int,
    session_token: str = Cookie(default=None)
):
    user = require_admin_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)

    conn = get_db_connection()
    conn.execute("DELETE FROM complaints WHERE id=?", (complaint_id,))
    conn.commit()
    conn.close()

    return RedirectResponse(url="/admin/complaints", status_code=302)
# ── Contractor Edit Profile ───────────────────────────────
@app.get("/contractor/edit-profile", response_class=HTMLResponse)
async def contractor_edit_profile_page(
    request: Request,
    session_token: str = Cookie(default=None)
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    if user["role"] != "contractor":
        return RedirectResponse(url="/client/dashboard", status_code=302)

    conn = get_db_connection()
    profile = conn.execute(
        "SELECT * FROM contractors WHERE user_id=?",
        (user["user_id"],)
    ).fetchone()
    conn.close()

    if not profile:
        return RedirectResponse(
            url="/contractor-register", status_code=302
        )

    return templates.TemplateResponse(
        request=request,
        name="contractor_edit_profile.html",
        context={
            "page_title": "Edit Profile — BuildTrust",
            "user":       user,
            "profile":    profile,
        },
    )


@app.post("/api/contractor/update-profile")
async def handle_update_profile(
    request: Request,
    business_name: str = Form(...),
    specialty: str = Form(...),
    years_experience: int = Form(...),
    bio: str = Form(default=""),
    phone: str = Form(default=""),
    location: str = Form(default=""),
    city: str = Form(default=""),
    state: str = Form(default=""),
    website: str = Form(default=""),
    license_number: str = Form(default=""),
    license_class: str = Form(default=""),
    license_authority: str = Form(default=""),
    license_expiry: str = Form(default=""),
    gst_number: str = Form(default=""),
    pan_number: str = Form(default=""),
    safety_badge_level: int = Form(default=0),

    min_budget_lakhs: float = Form(default=0),
    max_budget_lakhs: float = Form(default=0),
    session_token: str = Cookie(default=None),
):
    user = get_session(session_token)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    if user["role"] != "contractor":
        return RedirectResponse(url="/client/dashboard", status_code=302)

    conn = get_db_connection()
    profile = conn.execute(
        "SELECT * FROM contractors WHERE user_id=?",
        (user["user_id"],)
    ).fetchone()

    if not profile:
        conn.close()
        return RedirectResponse(
            url="/contractor-register", status_code=302
        )

    # Convert budget to cents
    min_cents = int(min_budget_lakhs * 100000 * 100)
    max_cents = int(max_budget_lakhs * 100000 * 100)

    conn.execute("""
        UPDATE contractors SET
            business_name             = ?,
            specialty                 = ?,
            years_experience          = ?,
            bio                       = ?,
            phone                     = ?,
            location                  = ?,
            city                      = ?,
            state                     = ?,
            website                   = ?,
            license_number            = ?,
            license_class             = ?,
            license_authority         = ?,
            license_expiry            = ?,
            gst_number                = ?,
            pan_number                = ?,
            safety_badge_level        = ?,
           
            min_project_budget_cents  = ?,
            max_project_budget_cents  = ?,
            is_license_verified       = 0,
            is_gst_verified           = 0
        WHERE user_id = ?
    """, (
        business_name, specialty, years_experience,
        bio, phone, location, city, state, website,
        license_number, license_class, license_authority,
        license_expiry or None, gst_number, pan_number,
        safety_badge_level,
        min_cents, max_cents,
        user["user_id"]
    ))

    conn.commit()
    conn.close()

    # Recalculate trust score after update
    from app.core.database import update_trust_score
    update_trust_score(profile["id"])

    print(f"✅ Profile updated for contractor {profile['id']}")
    return RedirectResponse(
        url=f"/contractors/{profile['id']}?updated=1",
        status_code=302
    )
# ══════════════════════════════════════════════════════════
# HEALTH CHECK
# ══════════════════════════════════════════════════════════

@app.get("/health")
async def health():
    return {"status": "ok", "app": "BuildTrust", "version": "1.0.0"}


# ══════════════════════════════════════════════════════════
# ENTRY POINT
# ══════════════════════════════════════════════════════════

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=os.getenv("DEBUG", "false").lower() == "true")