"""On-demand updates from the public Planner repository. No account or token."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError

from planner_desktop.version import APP_VERSION

RELEASES = "https://github.com/Vitac86/Planner/releases"
_LATEST = "https://api.github.com/repos/Vitac86/Planner/releases/latest"
_ARCHIVE = "Planner_Windows_x64.zip"
_LIMIT = 256 * 1024 * 1024
_VERSION = re.compile(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", re.ASCII)


@dataclass(frozen=True)
class Release:
    version: str
    tag: str
    size: int
    digest: str


class _GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.netloc not in {
            "github.com", "release-assets.githubusercontent.com",
            "objects.githubusercontent.com", "github-releases.githubusercontent.com",
        }:
            raise ValueError("GitHub перенаправил запрос на неизвестный адрес.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url):
    req = Request(url, headers={"User-Agent": f"PlannerDesktop/{APP_VERSION}",
                                "Accept": "application/vnd.github+json" if url == _LATEST
                                else "application/octet-stream"})
    return build_opener(_GitHubRedirect()).open(req, timeout=18)


def parse_release(data, current=APP_VERSION) -> Release | None:
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = data.get("tag_name")
    match = _VERSION.fullmatch(tag) if isinstance(tag, str) else None
    if not match or tuple(map(int, match.groups())) <= tuple(map(int, current.split("."))):
        return None
    assets = data.get("assets")
    if not isinstance(assets, list):
        raise ValueError("GitHub не вернул список файлов выпуска.")
    files = [a for a in assets if isinstance(a, dict)
             and a.get("name") == _ARCHIVE and a.get("state") == "uploaded"]
    if len(files) != 1:
        raise ValueError("Для новой версии пока нет готовой сборки Windows x64.")
    asset = files[0]
    size, digest = asset.get("size"), asset.get("digest")
    if (type(size) is not int or not 0 < size <= _LIMIT or not isinstance(digest, str)
            or not re.fullmatch("sha256:[a-f0-9]{64}", digest)):
        raise ValueError("Не удалось проверить данные сборки на GitHub. Установка отменена.")
    return Release(tag.removeprefix("v"), tag, size, digest[7:])


def latest_release() -> Release | None:
    try:
        with _get(_LATEST) as response:
            body = response.read(1024 * 1024 + 1)
    except HTTPError as exc:
        exc.close()
        if exc.code == 404:
            return None
        raise
    if len(body) > 1024 * 1024:
        raise ValueError("Слишком большой ответ GitHub.")
    return parse_release(json.loads(body))


def download(release: Release, destination: Path) -> None:
    url = f"{RELEASES}/download/{release.tag}/{_ARCHIVE}"
    deadline = time.monotonic() + 300
    digest = sha256()
    with _get(url) as response, destination.open("xb") as target:
        while chunk := response.read(256 * 1024):
            if time.monotonic() > deadline:
                raise TimeoutError()
            if target.tell() + len(chunk) > min(release.size, _LIMIT):
                raise ValueError("Размер архива отличается от указанного на GitHub.")
            digest.update(chunk)
            target.write(chunk)
        if target.tell() != release.size or digest.hexdigest() != release.digest:
            raise ValueError("Архив загружен с ошибкой. Установка отменена.")
