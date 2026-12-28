"""
app/core/database.py
────────────────────
Database setup, schema, and seeding for BuildTrust India.
"""

import sqlite3
import os

DB_PATH = "buildtrust.db"


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def create_tables():
    conn = get_db_connection()
    cursor = conn.cursor()

    # ── Users ──────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name           TEXT NOT NULL,
            username            TEXT UNIQUE NOT NULL,
            email               TEXT,
            password            TEXT NOT NULL,
            role                TEXT DEFAULT 'owner',
            reset_token         TEXT,
            reset_token_expiry  TEXT,
            created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # ── Contractors ────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS contractors (
            id                        INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id                   INTEGER UNIQUE,
            business_name             TEXT NOT NULL,
            owner_name                TEXT,
            specialty                 TEXT,
            category                  TEXT DEFAULT 'Class B',
            years_experience          INTEGER DEFAULT 0,
            employees                 INTEGER DEFAULT 0,
            safety_badge_level        INTEGER DEFAULT 0,
            avg_rating                REAL DEFAULT 0.0,
            review_count              INTEGER DEFAULT 0,
            license_number            TEXT,
            license_class             TEXT,
            license_authority         TEXT,
            license_expiry            TEXT,
            license_document          TEXT,
            gst_number                TEXT,
            pan_number                TEXT,
            bio                       TEXT,
            phone                     TEXT,
            website                   TEXT,
            city                      TEXT,
            state                     TEXT,
            location                  TEXT,
            trust_score               INTEGER DEFAULT 0,
            is_verified               INTEGER DEFAULT 0,
            is_license_verified       INTEGER DEFAULT 0,
            is_gst_verified           INTEGER DEFAULT 0,
            complaint_count           INTEGER DEFAULT 0,
            completed_projects_count  INTEGER DEFAULT 0,
            min_project_budget_cents  INTEGER DEFAULT 0,
            max_project_budget_cents  INTEGER DEFAULT 0,
            created_at                TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # ── Reviews ────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reviews (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            contractor_id   INTEGER NOT NULL,
            user_id         INTEGER NOT NULL,
            rating          INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
            review_text     TEXT NOT NULL,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (contractor_id) REFERENCES contractors(id),
            FOREIGN KEY (user_id)       REFERENCES users(id)
        )
    """)

    # ── Messages ───────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            contractor_id   INTEGER NOT NULL,
            sender_user_id  INTEGER NOT NULL,
            subject         TEXT NOT NULL,
            message         TEXT NOT NULL,
            is_read         INTEGER DEFAULT 0,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (contractor_id)   REFERENCES contractors(id),
            FOREIGN KEY (sender_user_id)  REFERENCES users(id)
        )
    """)

    # ── Project Photos ─────────────────────────────────────
    cursor.execute("""
            CREATE TABLE IF NOT EXISTS project_photos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contractor_id INTEGER NOT NULL,
                project_id INTEGER,
                filename TEXT NOT NULL,
                caption TEXT,
                is_deleted INTEGER DEFAULT 0,
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (contractor_id) REFERENCES contractors(id),
                FOREIGN KEY (project_id) REFERENCES projects(id)
            )
        """)

    # ── Milestone Badges ───────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS milestone_badges (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            contractor_id   INTEGER NOT NULL,
            badge_slug      TEXT NOT NULL,
            badge_name      TEXT NOT NULL,
            badge_desc      TEXT,
            badge_icon      TEXT DEFAULT '🏅',
            awarded_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at      TIMESTAMP,
            is_active       INTEGER DEFAULT 1,
            data_snapshot   TEXT DEFAULT '{}',
            UNIQUE(contractor_id, badge_slug),
            FOREIGN KEY (contractor_id) REFERENCES contractors(id)
        )
    """)

    # ── Badge Check Log ────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS badge_check_log (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            contractor_id   INTEGER NOT NULL,
            badge_slug      TEXT NOT NULL,
            checked_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            result          TEXT,
            FOREIGN KEY (contractor_id) REFERENCES contractors(id)
        )
    """)

    # ── Projects ───────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            id                    INTEGER PRIMARY KEY AUTOINCREMENT,
            contractor_id         INTEGER NOT NULL,
            project_title         TEXT NOT NULL,
            project_type          TEXT NOT NULL,
            location              TEXT,
            client_name           TEXT,
            project_value_cents   INTEGER DEFAULT 0,
            start_date            TEXT,
            end_date              TEXT,
            status                TEXT DEFAULT 'completed',
            description           TEXT,
            created_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (contractor_id) REFERENCES contractors(id)
        )
    """)

    # ── Complaints ─────────────────────────────────────────
    cursor.execute("""
            CREATE TABLE IF NOT EXISTS complaints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contractor_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                description TEXT NOT NULL,
                severity TEXT DEFAULT 'medium',
                status TEXT DEFAULT 'pending',
                admin_response TEXT,
                resolved_at TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (contractor_id) REFERENCES contractors(id),
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

    # ── Reports ────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            reported_by     INTEGER NOT NULL,
            contractor_id   INTEGER,
            review_id       INTEGER,
            reason          TEXT NOT NULL,
            status          TEXT DEFAULT 'pending',
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (reported_by) REFERENCES users(id)
        )
    """)

    conn.commit()
    conn.close()
    print("✅ Tables created successfully")


# ── Trust Score Calculator ─────────────────────────────────
def calculate_trust_score(contractor_id: int) -> int:
    conn = get_db_connection()
    try:
        c = conn.execute(
            "SELECT * FROM contractors WHERE id=?",
            (contractor_id,)
        ).fetchone()
    finally:
        conn.close()

    if not c:
        return 0

    score = 0

    if c["is_license_verified"]:
        score += 30
    elif c["is_verified"]:
        score += 15

    if c["is_gst_verified"]:
        score += 20
    elif c["gst_number"]:
        score += 10

    if c["review_count"] >= 10 and float(c["avg_rating"] or 0) >= 4.5:
        score += 25
    elif c["review_count"] >= 5 and float(c["avg_rating"] or 0) >= 4.0:
        score += 18
    elif c["review_count"] >= 1:
        score += 10

    exp = c["years_experience"] or 0
    if exp >= 15:   score += 15
    elif exp >= 10: score += 12
    elif exp >= 5:  score += 8
    else:           score += 4

    if (c["complaint_count"] or 0) == 0:  score += 10
    elif (c["complaint_count"] or 0) <= 1: score += 5

    return min(score, 100)

def update_trust_score(contractor_id: int):
    score = calculate_trust_score(contractor_id)
    conn = get_db_connection()
    try:
        conn.execute(
            "UPDATE contractors SET trust_score=? WHERE id=?",
            (score, contractor_id)
        )
        conn.commit()
    finally:
        conn.close()

# ── Sample Data ────────────────────────────────────────────
def seed_sample_data():
    conn = get_db_connection()
    cursor = conn.cursor()

    existing = cursor.execute(
        "SELECT COUNT(*) FROM contractors"
    ).fetchone()[0]

    if existing > 0:
        print("✅ Contractors already exist, skipping seed")
        conn.close()
        return

    from passlib.context import CryptContext
    pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
    hashed_pw = pwd.hash("contractor123")

    contractors_data = [
        {
            "username":          "shree_builders",
            "full_name":         "Rajesh Kumar",
            "email":             "rajesh@shreebuilders.in",
            "business_name":     "Shree Builders & Developers",
            "owner_name":        "Rajesh Kumar",
            "specialty":         "Residential",
            "category":          "Class I",
            "city":              "Bengaluru",
            "state":             "Karnataka",
            "location":          "Bengaluru, Karnataka",
            "phone":             "+91 9876543210",
            "gst_number":        "29ABCDE1234F1Z5",
            "license_number":    "KA-PWD-CL-I-2021-001245",
            "license_class":     "Class I",
            "license_authority": "Karnataka PWD",
            "license_expiry":    "2026-12-31",
            "years_experience":  12,
            "employee_count":    45,
            "avg_rating":        4.6,
            "review_count":      23,
            "safety_badge_level":3,
            "completed_projects":38,
            "ongoing_projects":  2,
            "trust_score":       82,
            "is_verified":       1,
            "is_gst_verified":   1,
            "is_license_verified":1,
            "min_budget_lakhs":  10,
            "max_budget_lakhs":  200,
            "bio": "Shree Builders & Developers is a trusted residential construction company based in Bengaluru with over 12 years of experience. We specialise in villas, luxury apartments, and gated communities across Bengaluru and surrounding districts. Our team of 45 skilled professionals ensures quality workmanship, timely delivery, and transparent pricing. We have successfully completed 38 projects ranging from individual homes to large residential complexes.",
        },
        {
            "username":          "urban_infra",
            "full_name":         "Amit Sharma",
            "email":             "info@urbaninfra.in",
            "business_name":     "Urban Infra Projects",
            "owner_name":        "Amit Sharma",
            "specialty":         "Commercial",
            "category":          "Class A",
            "city":              "Mumbai",
            "state":             "Maharashtra",
            "location":          "Mumbai, Maharashtra",
            "phone":             "+91 9876543211",
            "gst_number":        "27ABCDE2345G1Z2",
            "license_number":    "MH-PWD-A-2018-004578",
            "license_class":     "Class A",
            "license_authority": "Maharashtra PWD",
            "license_expiry":    "2027-06-30",
            "years_experience":  18,
            "employee_count":    120,
            "avg_rating":        4.5,
            "review_count":      41,
            "safety_badge_level":4,
            "completed_projects":62,
            "ongoing_projects":  4,
            "trust_score":       88,
            "is_verified":       1,
            "is_gst_verified":   1,
            "is_license_verified":1,
            "min_budget_lakhs":  50,
            "max_budget_lakhs":  1000,
            "bio": "Urban Infra Projects is one of Mumbai's leading commercial construction firms with 18 years of industry experience. We specialise in office complexes, IT parks, retail spaces, and business parks. With a team of 120 professionals including architects, civil engineers, and project managers, we deliver high-quality commercial spaces on time and within budget. Our portfolio includes over 62 completed projects worth more than ₹500 crores across Maharashtra.",
        },
        {
            "username":          "coastal_engg",
            "full_name":         "Naveen Shetty",
            "email":             "office@coastalengg.in",
            "business_name":     "Coastal Engineering Works",
            "owner_name":        "Naveen Shetty",
            "specialty":         "Infrastructure",
            "category":          "Class AA",
            "city":              "Mangaluru",
            "state":             "Karnataka",
            "location":          "Mangaluru, Karnataka",
            "phone":             "+91 9876543213",
            "gst_number":        "29ABCDE4567J1Z4",
            "license_number":    "KA-PWD-AA-2017-000987",
            "license_class":     "Class AA",
            "license_authority": "Karnataka PWD",
            "license_expiry":    "2026-03-31",
            "years_experience":  15,
            "employee_count":    90,
            "avg_rating":        4.7,
            "review_count":      31,
            "safety_badge_level":4,
            "completed_projects":44,
            "ongoing_projects":  2,
            "trust_score":       91,
            "is_verified":       1,
            "is_gst_verified":   1,
            "is_license_verified":1,
            "min_budget_lakhs":  100,
            "max_budget_lakhs":  2000,
            "bio": "Coastal Engineering Works is Karnataka's premier Class AA certified infrastructure contractor based in Mangaluru. With 15 years of experience and a team of 90 engineers and skilled workers, we specialise in roads, bridges, port infrastructure, and coastal engineering projects. We have executed major projects for NHAI, Karnataka PWD, and Mangaluru Port Trust. Our commitment to safety, quality, and environmental responsibility sets us apart in the industry.",
        },
        {
            "username":          "metro_build",
            "full_name":         "Arjun Singh",
            "email":             "info@metrobuild.in",
            "business_name":     "Metro Build Solutions",
            "owner_name":        "Arjun Singh",
            "specialty":         "Infrastructure",
            "category":          "Class AA",
            "city":              "Delhi",
            "state":             "Delhi",
            "location":          "New Delhi, Delhi",
            "phone":             "+91 9876543215",
            "gst_number":        "07ABCDE6789L1Z8",
            "license_number":    "DL-CPWD-2020-001456",
            "license_class":     "Class AA",
            "license_authority": "CPWD Delhi",
            "license_expiry":    "2027-03-31",
            "years_experience":  20,
            "employee_count":    250,
            "avg_rating":        4.8,
            "review_count":      57,
            "safety_badge_level":5,
            "completed_projects":78,
            "ongoing_projects":  5,
            "trust_score":       95,
            "is_verified":       1,
            "is_gst_verified":   1,
            "is_license_verified":1,
            "min_budget_lakhs":  500,
            "max_budget_lakhs":  10000,
            "bio": "Metro Build Solutions is Delhi's most trusted Class AA infrastructure contractor with 20 years of experience and a workforce of 250 professionals. We are CPWD registered and have executed landmark projects including metro station construction, government complex development, hospital buildings, and large-scale infrastructure works. Our strict adherence to quality standards, safety protocols, and environmental regulations has earned us consistent 5-star ratings from government clients.",
        },
        {
            "username":          "prime_const",
            "full_name":         "Vikram Patel",
            "email":             "prime@pcg.in",
            "business_name":     "Prime Construction Group",
            "owner_name":        "Vikram Patel",
            "specialty":         "Industrial",
            "category":          "Class A",
            "city":              "Ahmedabad",
            "state":             "Gujarat",
            "location":          "Ahmedabad, Gujarat",
            "phone":             "+91 9876543217",
            "gst_number":        "24ABCDE8901N1Z3",
            "license_number":    "GJ-RNB-2019-002845",
            "license_class":     "Class A",
            "license_authority": "Gujarat Roads and Buildings",
            "license_expiry":    "2026-09-30",
            "years_experience":  16,
            "employee_count":    110,
            "avg_rating":        4.6,
            "review_count":      29,
            "safety_badge_level":4,
            "completed_projects":51,
            "ongoing_projects":  3,
            "trust_score":       86,
            "is_verified":       1,
            "is_gst_verified":   1,
            "is_license_verified":1,
            "min_budget_lakhs":  75,
            "max_budget_lakhs":  1500,
            "bio": "Prime Construction Group is one of Gujarat's leading industrial construction companies with 16 years of experience. We specialise in factories, warehouses, manufacturing plants, and logistics hubs across Gujarat and Rajasthan. Our team of 110 professionals includes structural engineers, MEP specialists, and project managers. We have built over 51 industrial facilities for leading companies including Tata Group, Reliance Industries, and ISRO sub-contractors.",
        },
        {
            "username":          "southern_infra",
            "full_name":         "Harish Nair",
            "email":             "sales@southerninfra.in",
            "business_name":     "Southern Infra Developers",
            "owner_name":        "Harish Nair",
            "specialty":         "Commercial",
            "category":          "Class B",
            "city":              "Kochi",
            "state":             "Kerala",
            "location":          "Kochi, Kerala",
            "phone":             "+91 9876543218",
            "gst_number":        "32ABCDE9012P1Z6",
            "license_number":    "KL-PWD-B-2018-001963",
            "license_class":     "Class B",
            "license_authority": "Kerala PWD",
            "license_expiry":    "2026-06-30",
            "years_experience":  14,
            "employee_count":    75,
            "avg_rating":        4.4,
            "review_count":      22,
            "safety_badge_level":3,
            "completed_projects":36,
            "ongoing_projects":  2,
            "trust_score":       80,
            "is_verified":       1,
            "is_gst_verified":   1,
            "is_license_verified":1,
            "min_budget_lakhs":  30,
            "max_budget_lakhs":  500,
            "bio": "Southern Infra Developers is a Kochi-based commercial construction company with 14 years of expertise in building commercial complexes, IT parks, hospitals, and mixed-use developments across Kerala. Our 75-member team delivers projects with precision and care. We are known for our transparent project management, quality construction materials, and strong client relationships. We have completed projects for leading clients in Kochi, Thrissur, and Thiruvananthapuram.",
        },
        {
            "username":          "futurebuild",
            "full_name":         "Kiran Desai",
            "email":             "hello@futurebuild.in",
            "business_name":     "FutureBuild Contractors",
            "owner_name":        "Kiran Desai",
            "specialty":         "Commercial",
            "category":          "Class A",
            "city":              "Chennai",
            "state":             "Tamil Nadu",
            "location":          "Chennai, Tamil Nadu",
            "phone":             "+91 9876543219",
            "gst_number":        "33ABCDE0123Q1Z5",
            "license_number":    "TN-PWD-A-2020-004217",
            "license_class":     "Class A",
            "license_authority": "Tamil Nadu PWD",
            "license_expiry":    "2027-01-31",
            "years_experience":  11,
            "employee_count":    55,
            "avg_rating":        4.5,
            "review_count":      19,
            "safety_badge_level":3,
            "completed_projects":32,
            "ongoing_projects":  3,
            "trust_score":       83,
            "is_verified":       1,
            "is_gst_verified":   1,
            "is_license_verified":1,
            "min_budget_lakhs":  50,
            "max_budget_lakhs":  800,
            "bio": "FutureBuild Contractors is Chennai's leading smart building specialist with 11 years of experience in constructing LEED-certified offices, green buildings, and technology-integrated commercial spaces. Our team of 55 professionals includes LEED-accredited designers and smart building engineers. We believe construction should be sustainable, energy-efficient, and future-ready. Our completed projects on OMR and ECR corridors have earned recognition for innovative design and environmental responsibility.",
        },
        {
            "username":          "green_valley",
            "full_name":         "Suresh Reddy",
            "email":             "contact@gvc.in",
            "business_name":     "Green Valley Constructions",
            "owner_name":        "Suresh Reddy",
            "specialty":         "Residential",
            "category":          "Class B",
            "city":              "Hyderabad",
            "state":             "Telangana",
            "location":          "Hyderabad, Telangana",
            "phone":             "+91 9876543212",
            "gst_number":        "36ABCDE3456H1Z9",
            "license_number":    "TS-PWD-B-2020-002314",
            "license_class":     "Class B",
            "license_authority": "Telangana PWD",
            "license_expiry":    "2025-09-30",
            "years_experience":  10,
            "employee_count":    60,
            "avg_rating":        4.4,
            "review_count":      18,
            "safety_badge_level":3,
            "completed_projects":29,
            "ongoing_projects":  3,
            "trust_score":       76,
            "is_verified":       1,
            "is_gst_verified":   1,
            "is_license_verified":0,
            "min_budget_lakhs":  15,
            "max_budget_lakhs":  300,
            "bio": "Green Valley Constructions is a Hyderabad-based residential builder with 10 years of experience specialising in villas, row houses, and luxury apartments. With a dedicated team of 60 professionals, we have delivered 29 residential projects across Hyderabad, Secunderabad, and surrounding areas. We are known for quality finishes, vastu-compliant designs, and after-sales support. Our projects in HITEC City and Gachibowli corridors have received excellent client feedback.",
        },
    ]

    # Sample projects
    sample_projects = [
        # contractor_id, title, type, location, client, value_paise, start, end, status, desc
        (1, "Green Residency Phase I",    "Residential",    "Whitefield, Bengaluru", "ABC Housing",    150000000, "2022-01-15", "2023-06-30", "completed",   "48-unit gated community with landscaped gardens and clubhouse."),
        (1, "Koramangala Luxury Villas",  "Residential",    "Koramangala, Bengaluru","Private Client",  85000000, "2023-03-01", "2024-09-30", "completed",   "12 luxury independent villas with modern amenities and rooftop garden."),
        (1, "Sarjapur Road Apartments",   "Residential",    "Sarjapur, Bengaluru",   "SRR Developers",  120000000, "2024-01-01", None,          "in_progress", "72-unit apartment complex with gym, pool, and co-working space."),
        (2, "BKC Commercial Tower",       "Commercial",     "Bandra Kurla, Mumbai",  "BKC Corp",        500000000, "2021-06-01", "2023-12-31", "completed",   "12-floor premium commercial tower with basement parking and sky lobby."),
        (2, "Andheri IT Park",            "Commercial",     "Andheri, Mumbai",       "TechHub Pvt Ltd", 350000000, "2022-09-01", "2024-08-31", "completed",   "6-floor IT park with modular offices, cafeteria, and conference centre."),
        (3, "Coastal Highway Bridge",     "Infrastructure", "Udupi, Karnataka",      "NHAI",           1200000000, "2020-04-01", "2022-11-30", "completed",   "2.4km coastal highway bridge with anti-corrosion coating for sea proximity."),
        (3, "Mangaluru Port Access Road", "Infrastructure", "Mangaluru, Karnataka",  "Port Trust",      450000000, "2023-01-01", None,          "in_progress", "Port access road widening from 2-lane to 4-lane over 8km stretch."),
        (4, "Metro Station Complex",      "Infrastructure", "Dwarka, Delhi",         "DMRC",           2500000000, "2019-08-01", "2022-12-31", "completed",   "3 metro station construction with interiors, accessibility ramps, and signage."),
        (4, "AIIMS Extension Block",      "Infrastructure", "New Delhi",             "CPWD",           1800000000, "2022-04-01", None,          "in_progress", "New 8-floor academic and research block for AIIMS New Delhi."),
        (5, "Surat Textile Factory",      "Industrial",     "Surat, Gujarat",        "Textile Corp",    420000000, "2022-01-01", "2023-06-30", "completed",   "80,000 sqft textile manufacturing plant with automated conveyor systems."),
        (5, "Ahmedabad Logistics Hub",    "Industrial",     "Ahmedabad, Gujarat",    "LogiCo Pvt Ltd",  280000000, "2023-06-01", "2024-09-30", "completed",   "Modern logistics warehouse with 50 dock levellers and automated inventory."),
        (6, "Infopark Tower Kochi",       "Commercial",     "Infopark, Kochi",       "Infopark Ltd",    380000000, "2021-03-01", "2023-02-28", "completed",   "7-floor IT building in Kochi Infopark Phase II with green certification."),
        (7, "Smart Office Hub Chennai",   "Commercial",     "OMR, Chennai",          "TechCorp India",  800000000, "2022-06-01", "2024-05-31", "completed",   "LEED Platinum certified smart office with IoT-controlled systems and solar panels."),
        (8, "Hitech City Apartments",     "Residential",    "HITEC City, Hyderabad", "RealEstate X",    120000000, "2022-08-01", "2024-03-31", "completed",   "40-unit apartment complex near HITEC City with smart home features."),
    ]

    for c in contractors_data:
        # Insert user
        cursor.execute(
            """INSERT OR IGNORE INTO users
               (full_name, username, email, password, role)
               VALUES (?,?,?,?,?)""",
            (c["full_name"], c["username"], c["email"], hashed_pw, "contractor")
        )
        user_id = cursor.lastrowid
        if not user_id:
            user_id = cursor.execute(
                "SELECT id FROM users WHERE username=?",
                (c["username"],)
            ).fetchone()[0]

        min_cents = int(c["min_budget_lakhs"] * 100000 * 100)
        max_cents = int(c["max_budget_lakhs"] * 100000 * 100)

        cursor.execute("""
            INSERT OR IGNORE INTO contractors (
                user_id, business_name, owner_name, specialty,
                category, city, state, location, phone,
                gst_number, license_number, license_class,
                license_authority, license_expiry,
                years_experience, employees, bio,
                avg_rating, review_count, safety_badge_level,
                completed_projects_count,
                trust_score, is_verified, is_gst_verified,
                is_license_verified,
                min_project_budget_cents, max_project_budget_cents
            ) VALUES (
                ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?
            )
        """, (
            user_id,
            c["business_name"], c["owner_name"], c["specialty"],
            c["category"], c["city"], c["state"], c["location"],
            c["phone"],
            c["gst_number"], c["license_number"], c["license_class"],
            c["license_authority"], c["license_expiry"],
            c["years_experience"], c["employee_count"], c["bio"],
            c["avg_rating"], c["review_count"], c["safety_badge_level"],
            c["completed_projects"],
            c["trust_score"],
            c["is_verified"], c["is_gst_verified"], c["is_license_verified"],
            min_cents, max_cents
        ))

    # Get contractor IDs in order
    contractor_ids = []
    for c in contractors_data:
        row = cursor.execute(
            "SELECT id FROM contractors WHERE user_id = (SELECT id FROM users WHERE username=?)",
            (c["username"],)
        ).fetchone()
        if row:
            contractor_ids.append(row[0])

    # Insert sample projects
    for p in sample_projects:
        idx        = p[0] - 1
        if idx >= len(contractor_ids):
            continue
        contractor_id = contractor_ids[idx]
        cursor.execute("""
            INSERT INTO projects
            (contractor_id, project_title, project_type, location,
             client_name, project_value_cents, start_date, end_date,
             status, description)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (
            contractor_id,
            p[1], p[2], p[3], p[4], p[5],
            p[6], p[7], p[8], p[9]
        ))

    conn.commit()
    conn.close()

    print(f"✅ {len(contractors_data)} Indian contractors seeded with bios, employee counts, and projects")

# ── Admin User ─────────────────────────────────────────────
def create_admin_user():
    conn = get_db_connection()
    cursor = conn.cursor()

    existing = cursor.execute(
        "SELECT id FROM users WHERE username = ?", ("admin",)
    ).fetchone()

    if not existing:
        from passlib.context import CryptContext
        pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
        admin_password = os.getenv("ADMIN_PASSWORD")
        if not admin_password:
            import secrets as _secrets
            admin_password = _secrets.token_urlsafe(12)
            print(f"⚠️  No ADMIN_PASSWORD set in .env — generated one for this run:")
            print(f"⚠️  username: admin   password: {admin_password}")
            print(f"⚠️  Set ADMIN_PASSWORD in .env to control this yourself next time.")
        hashed = pwd.hash(admin_password)
        cursor.execute(
            "INSERT INTO users (full_name, username, email, password, role) VALUES (?,?,?,?,?)",
            ("Admin User", "admin", "admin@buildtrust.in", hashed, "admin")
        )
        conn.commit()
        print("✅ Admin created — username: admin")
    else:
        print("✅ Admin user already exists")

    conn.close()
def check_all_badges_for_contractor(contractor_id: int):
    return {
        "contractor_id": contractor_id,
        "awarded": [],
        "revoked": [],
        "retained": []
    }
def seed_historical_activity():
    conn = get_db_connection()
    cursor = conn.cursor()

    historical_reviews = [
        # (contractor_id, user_id, rating, text, date)
        (1, 2, 5, "Excellent work, delivered on time.",        "2026-01-10 10:00:00"),
        (1, 3, 4, "Good quality, minor delays.",               "2026-02-14 09:30:00"),
        (2, 2, 5, "Professional team, great office build.",    "2026-02-20 11:00:00"),
        (2, 3, 3, "Average experience, communication issues.", "2026-03-05 14:00:00"),
        (3, 2, 5, "Outstanding bridge construction work.",     "2026-03-18 10:30:00"),
        (4, 3, 5, "Metro station work was world-class.",       "2026-04-01 09:00:00"),
        (5, 2, 4, "Factory built well, minor punch items.",    "2026-04-15 13:00:00"),
        (1, 3, 5, "Second project, even better than first.",   "2026-05-02 10:00:00"),

    ]

    historical_messages = [
        # (contractor_id, sender_user_id, subject, message, date)
        (1, 2, "Villa Quote",       "Need quote for 4BHK villa in Whitefield.",  "2026-01-05 09:00:00"),
        (1, 3, "Site Visit",        "Can we schedule a site visit this week?",   "2026-02-01 10:30:00"),
        (2, 2, "Office Project",    "Looking for contractor for IT park build.",  "2026-02-18 11:00:00"),
        (3, 3, "Road Contract",     "Interested in your infrastructure work.",    "2026-03-10 14:00:00"),
        (4, 2, "Govt Project",      "CPWD project enquiry for Delhi office.",     "2026-04-20 09:30:00"),
        (5, 3, "Warehouse Build",   "Need 50,000 sqft warehouse in Surat.",       "2026-05-01 10:00:00"),
    ]

    historical_complaints = [
        # (contractor_id, user_id, subject, description, severity, status, date)
        (1, 2, "Work delay",         "Project delayed 2 months, no updates.",    "high",   "resolved", "2026-02-10 08:00:00"),
        (2, 3, "Material quality",   "Substandard tiles used in flooring.",      "medium", "pending",  "2026-03-22 09:00:00"),
        (3, 2, "Safety violation",   "Workers not using helmets on site.",       "high",   "resolved", "2026-04-05 10:00:00"),
        (5, 3, "Cost overrun",       "Final bill 30% over agreed estimate.",     "medium", "pending",  "2026-05-10 11:00:00"),
    ]

    for r in historical_reviews:
        cursor.execute("""
            INSERT INTO reviews (contractor_id, user_id, rating, review_text, created_at)
            VALUES (?,?,?,?,?)
        """, r)
        # Keep avg_rating in sync
        avg = cursor.execute(
            "SELECT AVG(CAST(rating AS REAL)), COUNT(*) FROM reviews WHERE contractor_id=?",
            (r[0],)
        ).fetchone()
        cursor.execute(
            "UPDATE contractors SET avg_rating=?, review_count=? WHERE id=?",
            (round(avg[0], 1), avg[1], r[0])
        )

    for m in historical_messages:
        cursor.execute("""
            INSERT INTO messages (contractor_id, sender_user_id, subject, message, created_at)
            VALUES (?,?,?,?,?)
        """, m)

    for c in historical_complaints:
        cursor.execute("""
            INSERT INTO complaints
            (contractor_id, user_id, subject, description, severity, status, created_at)
            VALUES (?,?,?,?,?,?,?)
        """, c)

    conn.commit()
    conn.close()
    print("✅ Historical activity seeded")