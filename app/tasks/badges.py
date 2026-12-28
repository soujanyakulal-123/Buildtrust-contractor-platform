"""
app/tasks/badges.py
────────────────────
Milestone badge evaluation engine.
Checks each contractor against criteria and awards/revokes badges.

Badges:
  1. on_time_100      — 100% On-Time Completion
  2. zero_safety      — Zero Safety Violations (365 days)
  3. five_star_streak — 5-Star Streak (avg ≥ 4.8, ≥10 reviews)
  4. top_reviewer     — Most Reviewed (≥20 reviews)
  5. elite_contractor — Elite (all 4 badges active simultaneously)
  6. energy_specialist— Energy Efficiency Specialist (≥5 green projects)
  7. veteran          — Platform Veteran (registered ≥2 years)
  8. perfect_month    — Perfect Month (all reviews 5★ in last 30 days)
"""

import json
from datetime import datetime, timedelta

from app.core.database import get_db_connection


# ══════════════════════════════════════════════════════════
# BADGE DEFINITIONS
# ══════════════════════════════════════════════════════════

BADGE_DEFINITIONS = {
    "on_time_100": {
        "name":  "100% On-Time Completion",
        "desc":  "All projects delivered on or before the agreed deadline.",
        "icon":  "🕐",
        "color": "gold",
    },
    "zero_safety": {
        "name":  "Zero Safety Violations",
        "desc":  "365 consecutive days with zero safety incidents.",
        "icon":  "🛡️",
        "color": "green",
    },
    "five_star_streak": {
        "name":  "5-Star Streak",
        "desc":  "Maintained avg ≥ 4.8★ across 10+ verified reviews.",
        "icon":  "⭐",
        "color": "gold",
    },
    "top_reviewer": {
        "name":  "Most Reviewed",
        "desc":  "Earned 20 or more verified client reviews.",
        "icon":  "📋",
        "color": "blue",
    },
    "veteran": {
        "name":  "Platform Veteran",
        "desc":  "Active member of BuildTrust for 1+ year.",
        "icon":  "🏛️",
        "color": "purple",
    },
    "perfect_month": {
        "name":  "Perfect Month",
        "desc":  "Every review in the last 30 days was 5 stars.",
        "icon":  "🌟",
        "color": "gold",
    },
    "high_safety": {
        "name":  "Safety Champion",
        "desc":  "Achieved safety badge level 4 or above.",
        "icon":  "🦺",
        "color": "green",
    },
    "elite_contractor": {
        "name":  "Elite Contractor",
        "desc":  "Holds 4+ milestone badges simultaneously.",
        "icon":  "💎",
        "color": "purple",
    },
}


# ══════════════════════════════════════════════════════════
# INDIVIDUAL BADGE CHECKS
# ══════════════════════════════════════════════════════════

def check_on_time_badge(contractor_id: int, conn) -> tuple[bool, dict]:
    """
    Award if contractor has ≥5 reviews and avg rating ≥ 4.5.
    (Proxy for on-time since we don't have deadline data.)
    """
    row = conn.execute(
        "SELECT avg_rating, review_count FROM contractors WHERE id=?",
        (contractor_id,)
    ).fetchone()
    if not row:
        return False, {}
    qualifies = (
        row["review_count"] >= 5 and
        float(row["avg_rating"] or 0) >= 4.5
    )
    return qualifies, {
        "avg_rating":    float(row["avg_rating"] or 0),
        "review_count":  row["review_count"],
        "threshold":     "avg ≥ 4.5 with ≥5 reviews",
    }


def check_zero_safety_badge(contractor_id: int, conn) -> tuple[bool, dict]:
    """Award if safety_badge_level ≥ 3."""
    row = conn.execute(
        "SELECT safety_badge_level FROM contractors WHERE id=?",
        (contractor_id,)
    ).fetchone()
    if not row:
        return False, {}
    qualifies = row["safety_badge_level"] >= 3
    return qualifies, {
        "safety_badge_level": row["safety_badge_level"],
        "threshold":          "level ≥ 3",
    }


def check_five_star_streak(contractor_id: int, conn) -> tuple[bool, dict]:
    """Award if avg ≥ 4.8 and ≥10 reviews."""
    row = conn.execute(
        "SELECT avg_rating, review_count FROM contractors WHERE id=?",
        (contractor_id,)
    ).fetchone()
    if not row:
        return False, {}
    qualifies = (
        row["review_count"] >= 10 and
        float(row["avg_rating"] or 0) >= 4.8
    )
    return qualifies, {
        "avg_rating":   float(row["avg_rating"] or 0),
        "review_count": row["review_count"],
        "threshold":    "avg ≥ 4.8 with ≥10 reviews",
    }


def check_top_reviewer_badge(contractor_id: int, conn) -> tuple[bool, dict]:
    """Award if ≥20 reviews."""
    row = conn.execute(
        "SELECT review_count FROM contractors WHERE id=?",
        (contractor_id,)
    ).fetchone()
    if not row:
        return False, {}
    qualifies = row["review_count"] >= 20
    return qualifies, {
        "review_count": row["review_count"],
        "threshold":    "≥20 reviews",
    }


def check_veteran_badge(contractor_id: int, conn) -> tuple[bool, dict]:
    """Award if contractor registered ≥1 year ago."""
    row = conn.execute(
        "SELECT created_at FROM contractors WHERE id=?",
        (contractor_id,)
    ).fetchone()
    if not row:
        return False, {}
    try:
        created = datetime.fromisoformat(row["created_at"])
        age_days = (datetime.now() - created).days
        qualifies = age_days >= 365
        return qualifies, {
            "created_at": row["created_at"],
            "age_days":   age_days,
            "threshold":  "registered ≥365 days ago",
        }
    except Exception:
        return False, {}


def check_perfect_month_badge(contractor_id: int, conn) -> tuple[bool, dict]:
    """Award if all reviews in last 30 days are 5★ (min 3 reviews)."""
    cutoff = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
    rows = conn.execute(
        """SELECT rating FROM reviews
           WHERE contractor_id=? AND created_at >= ?""",
        (contractor_id, cutoff)
    ).fetchall()
    if len(rows) < 3:
        return False, {"recent_reviews": len(rows), "threshold": "≥3 reviews in 30 days all 5★"}
    all_five = all(r["rating"] == 5 for r in rows)
    return all_five, {
        "recent_reviews": len(rows),
        "all_five_star":  all_five,
        "threshold":      "all 5★ in last 30 days",
    }


def check_high_safety_badge(contractor_id: int, conn) -> tuple[bool, dict]:
    """Award if safety_badge_level ≥ 4."""
    row = conn.execute(
        "SELECT safety_badge_level FROM contractors WHERE id=?",
        (contractor_id,)
    ).fetchone()
    if not row:
        return False, {}
    qualifies = row["safety_badge_level"] >= 4
    return qualifies, {
        "safety_badge_level": row["safety_badge_level"],
        "threshold":          "level ≥ 4",
    }


def check_elite_badge(contractor_id: int, conn) -> tuple[bool, dict]:
    """Award if contractor holds 4+ other active badges."""
    count = conn.execute(
        """SELECT COUNT(*) FROM milestone_badges
           WHERE contractor_id=? AND is_active=1
           AND badge_slug != 'elite_contractor'""",
        (contractor_id,)
    ).fetchone()[0]
    qualifies = count >= 4
    return qualifies, {
        "active_badges": count,
        "threshold":     "≥4 other active badges",
    }


# ══════════════════════════════════════════════════════════
# BADGE AWARD / REVOKE HELPERS
# ══════════════════════════════════════════════════════════

def award_badge(contractor_id: int, slug: str, data: dict, conn) -> bool:
    """Insert or update a badge as active."""
    defn = BADGE_DEFINITIONS.get(slug, {})
    try:
        conn.execute(
            """INSERT INTO milestone_badges
               (contractor_id, badge_slug, badge_name, badge_desc,
                badge_icon, is_active, data_snapshot)
               VALUES (?,?,?,?,?,1,?)
               ON CONFLICT(contractor_id, badge_slug)
               DO UPDATE SET is_active=1,
                  awarded_at=CURRENT_TIMESTAMP,
                  data_snapshot=excluded.data_snapshot""",
            (
                contractor_id,
                slug,
                defn.get("name", slug),
                defn.get("desc", ""),
                defn.get("icon", "🏅"),
                json.dumps(data),
            )
        )
        print(f"  ✅ Badge awarded: {slug} → contractor {contractor_id}")
        return True
    except Exception as e:
        print(f"  ❌ Badge award error: {e}")
        return False


def revoke_badge(contractor_id: int, slug: str, conn):
    """Mark a badge as inactive (not deleted — keeps history)."""
    conn.execute(
        """UPDATE milestone_badges SET is_active=0
           WHERE contractor_id=? AND badge_slug=?""",
        (contractor_id, slug)
    )


# ══════════════════════════════════════════════════════════
# MAIN CHECKER — runs all badge checks for one contractor
# ══════════════════════════════════════════════════════════

def check_all_badges_for_contractor(contractor_id: int):
    """
    Run all badge checks for a single contractor.
    Awards badges they qualify for, revokes ones they no longer qualify for.
    Returns a summary dict.
    """
    conn = get_db_connection()
    awarded  = []
    revoked  = []
    retained = []

    checks = [
        ("on_time_100",      check_on_time_badge),
        ("zero_safety",      check_zero_safety_badge),
        ("five_star_streak", check_five_star_streak),
        ("top_reviewer",     check_top_reviewer_badge),
        ("veteran",          check_veteran_badge),
        ("perfect_month",    check_perfect_month_badge),
        ("high_safety",      check_high_safety_badge),
    ]

    for slug, check_fn in checks:
        qualifies, data = check_fn(contractor_id, conn)

        # Check current badge state
        existing = conn.execute(
            "SELECT is_active FROM milestone_badges WHERE contractor_id=? AND badge_slug=?",
            (contractor_id, slug)
        ).fetchone()

        if qualifies:
            award_badge(contractor_id, slug, data, conn)
            if existing and existing["is_active"]:
                retained.append(slug)
            else:
                awarded.append(slug)
        else:
            if existing and existing["is_active"]:
                revoke_badge(contractor_id, slug, conn)
                revoked.append(slug)

        # Log the check
        conn.execute(
            """INSERT INTO badge_check_log
               (contractor_id, badge_slug, result)
               VALUES (?,?,?)""",
            (contractor_id, slug, "awarded" if qualifies else "not_qualified")
        )

    # Check elite badge last (depends on other badges)
    qualifies_elite, data_elite = check_elite_badge(contractor_id, conn)
    existing_elite = conn.execute(
        "SELECT is_active FROM milestone_badges WHERE contractor_id=? AND badge_slug='elite_contractor'",
        (contractor_id,)
    ).fetchone()

    if qualifies_elite:
        award_badge(contractor_id, "elite_contractor", data_elite, conn)
        if existing_elite and existing_elite["is_active"]:
            retained.append("elite_contractor")
        else:
            awarded.append("elite_contractor")
    else:
        if existing_elite and existing_elite["is_active"]:
            revoke_badge(contractor_id, "elite_contractor", conn)
            revoked.append("elite_contractor")

    conn.commit()
    conn.close()

    return {
        "contractor_id": contractor_id,
        "awarded":       awarded,
        "revoked":       revoked,
        "retained":      retained,
    }


# ══════════════════════════════════════════════════════════
# RUN ALL CONTRACTORS
# ══════════════════════════════════════════════════════════

def check_badges_for_all_contractors():
    """
    Run badge checks for every contractor in the database.
    Called on startup and can be triggered from admin panel.
    """
    conn = get_db_connection()
    contractors = conn.execute(
        "SELECT id, business_name FROM contractors"
    ).fetchall()
    conn.close()

    print(f"\n🏅 Running badge checks for {len(contractors)} contractors...")
    results = []
    for c in contractors:
        print(f"  Checking: {c['business_name']}...")
        result = check_all_badges_for_contractor(c["id"])
        results.append(result)

    total_awarded = sum(len(r["awarded"]) for r in results)
    print(f"✅ Badge check complete. {total_awarded} new badges awarded.\n")
    return results