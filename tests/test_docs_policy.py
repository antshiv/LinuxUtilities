import unittest
from scripts.check_docs_policy import parse_changes, violations


class DocsPolicyTests(unittest.TestCase):
    def test_new_guide_rejected_even_with_html(self):
        self.assertTrue(violations([('A', 'docs/new.md'), ('A', 'docs/_pages/new.html')]))

    def test_existing_guide_requires_html(self):
        self.assertTrue(violations([('M', 'docs/guide.md')]))
        self.assertFalse(violations([('M', 'docs/guide.md'), ('M', 'docs/_pages/guide.html')]))

    def test_other_markdown_and_deletion_allowed(self):
        self.assertFalse(violations([('A', '.github/ISSUE_TEMPLATE/bug.md'), ('A', 'AGENTS.md'), ('D', 'docs/old.md')]))

    def test_deleted_html_does_not_satisfy_policy(self):
        self.assertTrue(violations([('M', 'docs/guide.md'), ('D', 'docs/_pages/index.html')]))

    def test_only_repository_indexes_are_exempt(self):
        self.assertFalse(violations([("M", "README.md"), ("A", "docs/README.md")]))
        self.assertTrue(violations([("A", "docs/tools/README.md")]))

    def test_moved_guide_needs_html(self):
        changes = parse_changes(b"R099\0WORKFLOW.md\0docs/guides/WORKFLOW.md\0M\0README.md\0")
        self.assertTrue(violations(changes))
        self.assertFalse(violations(changes + [("M", "docs/_pages/setup.html")]))

    def test_rename_from_outside_docs_is_new(self):
        changes = parse_changes(b"R100\0tests/input.md\0docs/input.md\0M\0docs/_pages/setup.html\0")
        self.assertTrue(violations(changes))

    def test_readme_split_requires_published_index(self):
        changes = [("M", "README.md"), ("A", "docs/guides/voice.md")]
        self.assertTrue(violations(changes))
        changes.append(("A", "docs/_pages/guides.html"))
        self.assertFalse(violations(changes))
        self.assertTrue(violations(changes + [("A", "docs/guides/new.md")]))
