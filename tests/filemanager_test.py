"""Unit tests for Terabox copy/move file-manager API calls.

Run:  python tests/filemanager_test.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from terabox_sync.terabox import (  # noqa: E402
    AuthExpired,
    TeraboxApiError,
    TeraboxClient,
    TeraboxError,
    normalize_remote_path,
)


class StubClient(TeraboxClient):
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls: list[tuple] = []
        self.waits: list[tuple] = []

    def _api(self, endpoint, method="GET", params=None, form=None, timeout=45000):
        self.calls.append((endpoint, method, dict(params or {}), dict(form or {})))
        return self.replies.pop(0)

    def _wait_task(self, taskid, filelist, timeout_s=180.0):
        self.waits.append((taskid, list(filelist)))


def test_normalize_remote_path():
    assert normalize_remote_path("") == "/"
    assert normalize_remote_path("\\TeraboxSync\\My Project\\") == "/TeraboxSync/My Project"
    assert normalize_remote_path("/a//b/./c") == "/a/b/c"
    for bad in ("/a/../b", "..", "a/../../b"):
        try:
            normalize_remote_path(bad)
        except ValueError:
            continue
        raise AssertionError(f"expected ValueError for {bad!r}")


def test_copy_and_move_requests():
    c = StubClient([
        {"errno": 0, "taskid": "task-copy"},
        {"errno": 0, "taskid": "task-move"},
    ])
    c.copy_paths(["/TeraboxSync/a.txt", "/TeraboxSync/folder"], "/Archive")
    assert c.waits == [("task-copy", ["/TeraboxSync/a.txt", "/TeraboxSync/folder"])]

    c.move_paths(["/Archive/a.txt"], "/TeraboxSync")

    assert len(c.calls) == 2
    ep, method, params, form = c.calls[0]
    assert (ep, method) == ("/api/filemanager", "POST")
    assert params["opera"] == "copy" and params["async"] == "2"
    assert json.loads(form["filelist"]) == ["/TeraboxSync/a.txt", "/TeraboxSync/folder"]
    assert form["dest"] == "/Archive"

    params, form = c.calls[1][2], c.calls[1][3]
    assert params["opera"] == "move"
    assert json.loads(form["filelist"]) == ["/Archive/a.txt"]
    assert form["dest"] == "/TeraboxSync"
    assert c.waits[1] == ("task-move", ["/Archive/a.txt"])


def test_copy_into_self_rejected():
    c = StubClient([])
    for paths, dest in (
        (["/Archive"], "/Archive"),
        (["/Archive"], "/Archive/nested"),
    ):
        try:
            c.copy_paths(paths, dest)
        except TeraboxError as exc:
            assert "into itself" in str(exc)
        else:
            raise AssertionError(f"expected rejection for {paths} -> {dest}")
    assert not c.calls


def test_api_error_and_auth_expiry():
    c = StubClient([{"errno": -5, "show_msg": "Not allowed"}])
    try:
        c.move_paths(["/a.txt"], "/b")
    except TeraboxApiError as exc:
        assert "Not allowed" in str(exc)
    else:
        raise AssertionError("expected TeraboxApiError")

    c = StubClient([{"errno": -6, "show_msg": "Session expired"}])
    try:
        c.copy_paths(["/a.txt"], "/b")
    except AuthExpired:
        pass
    else:
        raise AssertionError("expected AuthExpired")


def test_rename_request_and_validation():
    c = StubClient([{"errno": 0, "taskid": "task-rename"}])
    c.rename_path("/Archive/a.txt", "alpha-2.txt")
    assert len(c.calls) == 1
    ep, method, params, form = c.calls[0]
    assert (ep, method) == ("/api/filemanager", "POST")
    assert params["opera"] == "rename" and params["async"] == "2"
    assert json.loads(form["filelist"]) == [{"path": "/Archive/a.txt", "newname": "alpha-2.txt"}]
    assert c.waits == [("task-rename", ["/Archive/a.txt"])]

    for bad in ("", ".", "..", "a/b", "a\\b"):
        try:
            c.rename_path("/Archive/a.txt", bad)
        except TeraboxError:
            continue
        raise AssertionError(f"expected rejection for new name {bad!r}")
    assert len(c.calls) == 1


if __name__ == "__main__":
    test_normalize_remote_path()
    test_copy_and_move_requests()
    test_copy_into_self_rejected()
    test_api_error_and_auth_expiry()
    test_rename_request_and_validation()
    print("PASS  filemanager_test (5/5)")
