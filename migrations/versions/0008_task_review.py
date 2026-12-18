"""Task review: the admin assigns, staff submit, the admin approves or sends back for rework; every step is kept.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-18
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

# schema.sql is a reference copy of this text; tests/test_scripts.py checks they match.
# status: Unassigned (to assign) -> Assigned -> Submitted -> Done (approved), or Submitted -> Rework -> Submitted ...
# submitted_at / submitted_by: who did the work, and when (the old done_at / done_by).
# task_events: the history of a task, one row per create, assign, submit, rework (with the remark) and approve.
SCHEMA = """
ALTER TABLE tasks DROP CONSTRAINT tasks_status_check;
ALTER TABLE tasks ALTER COLUMN status SET DEFAULT 'Unassigned';
ALTER TABLE tasks RENAME COLUMN done_at TO submitted_at;
ALTER TABLE tasks RENAME COLUMN done_by TO submitted_by;
ALTER TABLE tasks ADD COLUMN approved_by INTEGER REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE tasks ADD COLUMN approved_at TIMESTAMPTZ;
CREATE TABLE task_events (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL CHECK (action IN ('create', 'assign', 'submit', 'rework', 'approve')),
    note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_task_events_task ON task_events (task_id, created_at);
ALTER TABLE tasks ADD CONSTRAINT tasks_status_check CHECK (status IN ('Unassigned', 'Assigned', 'Submitted', 'Rework', 'Done'))
"""

# Existing tasks, moved between the old constraint going and the new one coming (not part of the schema):
# a done task counts as approved; an open one is Assigned if an active staff member has it, else back to To assign.
DATA = [
    "UPDATE tasks SET approved_at=submitted_at, approved_by=submitted_by WHERE status='Done'",
    "UPDATE tasks SET status='Assigned' WHERE status='Open' AND assigned_to IN"
    " (SELECT id FROM users WHERE role='staff' AND active=1)",
    "UPDATE tasks SET status='Unassigned', assigned_to=NULL WHERE status='Open'",
]


def statements():
    return [s.strip() for s in SCHEMA.split(";") if s.strip()]


def upgrade():
    *schema, check = statements()
    for stmt in schema:
        op.execute(stmt)
    for stmt in DATA:
        op.execute(stmt)
    op.execute(check)


def downgrade():
    op.execute("ALTER TABLE tasks DROP CONSTRAINT tasks_status_check")
    op.execute("UPDATE tasks SET status='Open' WHERE status<>'Done'")
    op.execute("DROP TABLE task_events")
    op.execute("ALTER TABLE tasks DROP COLUMN approved_at")
    op.execute("ALTER TABLE tasks DROP COLUMN approved_by")
    op.execute("ALTER TABLE tasks RENAME COLUMN submitted_by TO done_by")
    op.execute("ALTER TABLE tasks RENAME COLUMN submitted_at TO done_at")
    op.execute("ALTER TABLE tasks ALTER COLUMN status SET DEFAULT 'Open'")
    op.execute("ALTER TABLE tasks ADD CONSTRAINT tasks_status_check CHECK (status IN ('Open', 'Done'))")
