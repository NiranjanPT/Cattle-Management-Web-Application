"""One milk record per animal, day and session; Marathi names written by sound; admin corrections of translations.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-27

milk_records: a unique index on (cattle_id, date, session), so a cow's morning milk can't be counted twice. The app
checks this too (with a link to the record already there); the index catches two saves at the same moment.
Before the index is made, upgrade() looks for existing duplicates and stops with a message if it finds any:
they must be put right by hand, nothing is deleted here.

text_translations: the primary key stays (source, lang). Meaning translations keep lang 'mr'; names written in
Marathi letters by sound use lang 'mr-name', so code that reads only lang 'mr' never sees them. An admin can
correct any row: manual is then TRUE (with who and when), and automatic saves never overwrite it.
"""
from alembic import op
from sqlalchemy import text

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

# schema.sql is a reference copy of this text; tests/test_scripts.py checks they match.
SCHEMA = """
CREATE UNIQUE INDEX milk_records_one_per_session ON milk_records (cattle_id, date, session);
ALTER TABLE text_translations ADD COLUMN manual BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE text_translations ADD COLUMN updated_by INTEGER REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE text_translations ADD COLUMN updated_at TIMESTAMPTZ
"""

# the same animal, day and session more than once: these must be put right by hand before the index can exist
DUPLICATES_SQL = """
SELECT c.tag_no, m.date, m.session, COUNT(*) AS n
FROM milk_records m JOIN cattle c ON c.id = m.cattle_id
GROUP BY c.tag_no, m.date, m.session HAVING COUNT(*) > 1
ORDER BY m.date, c.tag_no, m.session
"""


def statements():
    return [s.strip() for s in SCHEMA.split(";") if s.strip()]


def upgrade():
    dupes = op.get_bind().execute(text(DUPLICATES_SQL)).fetchall()
    if dupes:
        sample = "; ".join(f"{tag} {day} {session} x{n}" for tag, day, session, n in dupes[:10])
        raise RuntimeError(
            f"milk_records has {len(dupes)} animal/day/session combinations recorded more than once "
            f"(e.g. {sample}). Keep one record of each (add the litres together if both were real), "
            "then run the upgrade again. Nothing was changed.")
    for stmt in statements():
        op.execute(stmt)


def downgrade():
    op.execute("DELETE FROM text_translations WHERE lang <> 'mr'")  # the names written by sound
    for col in ("updated_at", "updated_by", "manual"):
        op.execute(f"ALTER TABLE text_translations DROP COLUMN {col}")
    op.execute("DROP INDEX milk_records_one_per_session")
