"""Profile router (GET/PUT /api/profile)."""

from __future__ import annotations

from fastapi import APIRouter

from backend.db.database import get_conn
from backend.models.common import new_id, utc_now_iso
from backend.models.profile import AchievementItem, UserProfile

router = APIRouter(prefix="/api/profile", tags=["profile"])


def load_profile() -> UserProfile:
    with get_conn() as conn:
        row = conn.execute("SELECT profile_json FROM user_profile WHERE id = 1").fetchone()
    if not row:
        return UserProfile()
    profile = UserProfile.model_validate_json(row["profile_json"])
    # Auto-migrate any legacy hackathon items stored under credentials -> achievements
    legacy_hackathons = [c for c in profile.credentials if c.type == "hackathon"]
    if legacy_hackathons:
        profile.credentials = [c for c in profile.credentials if c.type != "hackathon"]
        for h in legacy_hackathons:
            profile.achievements.append(
                AchievementItem(
                    id=new_id("ach"),
                    category="hackathon",
                    title=h.title,
                    organization=h.issuer_or_venue,
                    date=h.date,
                    description=h.description,
                    domain_tags=h.domain_tags,
                    url=h.reference_url,
                )
            )
    return profile


@router.get("", response_model=UserProfile)
def get_profile() -> UserProfile:
    return load_profile()


@router.put("", response_model=UserProfile)
def update_profile(payload: UserProfile) -> UserProfile:
    payload.updated_at = utc_now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO user_profile (id, profile_json, updated_at) VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET profile_json = excluded.profile_json, updated_at = excluded.updated_at
            """,
            (payload.model_dump_json(), payload.updated_at),
        )
    return payload
