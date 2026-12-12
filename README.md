# Bellhaven ownership sync

Built with Claude (AI). Python standard library only.

## Run it
    python3 pipeline.py    # scrape, match, queue proposals (no CRM writes)
    python3 review.py      # open http://127.0.0.1:8000 and approve or reject
Schedule: see crontab.txt (daily at 6 AM). Token: token.txt or BELLHAVEN_TOKEN.

## Files
- scraper.py   follows every site link, stops if fewer communities than the directory claims
- matcher.py   all matching and classification rules, including the billing SOP
- pipeline.py  daily run and the decision log (state.db)
- review.py    local review app
- apply.py     the only code that writes, and only for an approved item

## Matching
A CRM account matches a location if city and state agree AND at least one of street
(normalized), name (normalized) or phone agrees. City is required because the same
names appear in different places (Amberly Manor, Carlisle vs New Carlisle).

## Judgment calls
- Billing SOP: revenue > 0 and open AR > 0 means the parent never changes. A new account
  is created and only chow_current_account is set on the old one (not even a note).
- Sold facilities: if the new operator already has an account at that address, link to it
  instead of creating a second one.
- Not on the website and no new owner found: mark Needs Review. Do not guess.
- Duplicates: survivor ranked by Bellhaven parent, billing history, website administrator
  found in contacts, phone, contact count, name similarity. Losers get duplicate_of_account
  and Inactive.
- Phone differences are shown as evidence but not changed: the task did not ask for it and
  there is no way to tell which number is right.
- Care type: the CRM holds one value, so no change if it is one of the listed offerings.
- Billing street that differs (PO Box) is a separate low confidence item for a human.

## Re-run safety
Decisions are stored by a stable key, so decided items are not proposed again. Accounts
already marked duplicate or CHOW are ignored. Creating checks for an existing account
first. Writes are read back to confirm they saved.

## Limits and next steps
- Contacts are not moved from duplicate or old CHOW accounts.
- state.db must stay with the app; a hosted schedule would need a shared database.
- The parsers depend on the current page layout and stop loudly if it changes.

## Time spent
2 1/2 hours
