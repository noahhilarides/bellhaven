"""Pulls every Bellhaven community from the website."""
import html
import re
from urllib.parse import urljoin, urlparse

import crm


def text(fragment):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def parse_community(path, page):
    name = re.search(r"<h1>(.*?)</h1>", page, re.S)
    fields = dict(re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", page, re.S))
    address = re.match(r"(.*?)<br\s*/?>\s*(.*?),\s*([A-Z]{2})\s+(\d{5})",
                       fields.get("Address", "").strip(), re.S)
    if not name or not address:
        raise RuntimeError("Page layout changed, could not read " + path)
    return {
        "name": text(name.group(1)),
        "street": text(address.group(1)),
        "city": text(address.group(2)),
        "state": address.group(3),
        "zip": address.group(4),
        "care": [text(c) for c in re.findall(r'class="badge">(.*?)</span>', fields.get("Care Offerings", ""))],
        "phone": text(fields.get("Phone", "")),
        "administrator": text(fields.get("Administrator", "")),
        "url": crm.BASE + path,
    }


def scrape():
    """Follow every internal link from the home page.

    Why not just read the directory? At least one community is announced on the
    home page and is missing from the paginated directory.
    """
    queue, seen, communities, listed = ["/"], set(), [], 0
    while queue:
        path = queue.pop(0)
        if path in seen:
            continue
        seen.add(path)
        page = crm.request("GET", path, auth=False)
        count = re.search(r"(\d+) communities listed", page)
        if count:
            listed = int(count.group(1))
        if path.startswith("/communities/"):
            communities.append(parse_community(path, page))
        for link in re.findall(r'href="([^"]+)"', page):
            parts = urlparse(urljoin(crm.BASE + path, html.unescape(link)))
            target = parts.path + ("?" + parts.query if parts.query else "")
            if parts.netloc == urlparse(crm.BASE).netloc and (target == "/about" or target.startswith("/communities")):
                queue.append(target)
    # Safety stop: a half-loaded site must not flag real accounts as "gone".
    if not communities or len(communities) < listed:
        raise RuntimeError("Only found %d of %d communities. Stopping." % (len(communities), listed))
    return communities
