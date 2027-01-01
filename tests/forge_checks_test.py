import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from forge_checks import eligible, identity, jobs_for, JOBS


class Preflight(unittest.TestCase):
    def setUp(self):
        self.repo = "dev/engine"
        self.pr = dict(number=7, body="review", user=dict(login="dev"),
                       base=dict(ref="main", sha="1" * 40),
                       head=dict(ref="lab/test", repo=dict(full_name=self.repo), sha="2" * 40))

    def test_only_selected_private_branches(self):
        self.assertTrue(eligible(self.pr, self.repo, "dev"))
        self.assertFalse(eligible(self.pr, self.repo, "other"))
        self.assertFalse(eligible(self.pr, "other/fork", "dev"))
        for field, value in (("ref", "feature/foo"), ("repo", None), ("sha", "HEAD")):
            pr = dict(self.pr, head=dict(self.pr["head"], **{field: value}))
            self.assertFalse(eligible(pr, self.repo, "dev"))

    def test_only_server_stage_adds_native_checks(self):
        self.assertEqual(jobs_for(self.pr), JOBS)
        self.pr["base"]["ref"] = "staging/native-server"
        self.assertTrue(eligible(self.pr, self.repo, "dev"))
        self.assertEqual(jobs_for(self.pr), JOBS + ("native-server",))
        self.pr["base"]["ref"] = "staging/other"
        self.assertFalse(eligible(self.pr, self.repo, "dev"))

    def test_compiler_stage_has_dedicated_required_regression(self):
        key = identity(self.pr, "compiler", "policy")
        self.pr["base"]["ref"] = "staging/compiler-integrity"
        self.assertTrue(eligible(self.pr, self.repo, "dev"))
        self.assertEqual(jobs_for(self.pr), JOBS + ("generated-prefill",))
        self.assertNotEqual(key, identity(self.pr, "compiler", "policy"))

    def test_body_only_invalidates_boundary(self):
        revised = dict(self.pr, body="updated")
        self.assertEqual([job for job in JOBS if identity(self.pr, job, "a") !=
                          identity(revised, job, "a")], ["boundary"])

    def test_base_head_and_policy_invalidate_every_job(self):
        for job in JOBS:
            key = identity(self.pr, job, "a")
            self.assertNotEqual(key, identity(self.pr, job, "b"))
            for ref in ("base", "head"):
                moved = dict(self.pr, **{ref: dict(self.pr[ref], sha="3" * 40)})
                self.assertNotEqual(key, identity(moved, job, "a"))


if __name__ == "__main__":
    unittest.main()
