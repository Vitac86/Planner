"""Offline release checks and Windows update orchestration without leaving Qt."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError, URLError
from urllib.request import Request
from zipfile import ZipFile

import pytest

from planner_desktop.storage.paths import DESKTOP_DB_FILENAME
from planner_desktop.usecases import github_releases as releases
from planner_desktop.viewmodels import update_viewmodel as updates


_ARCHIVE = "Planner_Windows_x64.zip"
_PAYLOAD = b"planner windows build"
_SHA = sha256(_PAYLOAD).hexdigest()


def _data(tag="v999999.1.0"):
    return {
        "tag_name": tag,
        "assets": [{
            "name": _ARCHIVE, "state": "uploaded", "size": len(_PAYLOAD),
            "digest": "sha256:" + _SHA,
            "browser_download_url": "https://example.invalid/not-used",
        }],
    }


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    # No real requests, window shutdown, browser launches or helper processes.
    request = Mock(side_effect=AssertionError("Unexpected download"))
    monkeypatch.setattr(releases, "_get", request)
    monkeypatch.setattr(updates, "QCoreApplication", Mock())
    monkeypatch.setattr(updates, "QDesktopServices", Mock())
    return request


@pytest.mark.parametrize("tag, current, available", [
    ("v1.10.0", "1.9.99", True),
    ("1.9.10", "1.9.9", True),
    ("v2.0.0", "1.99.99", True),
    ("1.9.1", "1.10.0", False),
    ("v1.0.0", "1.0.0", False),
    ("v1.1.0-rc1", "1.0.0", False),
    ("v1.2", "1.0.0", False),
    ("v1.2.3/other", "1.0.0", False),
])
def test_stable_versions_are_compared_numerically(tag, current, available):
    result = releases.parse_release(_data(tag), current)
    if available:
        assert result == releases.Release(tag.removeprefix("v"), tag, len(_PAYLOAD), _SHA)
    else:
        assert result is None


@pytest.mark.parametrize("flag", ["draft", "prerelease"])
def test_never_offer_unpublished_or_test_build(flag):
    assert releases.parse_release({**_data(), flag: True}) is None


@pytest.mark.parametrize("change", [
    {"name": "Planner.zip"}, {"state": "open"}, {"size": 0}, {"size": -5},
    {"size": True}, {"size": 256 * 1024 * 1024 + 1},
    {"digest": None}, {"digest": "sha256:" + "0" * 63},
    {"digest": "sha256:" + "g" * 64}, {"digest": "sha1:" + _SHA},
])
def test_only_one_complete_windows_asset_with_size_and_digest(change):
    data = _data()
    data["assets"][0].update(change)
    with pytest.raises(ValueError):
        releases.parse_release(data)


def test_duplicate_archives_are_ambiguous():
    data = _data()
    data["assets"] *= 2
    with pytest.raises(ValueError):
        releases.parse_release(data)


def test_latest_release_404_is_distinct_from_rate_limit_and_offline(offline):
    offline.side_effect = [
        HTTPError("unused", 404, "none", {}, None),
        HTTPError("unused", 403, "rate limit", {}, None),
        URLError("offline"),
        BytesIO(b"x" * (1024 * 1024 + 1)),
        BytesIO(json.dumps(_data()).encode()),
    ]
    assert releases.latest_release() is None
    with pytest.raises(HTTPError) as error:
        releases.latest_release()
    assert error.value.code == 403
    with pytest.raises(URLError):
        releases.latest_release()
    with pytest.raises(ValueError, match="большой"):
        releases.latest_release()
    assert releases.latest_release() == releases.parse_release(_data())


@pytest.mark.parametrize("url", [
    "http://github.com/a", "https://github.com.example.invalid/a",
    "https://github.com@example.invalid/a", "file:///local/path",
])
def test_redirects_are_restricted_to_https_github_hosts(url):
    handler = releases._GitHubRedirect()
    with pytest.raises(ValueError):
        handler.redirect_request(Request(releases.RELEASES), None, 302, "", {}, url)


def test_download_uses_fixed_repository_and_exclusive_destination(offline, tmp_path):
    destination = tmp_path / "release.zip"
    release = releases.parse_release(_data())
    offline.side_effect = [BytesIO(_PAYLOAD), BytesIO(b"replacement")]
    releases.download(release, destination)
    offline.assert_called_once_with(
        f"https://github.com/Vitac86/Planner/releases/download/{release.tag}/{_ARCHIVE}"
    )
    with pytest.raises(FileExistsError):
        releases.download(release, destination)
    assert destination.read_bytes() == _PAYLOAD


@pytest.mark.parametrize("content", [_PAYLOAD[:-1], _PAYLOAD + b"x", b"x" * len(_PAYLOAD)])
def test_wrong_download_size_or_checksum_is_rejected(offline, tmp_path, content):
    offline.side_effect = [BytesIO(content)]
    with pytest.raises(ValueError):
        releases.download(releases.parse_release(_data()), tmp_path / "archive.zip")


def test_download_has_deadline_and_hard_size_cap(offline, monkeypatch, tmp_path):
    release = releases.parse_release(_data())
    offline.side_effect = [BytesIO(_PAYLOAD), BytesIO(_PAYLOAD)]
    monkeypatch.setattr(releases, "time", SimpleNamespace(monotonic=Mock(
        side_effect=[0, 301, 0, 1],
    )))
    with pytest.raises(TimeoutError):
        releases.download(release, tmp_path / "slow.zip")
    monkeypatch.setattr(releases, "_LIMIT", 5)
    with pytest.raises(ValueError):
        releases.download(release, tmp_path / "oversized.zip")


class _Executor:
    def __init__(self):
        self.jobs = []

    def submit(self, work, callback):
        self.jobs.append((work, callback))

    def finish(self):
        assert len(self.jobs) == 1
        work, callback = self.jobs.pop()
        try:
            outcome = work()
        except Exception as exc:
            outcome = exc
        callback(outcome)


@pytest.fixture
def app(monkeypatch, tmp_path, offline):
    root, profile = tmp_path / "Планер", tmp_path / "profile"
    profile.mkdir()
    with closing(sqlite3.connect(profile / DESKTOP_DB_FILENAME)) as db, db:
        db.execute("CREATE TABLE tasks(title TEXT)")
        db.execute("INSERT INTO tasks VALUES ('задача')")
    (profile / "drafts.json").write_text("{}")
    (profile / "token.json").write_text("private")
    helper = Mock()
    helper.prepare_update.return_value = tmp_path / "staged"
    monkeypatch.setitem(sys.modules, "planner_upgrade", helper)
    monkeypatch.setattr(updates, "sys", SimpleNamespace(
        executable=str(root / "Planner.exe"), platform="win32",
    ))
    settings, drafts, backup = Mock(syncBusy=False), Mock(storageError=""), Mock(busy=False)
    executor = _Executor()
    vm = updates.UpdateViewModel(profile, drafts, settings, backup, executor=executor)
    assert not executor.jobs and vm.canInstall
    offline.side_effect = [BytesIO(json.dumps(_data()).encode()), BytesIO(_PAYLOAD)]
    return SimpleNamespace(vm=vm, queue=executor, helper=helper, settings=settings,
                           drafts=drafts, backup=backup, root=root, profile=profile)


def _check(app):
    app.vm.checkUpdates()
    app.vm.checkUpdates()
    assert app.vm.busy and not app.vm.installing
    app.queue.finish()
    assert app.vm.availableVersion and not app.vm.busy and not app.vm.error


def test_double_click_backup_before_launch_and_only_then_quit(app):
    _check(app)
    app.vm.installUpdate()
    app.vm.installUpdate()
    app.vm.checkUpdates()
    assert app.vm.busy and app.vm.installing
    app.queue.finish()
    app.settings.stopAutoSync.assert_called_once_with()
    assert app.drafts.flush.call_count == 2
    args = app.helper.prepare_update.call_args.args
    assert args[1:] == (app.root, _SHA)
    assert not Path(args[0]).exists()  # temporary download removed
    app.vm.installUpdate()
    app.helper.launch_update.assert_not_called()
    updates.QCoreApplication.quit.assert_not_called()
    snapshots = []

    def launch(staged, root):
        assert staged == app.helper.prepare_update.return_value and root == app.root
        (snapshot,) = (app.profile / "backups").glob("*.zip")
        with ZipFile(snapshot) as bundle:
            assert set(bundle.namelist()) == {DESKTOP_DB_FILENAME, "drafts.json"}
            assert bundle.testzip() is None
            snapshots.append(bundle.read(DESKTOP_DB_FILENAME))
        updates.QCoreApplication.quit.assert_not_called()

    app.helper.launch_update.side_effect = launch
    app.queue.finish()
    updates.QCoreApplication.quit.assert_called_once_with()
    assert len(snapshots) == 1
    app.settings.startAutoSync.assert_not_called()


@pytest.mark.parametrize("stage", ["before", "after"])
@pytest.mark.parametrize("blocker", ["sync", "backup", "draft"])
def test_recheck_blockers_before_download_and_again_before_apply(app, stage, blocker):
    _check(app)
    if stage == "after":
        app.vm.installUpdate()
    if blocker == "sync":
        app.settings.syncBusy = True
    elif blocker == "backup":
        app.backup.busy = True
    else:
        app.drafts.storageError = "disk full"
    if stage == "before":
        app.vm.installUpdate()
        app.helper.prepare_update.assert_not_called()
    else:
        app.queue.finish()
        if app.queue.jobs:
            app.queue.finish()  # cleanup may hash the unpacked files off the GUI thread
        app.helper.discard_update.assert_called_once_with(app.helper.prepare_update.return_value)
    assert app.vm.error and not app.vm.busy and not app.vm.installing
    assert not app.queue.jobs
    app.helper.launch_update.assert_not_called()
    app.settings.stopAutoSync.assert_not_called()
    updates.QCoreApplication.quit.assert_not_called()


@pytest.mark.parametrize("failure", ["backup", "launch"])
def test_pre_restart_failure_returns_to_planner_and_restarts_scheduler(app, failure):
    _check(app)
    app.vm.installUpdate()
    app.queue.finish()
    if failure == "backup":
        (app.profile / DESKTOP_DB_FILENAME).unlink()
    else:
        app.helper.launch_update.side_effect = OSError("cannot launch")
    app.queue.finish()
    assert app.vm.error and not app.vm.busy and not app.vm.installing
    assert app.vm.availableVersion and not app.queue.jobs
    app.settings.startAutoSync.assert_called_once_with()
    updates.QCoreApplication.quit.assert_not_called()
    if failure == "backup":
        app.helper.launch_update.assert_not_called()
        app.helper.discard_update.assert_called_once_with(app.helper.prepare_update.return_value)
    else:
        app.helper.launch_update.assert_called_once()
        assert list((app.profile / "backups").glob("*.zip"))


def test_bad_archive_never_reaches_helper_or_backup(app, offline):
    _check(app)
    offline.side_effect = [BytesIO(b"bad")]
    app.vm.installUpdate()
    app.queue.finish()
    assert app.vm.error and not app.vm.busy and not app.vm.installing
    assert not (app.profile / "backups").exists()
    app.helper.prepare_update.assert_not_called()
    app.settings.stopAutoSync.assert_not_called()
    updates.QCoreApplication.quit.assert_not_called()


def test_offline_recheck_clears_previously_available_version(app, offline):
    _check(app)
    offline.side_effect = URLError("private detail")
    app.vm.checkUpdates()
    app.queue.finish()
    assert "private detail" not in app.vm.message
    assert app.vm.error and not app.vm.availableVersion and not app.vm.busy
    app.vm.installUpdate()
    assert not app.queue.jobs


def test_source_and_demo_installation_disabled(app, monkeypatch):
    for program, profile in [("python.exe", app.profile), ("Planner.exe", None)]:
        monkeypatch.setattr(updates.sys, "executable", str(app.root / program))
        vm = updates.UpdateViewModel(profile, app.drafts, app.settings, app.backup,
                                     executor=app.queue)
        assert not vm.canInstall
        vm.installUpdate()
        assert not app.queue.jobs


def test_no_published_version_is_normal_and_install_stays_disabled(app, offline):
    offline.side_effect = HTTPError("unused", 404, "none", {}, None)
    app.vm.checkUpdates()
    app.queue.finish()
    assert not app.vm.busy and not app.vm.error and not app.vm.availableVersion
    app.vm.installUpdate()
    assert not app.queue.jobs
    updates.QDesktopServices.openUrl.assert_not_called()
    updates.QCoreApplication.quit.assert_not_called()


def test_archive_validation_failure_keeps_app_running_and_allows_retry(app):
    _check(app)
    app.helper.prepare_update.side_effect = ValueError("Неожиданная структура архива.")
    app.vm.installUpdate()
    app.queue.finish()
    assert app.vm.error and app.vm.availableVersion
    assert not app.vm.busy and not app.vm.installing
    app.settings.stopAutoSync.assert_not_called()
    app.helper.launch_update.assert_not_called()
    updates.QCoreApplication.quit.assert_not_called()


def test_executor_failure_before_restart_reenables_sync(app):
    _check(app)
    app.vm.installUpdate()
    app.queue.submit = Mock(side_effect=RuntimeError("executor unavailable"))
    app.queue.finish()
    assert app.vm.error and not app.vm.busy and not app.vm.installing
    app.settings.stopAutoSync.assert_called_once_with()
    app.settings.startAutoSync.assert_called_once_with()
    app.helper.launch_update.assert_not_called()
    updates.QCoreApplication.quit.assert_not_called()


def test_open_releases_uses_only_public_page_and_shows_fallback(app):
    updates.QDesktopServices.openUrl.return_value = False
    app.vm.openReleases()
    url = updates.QDesktopServices.openUrl.call_args.args[0]
    assert url.toString() == "https://github.com/Vitac86/Planner/releases"
    assert app.vm.error and releases.RELEASES in app.vm.message
    assert not app.queue.jobs
