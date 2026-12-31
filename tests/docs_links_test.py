"""Check local README and guide links, including both GitHub logo variants."""
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

root = Path(__file__).resolve().parents[1]
pages = [root / "README.md", root / "docs/README.md",
         root / "docs/control-center/README.md", *sorted((root / "docs/guides").glob("*.md"))]
missing = []
for page in pages:
    text = page.read_text()
    links = re.findall(r'\]\(([^)]+)\)|(?:src|srcset)="([^"]+)"', text)
    for markdown, html in links:
        url = urlsplit(markdown or html)
        if url.scheme or url.netloc or not url.path:
            continue
        dest = (page.parent / unquote(url.path)).resolve()
        if not dest.is_relative_to(root) or not dest.exists():
            missing.append(f"{page.relative_to(root)} -> {url.path}")
if missing:
    raise SystemExit("Missing local documentation targets\n" + "\n".join(missing))
print(f"Checked local links and images in {len(pages)} documents.")
