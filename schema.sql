-- VrushaA2 database (PostgreSQL)
--
-- Reference copy only. The database is built by Alembic: `alembic upgrade head`
-- runs migrations/versions/0001_initial_schema.py, which holds these same statements
-- (tests/test_scripts.py checks the two stay identical). Later schema changes go in
-- new Alembic migrations; update this file to match.
--
-- Tables from migration 0002 (tasks) follow the indexes.
-- Migration 0001 also sets the database's default time zone to Asia/Kolkata.

CREATE TABLE users (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    phone TEXT,
    email TEXT,
    address TEXT,
    role TEXT NOT NULL CHECK (role IN ('admin', 'staff', 'customer')),
    active INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE cattle (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tag_no TEXT NOT NULL UNIQUE,
    name TEXT,
    species TEXT NOT NULL DEFAULT 'Cow',
    breed TEXT,
    sex TEXT NOT NULL CHECK (sex IN ('Female', 'Male')),
    dob DATE,
    color TEXT,
    weight_kg NUMERIC(10,2),
    source TEXT DEFAULT 'Born on farm',
    purchase_date DATE,
    purchase_price NUMERIC(12,2),
    dam_id INTEGER REFERENCES cattle(id) ON DELETE SET NULL,
    sire TEXT,
    status TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'Sold', 'Dead')),
    photo TEXT,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE health_records (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    kind TEXT NOT NULL,
    diagnosis TEXT,
    treatment TEXT,
    vet_name TEXT,
    cost NUMERIC(12,2) DEFAULT 0,
    notes TEXT
);

CREATE TABLE vaccinations (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE,
    date_given DATE NOT NULL,
    vaccine TEXT NOT NULL,
    dose TEXT,
    next_due DATE,
    given_by TEXT,
    cost NUMERIC(12,2) DEFAULT 0,
    notes TEXT
);

CREATE TABLE feedings (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    feed_type TEXT NOT NULL,
    quantity_kg NUMERIC(10,2) NOT NULL,
    cost NUMERIC(12,2) DEFAULT 0,
    notes TEXT
);

CREATE TABLE breedings (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    method TEXT NOT NULL,
    bull_or_semen TEXT,
    technician TEXT,
    pregnancy TEXT NOT NULL DEFAULT 'Pending',
    expected_calving DATE,
    actual_calving DATE,
    calf_tag TEXT,
    notes TEXT
);

CREATE TABLE milk_records (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    session TEXT NOT NULL,
    litres NUMERIC(10,2) NOT NULL,
    notes TEXT
);

CREATE TABLE products (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT,
    price NUMERIC(12,2) NOT NULL,
    unit TEXT NOT NULL,
    stock NUMERIC(10,2) NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE orders (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    status TEXT NOT NULL DEFAULT 'Pending',
    total NUMERIC(12,2) NOT NULL,
    phone TEXT,
    address TEXT,
    notes TEXT
);

CREATE TABLE order_items (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    price NUMERIC(12,2) NOT NULL,
    qty NUMERIC(10,2) NOT NULL
);

CREATE INDEX idx_health_cattle_date ON health_records (cattle_id, date);
CREATE INDEX idx_vacc_cattle_date ON vaccinations (cattle_id, date_given);
CREATE INDEX idx_feed_cattle_date ON feedings (cattle_id, date);
CREATE INDEX idx_breed_cattle_date ON breedings (cattle_id, date);
CREATE INDEX idx_milk_cattle_date ON milk_records (cattle_id, date);
CREATE INDEX idx_milk_date ON milk_records (date);
CREATE INDEX idx_vacc_due ON vaccinations (next_due);
CREATE INDEX idx_orders_status ON orders (status);
CREATE INDEX idx_orders_user ON orders (user_id);
CREATE INDEX idx_order_items_order ON order_items (order_id);
CREATE INDEX idx_cattle_dam ON cattle (dam_id);

-- Migration 0002: scheduled tasks

CREATE TABLE tasks (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('health', 'vaccinations', 'feeding', 'breeding', 'milk', 'havan', 'other')),
    item TEXT,
    due_date DATE NOT NULL,
    repeat TEXT NOT NULL DEFAULT 'none' CHECK (repeat IN ('none', 'daily', 'weekly', 'monthly', 'yearly')),
    all_animals INTEGER NOT NULL DEFAULT 0,
    assigned_to INTEGER REFERENCES users(id) ON DELETE SET NULL,
    notes TEXT,
    status TEXT NOT NULL DEFAULT 'Open' CHECK (status IN ('Open', 'Done')),
    done_at TIMESTAMPTZ,
    done_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE task_animals (
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    cattle_id INTEGER NOT NULL REFERENCES cattle(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, cattle_id)
);

CREATE INDEX idx_tasks_status_due ON tasks (status, due_date);
CREATE INDEX idx_tasks_assigned ON tasks (assigned_to);
CREATE INDEX idx_task_animals_cattle ON task_animals (cattle_id);

-- Migration 0003: remembered translations of text people type
CREATE TABLE text_translations (
    source TEXT NOT NULL,
    lang TEXT NOT NULL,
    translated TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (source, lang)
);

-- Migration 0004: city and pincode of every account (customers are filtered and sorted by them)
ALTER TABLE users ADD COLUMN city TEXT;
ALTER TABLE users ADD COLUMN pincode TEXT CHECK (pincode ~ '^[1-9][0-9]{5}$');
CREATE INDEX idx_users_city ON users (lower(city));
CREATE INDEX idx_users_pincode ON users (pincode);

-- Migration 0005: the expected delivery date given when an order is confirmed
ALTER TABLE orders ADD COLUMN expected_delivery DATE;

-- Migration 0006: home delivery. settings holds single choices the owner makes
ALTER TABLE orders ADD COLUMN delivery_unavailable INTEGER NOT NULL DEFAULT 0;
CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Migration 0007: answers to the breeding reminders (services/breeding.py works out the reminders),
-- and the Genetics box of the cattle register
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

-- Migration 0008: task review. The admin assigns, staff submit, the admin approves (Done) or sends back (Rework);
-- task_events keeps every step. (The migration also moves existing tasks: done ones count as approved.)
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
ALTER TABLE tasks ADD CONSTRAINT tasks_status_check CHECK (status IN ('Unassigned', 'Assigned', 'Submitted', 'Rework', 'Done'));

-- Migration 0009: each animal's birth nakshatra, as a fixed English key (services/nakshatra.py has the list and
-- the Marathi names). The migration also fills it in for animals that already have a birth date.
ALTER TABLE cattle ADD COLUMN nakshatra TEXT CHECK (nakshatra IN ('ashwini', 'bharani', 'krittika', 'rohini',
    'mrigashira', 'ardra', 'punarvasu', 'pushya', 'ashlesha', 'magha', 'purva_phalguni', 'uttara_phalguni', 'hasta',
    'chitra', 'swati', 'vishakha', 'anuradha', 'jyeshtha', 'mula', 'purva_ashadha', 'uttara_ashadha', 'shravana',
    'dhanishta', 'shatabhisha', 'purva_bhadrapada', 'uttara_bhadrapada', 'revati'));

-- Migration 0010: milk subscriptions. Each subscription's quantity and frequency are in milk_subscription_terms,
-- one row per change, so a change from a chosen date keeps the old terms for the days before it.
-- Deliveries are billed by default (services/milk.py and settle_deliveries in app.py); staff mark exceptions.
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

-- Migration 0011: one milk record per animal, day and session (the app checks too; the index catches two saves at
-- once). text_translations: lang 'mr' is a meaning translation, 'mr-name' a name written by sound in Marathi
-- letters; manual marks an admin's correction, which automatic saves never overwrite.
CREATE UNIQUE INDEX milk_records_one_per_session ON milk_records (cattle_id, date, session);
ALTER TABLE text_translations ADD COLUMN manual BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE text_translations ADD COLUMN updated_by INTEGER REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE text_translations ADD COLUMN updated_at TIMESTAMPTZ;

-- Migration 0012: a payment is saved once. Each payment form carries a one-time request id; the same form sent
-- twice (double click, retry, Back and send again) saves one payment. Nullable: older rows and code that doesn't
-- name the column are unaffected (a unique index allows any number of NULLs).
ALTER TABLE milk_payments ADD COLUMN request_id TEXT;
CREATE UNIQUE INDEX milk_payments_one_per_request ON milk_payments (request_id);

-- Migration 0013: milk ordered once or by subscription, approved by the owner before anything counts. A Waiting or
-- Rejected subscription is saved as Stopped, ending before its first day, so older code neither delivers nor bills it.
-- A rejected order is Cancelled with the rejected mark, which counts only while it is Cancelled. farm_pickup: the
-- customer collects the whole order, on expected_delivery between collect_from and collect_to. plan_before: the plan
-- when the customer asked, always as litres|frequency|weekdays|slot|status, like 1.5|weekdays|0,3|Evening|Active.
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
    CHECK ((collect_from IS NULL) = (collect_to IS NULL) AND (collect_from IS NULL OR collect_to > collect_from));

-- Migration 0014: room for the client's own Excel files. cattle.other_name: a second name the farm uses; birth_time:
-- as the client writes it, sometimes a range; left_on, left_note: date and note of sale or death. health_records.date_to:
-- medicine given from date to date_to. milk_records.litres to 3 decimals. heats: one per animal and day. calvings:
-- deliveries and abortions, also without a service record (twins possible, so not unique). animal_names: which animal
-- a name in the client's files means. import_files: the uploaded file between preview and confirm.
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
);
