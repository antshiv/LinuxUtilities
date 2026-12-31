"""Keep guides paired with published HTML while allowing repository indexes."""
import subprocess
import sys
from pathlib import PurePosixPath

INDEXES = {"README.md", "docs/README.md"}
# These six guides were split from the original README. Treat them as existing
# guides only during the migration, when the published guide index is added.
README_SPLIT = {
    f"docs/guides/{topic}.md"
    for topic in ("awesome", "commands", "desktop", "development", "presenting", "voice")
}


def documentation(path):
    p = PurePosixPath(path)
    return p.suffix.lower() == ".md" and (
        path.startswith("docs/")
        or (len(p.parts) == 1 and p.name not in {"AGENTS.md", "SKILL.md"})
    )


def changed_files(base):
    raw = subprocess.check_output([
        "git", "diff", "--find-renames", "--name-status", "-z", base, "HEAD"
    ])
    return parse_changes(raw)


def parse_changes(raw):
    fields = iter(raw.decode(errors="surrogateescape").split("\0")[:-1])
    changes = []
    for status in fields:
        path = next(fields)
        if status.startswith("R"):
            old, path = path, next(fields)
            # A guide moved within the docs is still an edit. Moving an
            # unrelated file into docs must not bypass the new-guide check.
            status = "M" if documentation(old) and old not in INDEXES else "A"
        changes.append((status, path))
    return changes


def violations(changes):
    html = any(s != "D" and p.startswith("docs/_pages/") and p.endswith(".html")
               for s, p in changes)
    splitting = ("M", "README.md") in changes and ("A", "docs/_pages/guides.html") in changes
    errors = []
    for status, path in changes:
        if status == "D" or path in INDEXES or not documentation(path):
            continue
        if status == "A" and not (splitting and path in README_SPLIT):
            errors.append(f"{path}: write new documentation in docs/_pages/*.html")
        elif not html:
            errors.append(f"{path}: existing guide edits require a published HTML page update")
    return errors


if __name__ == "__main__":
    errors = violations(changed_files(sys.argv[1]))
    print("\n".join(errors) if errors else "Documentation policy passed")
    sys.exit(bool(errors))
