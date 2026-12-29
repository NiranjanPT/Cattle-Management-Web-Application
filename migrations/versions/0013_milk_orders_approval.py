"""Milk ordered once or by subscription, and the owner's approval before anything counts.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-29

It only adds. Every subscription already there becomes Approved. No order, price, bill or payment changes, and the
version before it (8c075b8) runs on this database:

milk_subscriptions.approval: a Waiting or Rejected subscription is saved as Stopped, with end_date the day before the
request, so before its first day. Older code reads that as "stopped before it started": no delivery, no bill.
Approving sets Active, no end_date and the first day in one UPDATE. milk_subscriptions_not_approved holds this rule.
The default Approved is for the rows already there and for older code. New code always writes the approval itself.

milk_plan_requests: a customer asking for more milk on a running subscription. The old plan goes on until the owner
answers. A withdrawn request is deleted, as day requests are. plan_before: the plan when the customer asked, always as
litres|frequency|weekdays|slot|status, like 2.0|daily||Morning|Active or 1.5|weekdays|0,3|Evening|Paused. A plan that
differs when the owner answers was changed since, and the request can only be rejected.

orders.rejected: a rejected order is Cancelled with this mark, and the mark counts only while it is Cancelled. There is
no CHECK for that on purpose: older code un-cancels an order without knowing the mark, and must not fail.
orders.farm_pickup: home delivery was off when milk was ordered, so the customer collects the whole order.
orders.collect_from, collect_to, pickup_message: the owner's answer to it. The day is expected_delivery.
orders.milk_slot: marks an order with one-time milk. Orders already there have none of these.
"""
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

# schema.sql is a reference copy of this text; tests/test_scripts.py checks they match.
# idx_milk_sub_live (0010) stays as it is: a Waiting row is Stopped, so it needs its own index.
SCHEMA = """
ALTER TABLE milk_subscriptions ADD COLUMN approval TEXT NOT NULL DEFAULT 'Approved'
    CHECK (approval IN ('Waiting', 'Approved', 'Rejected'));
ALTER TABLE milk_subscriptions ADD COLUMN owner_remark TEXT;
ALTER TABLE milk_subscriptions ADD COLUMN decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE milk_subscriptions ADD COLUMN decided_at TIMESTAMPTZ;
ALTER TABLE milk_subscriptions ADD CONSTRAINT milk_subscriptions_not_approved
    CHECK (approval = 'Approved' OR (status = 'Stopped' AND end_date IS NOT NULL AND end_date < start_date));
CREATE UNIQUE INDEX milk_subscriptions_one_waiting ON milk_subscriptions (customer_id, product_id)
    WHERE approval = 'Waiting';
CREATE TABLE milk_plan_requests (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subscription_id INTEGER NOT NULL REFERENCES milk_subscriptions(id) ON DELETE CASCADE,
    from_date DATE NOT NULL,
    qty NUMERIC(4,1) NOT NULL CHECK (qty > 0 AND qty * 2 = trunc(qty * 2)),
    frequency TEXT NOT NULL CHECK (frequency IN ('daily', 'every_2', 'every_3', 'weekdays')),
    weekdays INTEGER[] CHECK (weekdays <@ ARRAY[0, 1, 2, 3, 4, 5, 6]),
    plan_before TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Waiting' CHECK (status IN ('Waiting', 'Approved', 'Rejected')),
    owner_remark TEXT,
    decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    decided_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (frequency <> 'weekdays' OR (weekdays IS NOT NULL AND cardinality(weekdays) > 0))
);
CREATE UNIQUE INDEX milk_plan_requests_one_waiting ON milk_plan_requests (subscription_id) WHERE status = 'Waiting';
ALTER TABLE orders ADD COLUMN milk_slot TEXT CHECK (milk_slot IN ('Morning', 'Evening'));
ALTER TABLE orders ADD COLUMN rejected INTEGER NOT NULL DEFAULT 0;
ALTER TABLE orders ADD COLUMN owner_remark TEXT;
ALTER TABLE orders ADD COLUMN decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE orders ADD COLUMN decided_at TIMESTAMPTZ;
ALTER TABLE orders ADD COLUMN farm_pickup INTEGER NOT NULL DEFAULT 0;
ALTER TABLE orders ADD COLUMN collect_from TIME;
ALTER TABLE orders ADD COLUMN collect_to TIME;
ALTER TABLE orders ADD COLUMN pickup_message TEXT;
ALTER TABLE orders ADD CONSTRAINT orders_collection_time
    CHECK ((collect_from IS NULL) = (collect_to IS NULL) AND (collect_from IS NULL OR collect_to > collect_from))
"""


def statements():
    return [s.strip() for s in SCHEMA.split(";") if s.strip()]


def upgrade():
    for stmt in statements():
        op.execute(stmt)


def downgrade():
    """Every order keeps its status and total (a rejected one is Cancelled already); only the new columns go.
    Subscriptions never approved are deleted: without the approval column they would look like stopped customers."""
    op.execute("ALTER TABLE orders DROP CONSTRAINT orders_collection_time")
    for column in ("pickup_message", "collect_to", "collect_from", "farm_pickup", "decided_at", "decided_by",
                   "owner_remark", "rejected", "milk_slot"):
        op.execute(f"ALTER TABLE orders DROP COLUMN {column}")
    op.execute("DROP TABLE milk_plan_requests")
    op.execute("DELETE FROM milk_subscriptions WHERE approval <> 'Approved'")
    op.execute("DROP INDEX milk_subscriptions_one_waiting")
    op.execute("ALTER TABLE milk_subscriptions DROP CONSTRAINT milk_subscriptions_not_approved")
    for column in ("decided_at", "decided_by", "owner_remark", "approval"):
        op.execute(f"ALTER TABLE milk_subscriptions DROP COLUMN {column}")
