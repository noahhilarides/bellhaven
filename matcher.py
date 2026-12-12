"""Matching and classification rules. This is the file to know for the walkthrough."""
import difflib
import json
import re

PARENT_NAME = "Bellhaven Senior Living (Parent Account)"

CARE_TYPES = {
    "Assisted Living": "Assisted Living",
    "Memory Support": "Memory Care",
    "Short-Term Rehabilitation & Nursing": "Skilled Nursing",
}

STREET_WORDS = {
    "street": "st", "road": "rd", "avenue": "ave", "drive": "dr", "lane": "ln",
    "boulevard": "blvd", "pk": "pike", "north": "n", "south": "s", "east": "e",
    "west": "w", "northwest": "nw", "northeast": "ne",
}


def norm_street(street):
    words = re.sub(r"[^a-z0-9 ]", " ", (street or "").lower()).split()
    return " ".join(STREET_WORDS.get(w, w) for w in words)


def norm_name(name):
    value = (name or "").lower().replace("&", " and ").replace("health care", "healthcare")
    value = value.replace("rehabilitation", "rehab").replace("centre", "center")
    return " ".join(w for w in re.sub(r"[^a-z0-9 ]", " ", value).split() if w != "the")


def digits(phone):
    return re.sub(r"\D", "", phone or "")


def same_town(account, loc):
    return ((account.get("billing_city") or "").lower() == loc["city"].lower()
            and account.get("billing_state") == loc["state"])


def must_preserve(account):
    """Billing SOP: revenue history AND money still owed means never change the parent."""
    return (account.get("lifetime_revenue") or 0) > 0 and (account.get("outstanding_ar") or 0) > 0


def retired(account):
    """Already handled: marked as a duplicate, or replaced by a change of ownership."""
    return bool(account.get("duplicate_of_account") or account.get("chow_current_account"))


def match_reasons(account, loc):
    """Why this account is the same building as this website location. Empty means it is not."""
    if not same_town(account, loc):
        return []
    street = norm_street(account.get("billing_street")) == norm_street(loc["street"])
    name = norm_name(account.get("name")) == norm_name(loc["name"])
    phone = digits(account.get("phone")) == digits(loc["phone"]) != ""
    if not (street or name or phone):
        return []
    labels = [(street, "same street address"), (name, "same name"), (phone, "same phone")]
    return ["same city and state"] + [label for hit, label in labels if hit]


def admin_is_contact(account_id, loc, contacts):
    parts = loc["administrator"].lower().split()
    return bool(parts) and any(
        all(p in json.dumps(c).lower() for p in parts)
        for c in contacts if c.get("account_id") == account_id)


def rank(account, loc, parent_id, contacts):
    """Sort key for picking the surviving record. Earlier items matter more."""
    mine = [c for c in contacts if c.get("account_id") == account["account_id"]]
    return (
        account.get("parent_id") == parent_id,
        must_preserve(account),
        (account.get("lifetime_revenue") or 0) > 0,
        admin_is_contact(account["account_id"], loc, contacts),
        digits(account.get("phone")) == digits(loc["phone"]),
        len(mine),
        difflib.SequenceMatcher(None, norm_name(account.get("name")), norm_name(loc["name"])).ratio(),
        account["account_id"],
    )


def snapshot(account, contacts):
    keys = ["account_id", "name", "parent_name", "billing_street", "billing_city", "billing_state",
            "billing_zip", "care_type", "status", "phone", "lifetime_revenue", "outstanding_ar", "note"]
    out = {k: account.get(k) for k in keys}
    out["contacts"] = sum(1 for c in contacts if c.get("account_id") == account["account_id"])
    return out


def new_account_fields(loc, parent_id, note):
    return {
        "name": loc["name"], "parent_id": parent_id, "billing_street": loc["street"],
        "billing_city": loc["city"], "billing_state": loc["state"], "billing_zip": loc["zip"],
        "care_type": CARE_TYPES[loc["care"][0]], "phone": loc["phone"], "status": "Active", "note": note,
    }


def proposal(kind, key, title, why, actions, loc=None, accounts=(), contacts=(), confidence="high", caution=""):
    return {
        "key": key, "kind": kind, "title": title, "why": why, "actions": actions,
        "location": loc, "accounts": [snapshot(a, contacts) for a in accounts],
        "confidence": confidence, "caution": caution,
    }


def classify(locations, accounts, contacts):
    """Returns (proposals, matches_that_need_no_change)."""
    parent_id = next(a["account_id"] for a in accounts if a["name"] == PARENT_NAME)
    facilities = [a for a in accounts if "(Parent Account)" not in a["name"] and not retired(a)]
    proposals, clean, claimed = [], [], set()

    for loc in locations:
        found = [a for a in facilities if match_reasons(a, loc)]
        claimed.update(a["account_id"] for a in found)
        where = "%s, %s, %s %s" % (loc["street"], loc["city"], loc["state"], loc["zip"])
        loc_key = "%s|%s|%s" % (norm_street(loc["street"]), loc["city"].lower(), loc["state"])

        if not found:
            nearby = [a for a in facilities if same_town(a, loc)]
            proposals.append(proposal(
                "New account", "create|" + loc_key, "Create " + loc["name"],
                "On the website, but no CRM account matches by street, name or phone in this city.",
                [{"op": "create", "fields": new_account_fields(
                    loc, parent_id, "Created from the Bellhaven website listing.")}],
                loc, nearby, contacts,
                confidence="medium" if nearby else "high",
                caution="Other accounts exist in this city (shown below). None share the street, name "
                        "or phone, so they were not treated as this facility." if nearby else ""))
            continue

        found.sort(key=lambda a: rank(a, loc, parent_id, contacts), reverse=True)
        best, extras = found[0], found[1:]
        reasons = ", ".join(match_reasons(best, loc))
        bid = best["account_id"]

        changes = {}
        if norm_name(best["name"]) != norm_name(loc["name"]):
            changes["name"] = loc["name"]
        if (best.get("billing_zip") or "") != loc["zip"]:
            changes["billing_zip"] = loc["zip"]
        old = ", ".join("%s was '%s'" % (k, best.get(k)) for k in changes)
        move = best.get("parent_id") != parent_id

        # Which record survives is a judgment call when nothing links one of them to Bellhaven.
        weak = bool(extras) and move
        caution = ("Several records share this address and none is under Bellhaven. Check the survivor "
                   "choice below before approving.") if weak else ""

        if move and must_preserve(best):
            note = "Change of ownership: replaces account %s (billing history kept there)." % bid
            proposals.append(proposal(
                "Change of ownership", "chow|%s|%s" % (bid, parent_id),
                "CHOW: new account for " + loc["name"],
                "Same building (%s) under the wrong parent. It has revenue $%s and open AR $%s, so the "
                "billing SOP says leave it untouched, create a new account and link the old one to it."
                % (reasons, best.get("lifetime_revenue"), best.get("outstanding_ar")),
                [{"op": "chow_create", "old_id": bid, "fields": new_account_fields(loc, parent_id, note)}],
                loc, [best], contacts))
        elif move:
            fields = dict(changes, parent_id=parent_id)
            proposals.append(proposal(
                "Wrong parent", "move|%s|%s" % (bid, json.dumps(fields, sort_keys=True)),
                "Move '%s' under Bellhaven" % best["name"],
                "Same building (%s). Revenue $%s, open AR $%s: the billing SOP allows re-parenting this "
                "account directly." % (reasons, best.get("lifetime_revenue"), best.get("outstanding_ar")),
                [{"op": "update", "id": bid, "fields": fields,
                  "note": "Re-parented to Bellhaven per website. %s" % old}],
                loc, found, contacts, confidence="medium" if weak else "high", caution=caution))
        elif changes:
            proposals.append(proposal(
                "Outdated details", "fix|%s|%s" % (bid, json.dumps(changes, sort_keys=True)),
                "Update '%s' to match the website" % best["name"],
                "Confident match (%s), but %s." % (reasons, old),
                [{"op": "update", "id": bid, "fields": changes, "note": "Updated from website. %s" % old}],
                loc, [best], contacts))
        else:
            clean.append({"location": loc["name"], "address": where, "account": best["name"], "id": bid})

        if norm_street(best.get("billing_street")) != norm_street(loc["street"]) and not move:
            po_box = (best.get("billing_street") or "").lower().startswith("po box")
            proposals.append(proposal(
                "Address mismatch", "street|%s|%s" % (bid, norm_street(loc["street"])),
                "Billing street of '%s' differs from the website" % best["name"],
                "CRM billing street is '%s'. Website street is '%s'." % (best.get("billing_street"), loc["street"]),
                [{"op": "update", "id": bid, "fields": {"billing_street": loc["street"]},
                  "note": "Billing street was '%s'." % best.get("billing_street")}],
                loc, [best], contacts, confidence="low",
                caution="A PO Box can be a valid billing mailing address. Approve only if the billing "
                        "address should be the physical one." if po_box else ""))

        for extra in extras:
            proposals.append(proposal(
                "Duplicate", "dup|%s|%s" % (extra["account_id"], bid),
                "Mark '%s' as a duplicate of '%s'" % (extra["name"], best["name"]),
                "Both records are for %s (%s). The survivor is the first record shown: ranked by Bellhaven "
                "parent, billing history, administrator in contacts, phone, contact count, then name."
                % (where, ", ".join(match_reasons(extra, loc))),
                [{"op": "update", "id": extra["account_id"],
                  "fields": {"duplicate_of_account": bid, "status": "Inactive"},
                  "note": "Duplicate of %s." % bid}],
                loc, [best, extra], contacts, confidence="medium" if weak else "high",
                caution=("This copy has billing history. Confirm with billing." if
                         (extra.get("lifetime_revenue") or 0) > 0 else caution)))

    # Bellhaven accounts that the website no longer lists
    for account in facilities:
        aid = account["account_id"]
        if account.get("parent_id") != parent_id or aid in claimed or account.get("status") != "Active":
            continue
        successors = [a for a in facilities
                      if a["account_id"] != aid and a.get("parent_id") not in (None, "", parent_id)
                      and norm_street(a.get("billing_street")) == norm_street(account.get("billing_street"))
                      and a.get("billing_city") == account.get("billing_city")
                      and a.get("billing_state") == account.get("billing_state")]
        if len(successors) == 1:
            new = successors[0]
            if must_preserve(account):
                actions = [{"op": "update", "id": aid, "fields": {"chow_current_account": new["account_id"]}}]
                why = ("Not on the website, and %s has an account at the same address. Revenue and open AR "
                       "exist, so the old account stays as it is and only gets linked to the new owner's "
                       "existing account." % new.get("parent_name"))
            else:
                actions = [{"op": "update", "id": aid,
                            "fields": {"duplicate_of_account": new["account_id"], "status": "Inactive"},
                            "note": "No longer Bellhaven. Current record: %s." % new["account_id"]}]
                why = "Not on the website, and another operator already has an account at this address."
            proposals.append(proposal(
                "Sold to another operator", "sold|%s|%s" % (aid, new["account_id"]),
                "'%s' now belongs to %s" % (account["name"], new.get("parent_name")),
                why, actions, None, [account, new], contacts, confidence="medium"))
        else:
            proposals.append(proposal(
                "Not on website", "missing|" + aid, "Flag '%s' for review" % account["name"],
                "Under Bellhaven in the CRM but not on the website. No evidence of a new owner, so flag it "
                "instead of guessing.",
                [{"op": "update", "id": aid, "fields": {"status": "Needs Review"},
                  "note": "Not listed on the Bellhaven website. Confirm ownership."}],
                None, [account], contacts, confidence="medium"))
    return proposals, clean
