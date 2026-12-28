"""Task review: the admin assigns a task to a staff member, they submit it, the admin approves it or sends it
back with a remark, and they submit again until it is approved.

    Unassigned (to assign) --assign--> Assigned --submit--> Submitted --approve--> Done
                                                               |  ^
                                                        rework v  | submit
                                                              Rework

Only the admin creates, edits, assigns, deletes and reviews; only the assigned staff member submits. A task is
Done only once approved, and overdue while its date has passed and it is not Done. Every step is kept in
task_events (create, assign, submit, rework with the remark, approve).

No database access here: app.py does the queries and calls these rules. Labels are translated in i18n.MR.
"""
UNASSIGNED, ASSIGNED, SUBMITTED, REWORK, DONE = "Unassigned", "Assigned", "Submitted", "Rework", "Done"
OPEN = (UNASSIGNED, ASSIGNED, SUBMITTED, REWORK)  # everything not yet approved
STATUS_LABELS = {UNASSIGNED: "To assign", ASSIGNED: "Assigned", SUBMITTED: "Submitted for review",
                 REWORK: "Needs rework", DONE: "Done"}
STATUS_BADGES = {UNASSIGNED: "warn", ASSIGNED: "", SUBMITTED: "new", REWORK: "bad", DONE: "ok"}

# the admin's tabs on the Tasks page, in order: URL value -> status (None: every task)
ADMIN_TABS = {"to_assign": UNASSIGNED, "assigned": ASSIGNED, "submitted": SUBMITTED, "rework": REWORK, "done": DONE,
              "all": None}
DEFAULT_TAB = "submitted"
# with no ?tab=, the admin's page opens on the first of these that has tasks (work waiting), else on DEFAULT_TAB
WORK_TABS = ("submitted", "to_assign", "rework", "assigned")


def first_tab_with_work(counts):
    """The tab to open when none is asked for. counts: {status: number of tasks}."""
    return next((tab for tab in WORK_TABS if counts.get(ADMIN_TABS[tab])), DEFAULT_TAB)

# the history of a task (task_events.action), as shown
ACTIONS = {"create": "Created", "assign": "Assigned", "submit": "Submitted", "rework": "Sent back for rework",
           "approve": "Approved"}


def can_submit(t, user):
    """Only the staff member the task is assigned to, and only while it is theirs to do."""
    return (user is not None and user["role"] == "staff" and t["assigned_to"] == user["id"]
            and t["status"] in (ASSIGNED, REWORK))


def can_review(t, user):
    """The admin approves or sends back a submitted task."""
    return user is not None and user["role"] == "admin" and t["status"] == SUBMITTED


def can_edit(t, user):
    """The admin edits, assigns and reassigns any task not yet approved."""
    return user is not None and user["role"] == "admin" and t["status"] != DONE


def is_overdue(t, today):
    return t["status"] != DONE and t["due_date"] < today


def status_after_assignment(status, assignee):
    """The status once the task's assignee is set (or cleared) by the admin.

    A task nobody has is To assign. A new or unassigned task becomes Assigned when someone gets it. A task sent
    back for rework stays in Rework with its new owner (they see the remark), and goes to To assign when nobody
    has it. A submitted task stays in the review whoever has it: the admin can still approve it."""
    if status in (SUBMITTED, DONE):
        return status
    if not assignee:
        return UNASSIGNED
    return REWORK if status == REWORK else ASSIGNED
