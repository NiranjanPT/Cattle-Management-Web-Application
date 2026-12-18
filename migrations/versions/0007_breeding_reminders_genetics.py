"""Breeding reminders (answers kept on the breeding record) and the Genetics box of the cattle register.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-18
"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

# schema.sql is a reference copy of this text; tests/test_scripts.py checks they match.
# The reminders themselves are worked out from these dates (services/breeding.py); see that file.
SCHEMA = """
ALTER TABLE breedings ADD COLUMN heat_watch_from DATE;
ALTER TABLE breedings ADD COLUMN heat_result TEXT CHECK (heat_result IN ('Heat', 'No heat'));
ALTER TABLE breedings ADD COLUMN heat_checked_on DATE;
ALTER TABLE breedings ADD COLUMN pregnancy_checked_on DATE;
ALTER TABLE breedings ADD COLUMN dry_off_started_on DATE;
ALTER TABLE breedings ADD COLUMN dried_off_on DATE;
ALTER TABLE cattle ADD COLUMN breed_purity TEXT CHECK (breed_purity IN ('Pure', 'Cross'));
ALTER TABLE cattle ADD COLUMN cross_percent NUMERIC(5,2) CHECK (cross_percent BETWEEN 0 AND 100);
ALTER TABLE cattle ADD COLUMN a2_status TEXT CHECK (a2_status IN ('A2A2', 'A1A2', 'A1A1', 'Not tested'));
ALTER TABLE cattle ADD COLUMN a2_test_date DATE;
ALTER TABLE cattle ADD COLUMN a2_test_lab TEXT;
ALTER TABLE cattle ADD COLUMN inaph_id TEXT CHECK (inaph_id ~ '^[0-9]{12}$');
ALTER TABLE cattle ADD COLUMN registration_no TEXT;
"""

BREEDING_COLUMNS = ["heat_watch_from", "heat_result", "heat_checked_on", "pregnancy_checked_on",
                    "dry_off_started_on", "dried_off_on"]
CATTLE_COLUMNS = ["breed_purity", "cross_percent", "a2_status", "a2_test_date", "a2_test_lab", "inaph_id",
                  "registration_no"]


def statements():
    return [s.strip() for s in SCHEMA.split(";") if s.strip()]


def upgrade():
    for stmt in statements():
        op.execute(stmt)


def downgrade():
    for col in CATTLE_COLUMNS:
        op.execute(f"ALTER TABLE cattle DROP COLUMN {col}")
    for col in BREEDING_COLUMNS:
        op.execute(f"ALTER TABLE breedings DROP COLUMN {col}")
