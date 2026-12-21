"""Milk subscriptions: regular customers' standing milk orders, tomorrow's changes, deliveries, complaints,
prices with their history, payments, and shop orders added to the monthly milk bill.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-19
"""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

# schema.sql is a reference copy of this text; tests/test_scripts.py checks they match.
# Litres go in steps of 0.5 (qty * 2 is a whole number); money is NUMERIC, never float.
# services/milk.py has the rules: which days are delivery days, the 8:30 PM cutoff, what a request does.
SCHEMA = """
CREATE TABLE milk_subscriptions (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES users(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    slot TEXT NOT NULL DEFAULT 'Morning' CHECK (slot IN ('Morning', 'Evening')),
    address TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'Paused', 'Stopped')),
    start_date DATE NOT NULL,
    end_date DATE,
    settled_through DATE,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX idx_milk_sub_live ON milk_subscriptions (customer_id, product_id) WHERE status <> 'Stopped';
CREATE TABLE milk_subscription_terms (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subscription_id INTEGER NOT NULL REFERENCES milk_subscriptions(id) ON DELETE CASCADE,
    effective_from DATE NOT NULL,
    qty NUMERIC(4,1) NOT NULL CHECK (qty > 0 AND qty * 2 = trunc(qty * 2)),
    frequency TEXT NOT NULL CHECK (frequency IN ('daily', 'every_2', 'every_3', 'weekdays')),
    weekdays INTEGER[] CHECK (weekdays <@ ARRAY[0, 1, 2, 3, 4, 5, 6]),
    anchor DATE NOT NULL,
    CHECK (frequency <> 'weekdays' OR cardinality(weekdays) > 0),
    UNIQUE (subscription_id, effective_from)
);
CREATE TABLE milk_pauses (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subscription_id INTEGER NOT NULL REFERENCES milk_subscriptions(id) ON DELETE CASCADE,
    from_date DATE NOT NULL,
    to_date DATE CHECK (to_date IS NULL OR to_date >= from_date),
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_milk_pauses_sub ON milk_pauses (subscription_id);
CREATE TABLE milk_prices (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    price_per_litre NUMERIC(10,2) NOT NULL CHECK (price_per_litre > 0),
    effective_from DATE NOT NULL,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (product_id, effective_from)
);
CREATE TABLE milk_day_requests (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subscription_id INTEGER NOT NULL REFERENCES milk_subscriptions(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('Less', 'Skip', 'Extra', 'One-time')),
    qty NUMERIC(4,1) NOT NULL CHECK (qty >= 0 AND qty * 2 = trunc(qty * 2)),
    status TEXT NOT NULL CHECK (status IN ('Accepted', 'Pending', 'Declined')),
    owner_remark TEXT,
    decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    decided_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (subscription_id, date)
);
CREATE INDEX idx_milk_requests_status ON milk_day_requests (status, date);
CREATE TABLE milk_deliveries (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subscription_id INTEGER NOT NULL REFERENCES milk_subscriptions(id),
    date DATE NOT NULL,
    qty NUMERIC(4,1) NOT NULL CHECK (qty >= 0 AND qty * 2 = trunc(qty * 2)),
    rate NUMERIC(10,2),
    amount NUMERIC(12,2),
    status TEXT NOT NULL CHECK (status IN ('Delivered', 'Not delivered')),
    source TEXT NOT NULL CHECK (source IN ('Auto', 'Staff', 'Complaint')),
    delivered_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    marked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (status = 'Delivered' OR qty = 0),
    UNIQUE (subscription_id, date)
);
CREATE INDEX idx_milk_deliveries_date ON milk_deliveries (date);
CREATE TABLE milk_complaints (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subscription_id INTEGER NOT NULL REFERENCES milk_subscriptions(id),
    date DATE NOT NULL,
    reported_qty NUMERIC(4,1) NOT NULL CHECK (reported_qty >= 0 AND reported_qty * 2 = trunc(reported_qty * 2)),
    note TEXT,
    status TEXT NOT NULL DEFAULT 'Open' CHECK (status IN ('Open', 'Accepted', 'Rejected')),
    owner_remark TEXT,
    decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    decided_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (subscription_id, date)
);
CREATE INDEX idx_milk_complaints_status ON milk_complaints (status);
CREATE TABLE milk_payments (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES users(id),
    date DATE NOT NULL,
    amount NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    mode TEXT NOT NULL CHECK (mode IN ('Cash', 'UPI', 'Bank')),
    note TEXT,
    recorded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_milk_payments_customer ON milk_payments (customer_id, date);
ALTER TABLE orders ADD COLUMN bill_with_milk INTEGER NOT NULL DEFAULT 0;
"""


def statements():
    return [s.strip() for s in SCHEMA.split(";") if s.strip()]


def upgrade():
    for stmt in statements():
        op.execute(stmt)


def downgrade():
    op.execute("ALTER TABLE orders DROP COLUMN bill_with_milk")
    for table in ("milk_payments", "milk_complaints", "milk_deliveries", "milk_day_requests", "milk_prices",
                  "milk_pauses", "milk_subscription_terms", "milk_subscriptions"):
        op.execute(f"DROP TABLE {table}")
