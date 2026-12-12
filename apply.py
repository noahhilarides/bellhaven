"""Writes ONE approved proposal to the CRM. Only the review app calls this."""
import crm
import matcher


def verify(account_id, fields):
    saved = crm.get_account(account_id)
    for key, value in fields.items():
        if saved.get(key) != value:
            raise RuntimeError("CRM did not save %s on %s" % (key, account_id))


def update(account_id, fields, note=None):
    current = crm.get_account(account_id)
    # Check the billing SOP again against live numbers, not the numbers from this morning.
    if "parent_id" in fields and current.get("parent_id") != fields["parent_id"] and matcher.must_preserve(current):
        raise RuntimeError("This account now has revenue and open AR. Run the pipeline again.")
    body = dict(fields)
    if note and note not in (current.get("note") or ""):
        body["note"] = ((current.get("note") or "") + " " + note).strip()
    crm.update_account(account_id, body)
    verify(account_id, fields)


def create(fields):
    """Safe to retry: reuse an account already created for this address under this parent."""
    for a in crm.list_all("accounts"):
        if (a.get("parent_id") == fields["parent_id"] and not matcher.retired(a)
                and a.get("billing_city") == fields["billing_city"]
                and matcher.norm_street(a.get("billing_street")) == matcher.norm_street(fields["billing_street"])):
            return a["account_id"]
    new_id = crm.create_account(fields)["account_id"]
    verify(new_id, {"parent_id": fields["parent_id"], "name": fields["name"]})
    return new_id


def apply(proposal):
    for action in proposal["actions"]:
        if action["op"] == "create":
            create(action["fields"])
        elif action["op"] == "chow_create":
            new_id = create(action["fields"])
            # The old account gets this one field and nothing else (no note, no parent change).
            update(action["old_id"], {"chow_current_account": new_id})
        else:
            update(action["id"], action["fields"], action.get("note"))
