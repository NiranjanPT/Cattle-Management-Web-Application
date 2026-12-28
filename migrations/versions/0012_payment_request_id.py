"""A payment is saved once: each payment form carries a one-time request id.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-28

milk_payments.request_id: the token the payment form was drawn with (app.new_request_id). A unique index means the
same form sent twice (a double click, a retry after a slow or busy page, Back and send again, two servers at once)
saves one payment. The column is nullable and the index allows any number of NULLs, so the payments already saved
stay as they are, and code that doesn't name the column (older app versions, scripts) still records payments.
"""
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

# schema.sql is a reference copy of this text; tests/test_scripts.py checks they match.
SCHEMA = """
ALTER TABLE milk_payments ADD COLUMN request_id TEXT;
CREATE UNIQUE INDEX milk_payments_one_per_request ON milk_payments (request_id)
"""


def statements():
    return [s.strip() for s in SCHEMA.split(";") if s.strip()]


def upgrade():
    for stmt in statements():
        op.execute(stmt)


def downgrade():
    op.execute("DROP INDEX milk_payments_one_per_request")
    op.execute("ALTER TABLE milk_payments DROP COLUMN request_id")
