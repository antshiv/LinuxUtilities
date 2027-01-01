import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from forge_sync import git, sync


class Replication(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name)
        self.repo, self.copy, self.peer, self.cache = [root / k for k in ("a", "b", "c", "d")]
        self.repo.mkdir()
        self.peer.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.peer, "init", "-q", "--bare", "-b", "main")
        self.commit("one")
        git(self.repo, "branch", "topic")
        git(self.repo, "tag", "v1")
        self.client = dict(primary=str(self.repo), fallback=str(self.peer))
        self.relay = dict(primary=str(self.repo), replica=str(self.peer))

    def commit(self, msg):
        git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "--allow-empty", "-qm", msg)
        return git(self.repo, "rev-parse", "HEAD")

    def test_peer_and_travel(self):
        self.assertEqual(sync(self.copy, self.relay)["updated"], 3)
        self.assertEqual(sync(self.copy, self.relay)["updated"], 0)
        self.assertEqual(git(self.peer, "rev-parse", "v1"), git(self.repo, "rev-parse", "topic"))
        latest = self.commit("two")
        sync(self.cache, self.client)
        self.repo.rename(self.repo.with_name("offline"))
        self.assertEqual(sync(self.cache, self.client)["source"], "fallback")
        self.assertEqual(git(self.cache, "rev-parse", "main"), latest)

    def test_divergence_is_preserved(self):
        sync(self.copy, self.relay)
        a = self.commit("a")
        sync(self.copy, self.relay)
        git(self.repo, "checkout", "-q", "-B", "main", "v1")
        self.commit("b")
        with self.assertRaises(subprocess.CalledProcessError):
            sync(self.copy, self.relay)
        self.assertEqual(git(self.peer, "rev-parse", "main"), a)

    def test_device_upload_is_scoped(self):
        git(self.repo, "branch", "travel/t14/work")
        git(self.repo, "branch", "travel/other/work")
        sync(self.copy, self.relay)
        git(self.peer, "branch", "-D", "travel/t14/work", "travel/other/work")
        self.commit("local-only")
        sync(self.cache, dict(primary=str(self.peer), device="t14", workspace=str(self.repo)))
        self.assertEqual(git(self.peer, "rev-parse", "travel/t14/work"), git(self.repo, "rev-parse", "v1"))
        self.assertNotEqual(git(self.peer, "rev-parse", "main"), git(self.repo, "rev-parse", "main"))
        self.assertFalse(git(self.peer, "branch", "--list", "travel/other/work"))

    def test_release_only(self):
        sync(self.copy, dict(primary=str(self.peer), upstream=str(self.repo)))
        self.assertEqual(git(self.peer, "branch", "--format=%(refname)"), "refs/heads/main")

    def test_never_modify_worktree(self):
        with self.assertRaises(ValueError):
            sync(self.repo, self.client)


if __name__ == "__main__":
    unittest.main()
