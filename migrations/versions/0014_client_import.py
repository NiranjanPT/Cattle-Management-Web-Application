"""Room for the client's own Excel files: second names, birth time, leaving date, medicine from-to, milk to 3 decimals,
heats, calvings, remembered names, and an uploaded file kept between preview and confirm.

Revision ID: 0014
Revises: 0013
Create Date: 2027-01-01

It only adds, and widens milk_records.litres from NUMERIC(10,2) to NUMERIC(10,3). Rows already there keep their values.
The version before it (512f306) runs on this database: it never reads the new columns or tables, and no new column is NOT NULL.

cattle.other_name: a second name the farm uses. cattle.birth_time: text as the client writes it, sometimes a range.
cattle.left_on, left_note: date and note of sale or death. status still says Sold or Dead.
health_records.date_to: medicine given from date to date_to. Empty means one day.
heats: one heat per animal and day.
calvings: deliveries and abortions, also those with no service record. Twins are possible, so no unique index.
animal_names: which animal a name in the client's files means. name_key is the name as the import code compares it.
import_files: the uploaded file between preview and confirm, because on Vercel a page can't carry 43,000 rows.
Deleted after confirm and when older than one day.
"""
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

# schema.sql is a reference copy of this text; tests/test_scripts.py checks they match.
SCHEMA = """
ALTER TABLE cattle ADD COLUMN other_name TEXT;
ALTER TABLE cattle ADD COLUMN birth_time TEXT;
ALTER TABLE cattle ADD COLUMN left_on DATE;
ALTER TABLE cattle ADD COLUMN left_note TEXT;
ALTER TABLE health_records ADD COLUMN date_to DATE;
ALTER TABLE health_records ADD CONSTRAINT health_records_date_to CHECK (date_to >= date);
ALTER TABLE milk_records ALTER COLUMN litres TYPE NUMERIC(10,3);
CREATE TABLE heats (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    notes TEXT,
    UNIQUE (cattle_id, date)
);
CREATE TABLE calvings (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('Delivery', 'Abortion')),
    calf_sex TEXT CHECK (calf_sex IN ('Female', 'Male')),
    calf_id INTEGER REFERENCES cattle(id) ON DELETE SET NULL,
    breeding_id INTEGER REFERENCES breedings(id) ON DELETE SET NULL,
    bull_or_semen TEXT,
    semen_from TEXT,
    nakshatra TEXT CHECK (nakshatra IN ('ashwini', 'bharani', 'krittika', 'rohini', 'mrigashira', 'ardra',
        'punarvasu', 'pushya', 'ashlesha', 'magha', 'purva_phalguni', 'uttara_phalguni', 'hasta', 'chitra', 'swati',
        'vishakha', 'anuradha', 'jyeshtha', 'mula', 'purva_ashadha', 'uttara_ashadha', 'shravana', 'dhanishta',
        'shatabhisha', 'purva_bhadrapada', 'uttara_bhadrapada', 'revati')),
    notes TEXT
);
CREATE INDEX idx_calvings_cattle_date ON calvings (cattle_id, date);
CREATE TABLE animal_names (
    name_key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE
);
CREATE TABLE import_files (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nonce TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    filename TEXT NOT NULL,
    data BYTEA NOT NULL,
    choices JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""


def statements():
    return [s.strip() for s in SCHEMA.split(";") if s.strip()]


def upgrade():
    for stmt in statements():
        op.execute(stmt)


def downgrade():
    """Drops everything 0014 added, together with its rows: heats, calvings, remembered names, uploaded files,
    medicine end dates, and the animals' other name, birth time and leaving date and note.
    litres goes back to NUMERIC(10,2), which rounds a third decimal (2.125 becomes 2.13). That can't be undone."""
    for table in ("import_files", "animal_names", "calvings", "heats"):
        op.execute(f"DROP TABLE {table}")
    op.execute("ALTER TABLE milk_records ALTER COLUMN litres TYPE NUMERIC(10,2)")
    op.execute("ALTER TABLE health_records DROP CONSTRAINT health_records_date_to")
    op.execute("ALTER TABLE health_records DROP COLUMN date_to")
    for column in ("left_note", "left_on", "birth_time", "other_name"):
        op.execute(f"ALTER TABLE cattle DROP COLUMN {column}")
