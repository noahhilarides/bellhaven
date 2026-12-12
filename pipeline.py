"""Daily run: scrape, match, queue new proposals. It never writes to the CRM."""
import json
import os
import sqlite3
from datetime import datetime

import crm
import matcher
import scraper

DB = os.environ.get("BELLHAVEN_DB", os.path.join(crm.HERE, "state.db"))


def connect():
    db = sqlite3.connect(DB, timeout=30)
    db.execute("CREATE TABLE IF NOT EXISTS proposals (key TEXT PRIMARY KEY, status TEXT, data TEXT, decided TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, data TEXT)")
    return db


def run():
    locations = scraper.scrape()
    accounts = crm.list_all("accounts")
    contacts = crm.list_all("contacts")
    proposals, clean = matcher.classify(locations, accounts, contacts)

    db = connect()
    with db:
        # Pending items are rebuilt each run. Approved and rejected ones are kept forever.
        db.execute("DELETE FROM proposals WHERE status = 'pending'")
        added = 0
        for p in proposals:
            added += db.execute("INSERT OR IGNORE INTO proposals VALUES (?, 'pending', ?, NULL)",
                                (p["key"], json.dumps(p))).rowcount
        summary = {"ran": datetime.now().strftime("%Y-%m-%d %H:%M"), "locations": len(locations),
                   "clean": clean, "scraped": locations}
        db.execute("INSERT OR REPLACE INTO meta VALUES ('last_run', ?)", (json.dumps(summary),))
    db.close()
    print("%s: %d locations, %d accounts, %d clean matches, %d proposals waiting"
          % (summary["ran"], len(locations), len(accounts), len(clean), added))


if __name__ == "__main__":
    run()
