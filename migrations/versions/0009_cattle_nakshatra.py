"""Nakshatra cattle: each animal's birth nakshatra, filled in for animals that already have a birth date.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-18
"""
import os
import sys

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

# schema.sql is a reference copy of this text; tests/test_scripts.py checks they match.
# The keys are services/nakshatra.py's KEYS, in the standard order (Ashwini first).
SCHEMA = """
ALTER TABLE cattle ADD COLUMN nakshatra TEXT CHECK (nakshatra IN ('ashwini', 'bharani', 'krittika', 'rohini',
    'mrigashira', 'ardra', 'punarvasu', 'pushya', 'ashlesha', 'magha', 'purva_phalguni', 'uttara_phalguni', 'hasta',
    'chitra', 'swati', 'vishakha', 'anuradha', 'jyeshtha', 'mula', 'purva_ashadha', 'uttara_ashadha', 'shravana',
    'dhanishta', 'shatabhisha', 'purva_bhadrapada', 'uttara_bhadrapada', 'revati'))
"""


def statements():
    return [s.strip() for s in SCHEMA.split(";") if s.strip()]


def _fill_from_birth_dates():
    """Animals with a birth date get its nakshatra (moon at 6:00 AM IST), worked out by services/nakshatra.py."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if root not in sys.path:
        sys.path.insert(0, root)
    from services.nakshatra import from_birth_date
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, dob FROM cattle WHERE dob IS NOT NULL AND nakshatra IS NULL")).fetchall()
    for cid, dob in rows:
        conn.execute(sa.text("UPDATE cattle SET nakshatra=:n WHERE id=:id"), {"n": from_birth_date(dob), "id": cid})


def upgrade():
    for stmt in statements():
        op.execute(stmt)
    _fill_from_birth_dates()


def downgrade():
    op.execute("ALTER TABLE cattle DROP COLUMN nakshatra")
