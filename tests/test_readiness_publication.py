"""A documentation publisher must never replace newer main commits."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/core-readiness.yml"


def git(folder, *args):
    return subprocess.check_output(["git", *args], cwd=folder, text=True).strip()


@pytest.fixture
def publish(tmp_path, monkeypatch):
    if not shutil.which("bash") or not shutil.which("git"):
        pytest.skip("The Linux publisher needs bash and git")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(key, raising=False)
    upstream = tmp_path / "origin.git"
    source = tmp_path / "source"
    git(tmp_path, "init", "--bare", "-b", "main", str(upstream))
    git(tmp_path, "init", "-b", "main", str(source))
    git(source, "config", "user.name", "Test")
    git(source, "config", "user.email", "test@example.com")
    git(source, "remote", "add", "origin", str(upstream))
    (source / "README.md").write_text("untested\n")
    git(source, "add", "README.md")
    git(source, "commit", "-m", "tested revision")
    git(source, "push", "origin", "main")
    checkout = tmp_path / "publisher"
    git(tmp_path, "clone", str(upstream), str(checkout))
    artifact = tmp_path / "readiness-publish"
    artifact.mkdir()
    (artifact / "README.md").write_text("verified\n")
    (artifact / "readiness.json").write_text("{}\n")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("TESTED_SHA", git(checkout, "rev-parse", "HEAD"))
    job = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["publish-status"]
    script = job["steps"][-1]["run"]

    def run():
        return subprocess.run(
            ["bash", "-e", "-c", script], cwd=checkout, text=True, capture_output=True
        )

    return source, upstream, run


def test_publisher_keeps_a_newer_commit_pushed_after_checkout(publish):
    source, upstream, run = publish
    (source / "README.md").write_text("newer\n")
    git(source, "commit", "-am", "newer revision")
    git(source, "push", "origin", "main")
    result = run()
    assert result.returncode == 0, result.stderr
    assert git(upstream, "rev-parse", "main") == git(source, "rev-parse", "HEAD")
    assert git(upstream, "show", "main:README.md") == "newer"


def test_publisher_pushes_the_current_status(publish):
    source, upstream, run = publish
    result = run()
    assert result.returncode == 0, result.stderr
    assert git(upstream, "rev-parse", "main^") == git(source, "rev-parse", "HEAD")
    assert git(upstream, "show", "main:README.md") == "verified"
    assert git(upstream, "show", "main:data/reports/readiness.json") == "{}"


def test_publisher_reports_push_failure_without_a_newer_commit(publish):
    source, upstream, run = publish
    git(upstream, "config", "receive.denyCurrentBranch", "refuse")
    git(upstream, "config", "core.bare", "false")
    result = run()
    assert result.returncode != 0
    assert git(upstream, "rev-parse", "main") == git(source, "rev-parse", "HEAD")


def test_publisher_does_not_ignore_a_divergent_history(publish):
    source, upstream, run = publish
    tree = git(source, "rev-parse", "HEAD^{tree}")
    unrelated = git(source, "commit-tree", tree, "-m", "unrelated history")
    git(source, "push", "origin", f"{unrelated}:refs/heads/other")
    git(upstream, "update-ref", "refs/heads/main", unrelated)
    result = run()
    assert result.returncode != 0
    assert git(upstream, "rev-parse", "main") == unrelated
