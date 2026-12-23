"""Check local documentation assets and fragment links without network access."""
from html.parser import HTMLParser
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "docs"

class Site(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = []
        self.copy_targets = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            assert a["id"] not in self.ids, f"Duplicate ID: {a['id']}"
            self.ids.add(a["id"])
        for key in ("href", "src"):
            if key in a:
                self.links.append(a[key])
        if "data-copy" in a:
            self.copy_targets.append(a["data-copy"])

site = Site()
site.feed((root / "index.html").read_text())
for link in site.links:
    if link.startswith("#"):
        assert link[1:] in site.ids, f"Missing fragment: {link}"
    elif not link.startswith(("https://", "http://", "mailto:")):
        assert (root / link).is_file(), f"Missing asset: {link}"
assert all(target in site.ids for target in site.copy_targets)
print(f"PASS: {len(site.links)} links and {len(site.copy_targets)} copy targets")
