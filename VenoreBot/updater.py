"""Online auto-updater via GitHub Releases (zero git required on user PCs).

Never touches user personal data: config.json, .chrome_profile/, profiles/,
capturas/, logs/, .venv/, tessdata/, reports/, or work/.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from diagnostics import VERSION

DEFAULT_REPO = "lucasmatera1/VenoreBot"
ASSET_ZIP_NAME = "VenoreBot_update.zip"
ASSET_SHA_NAME = "VenoreBot_update.zip.sha256"

# Personal / runtime paths that an online update MUST NEVER overwrite or delete.
PROTECTED_TOP_LEVEL = frozenset({
    "config.json",
    ".chrome_profile",
    "profiles",
    "capturas",
    "logs",
    ".venv",
    "tessdata",
    "reports",
    "work",
    ".git",
    ".serena",
    ".update_backup",
})

ALLOWED_EXTENSIONS = frozenset({".py", ".json", ".txt", ".bat", ".md", ".png"})


def parse_version(raw: str) -> tuple[int, ...]:
    """Parse version tags like 'v2.1.0', '2.0', 'V2.3' into comparable integer tuples."""
    nums = [int(x) for x in re.findall(r"\d+", str(raw or ""))]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest: str, current: str = VERSION) -> bool:
    a = list(parse_version(latest))
    b = list(parse_version(current))
    width = max(len(a), len(b))
    a.extend([0] * (width - len(a)))
    b.extend([0] * (width - len(b)))
    return tuple(a) > tuple(b)


def _http_headers(token: str = "") -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"VenoreBot-Updater/{VERSION}",
    }
    tok = (token or os.environ.get("VENOREBOT_UPDATE_TOKEN", "")).strip()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return headers


def _http_get_bytes(url: str, *, token: str = "", timeout: float = 15.0) -> bytes:
    req = urllib.request.Request(url, headers=_http_headers(token))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def check_for_update(
    current_version: str = VERSION,
    *,
    repo: str = DEFAULT_REPO,
    token: str = "",
    timeout: float = 5.0,
) -> dict:
    """Query GitHub Releases latest tag and return structured update status."""
    repo_clean = (repo or DEFAULT_REPO).strip().strip("/")
    url = f"https://api.github.com/repos/{repo_clean}/releases/latest"
    try:
        raw = _http_get_bytes(url, token=token, timeout=timeout)
        data = json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {
                "ok": True,
                "available": False,
                "current": current_version,
                "latest": current_version,
                "error": "Nenhuma release publicada ainda.",
            }
        return {"ok": False, "available": False, "current": current_version, "latest": current_version, "error": f"HTTP {exc.code}"}
    except Exception as exc:
        return {"ok": False, "available": False, "current": current_version, "latest": current_version, "error": str(exc)}

    tag = str(data.get("tag_name") or "").strip()
    latest = tag.lstrip("vV") or current_version
    assets = data.get("assets") or []
    zip_url = ""
    sha_url = ""
    for asset in assets:
        name = str(asset.get("name") or "")
        dl = str(asset.get("browser_download_url") or "")
        if name == ASSET_ZIP_NAME:
            zip_url = dl
        elif name == ASSET_SHA_NAME:
            sha_url = dl
    if not zip_url:
        for asset in assets:
            name = str(asset.get("name") or "")
            if name.lower().endswith(".zip"):
                zip_url = str(asset.get("browser_download_url") or "")
                break

    available = bool(zip_url) and is_newer_version(latest, current_version)
    return {
        "ok": True,
        "available": available,
        "current": current_version,
        "latest": latest,
        "tag": tag,
        "download_url": zip_url,
        "sha256_url": sha_url,
        "notes": str(data.get("body") or "").strip(),
        "html_url": str(data.get("html_url") or ""),
        "error": "",
    }


def _safe_rel_path(member_name: str) -> Path | None:
    """Normalize a ZIP member path and reject traversal, protected user data, or disallowed files."""
    clean = member_name.replace("\\", "/").lstrip("/")
    if not clean or clean.endswith("/"):
        return None
    parts = [p for p in clean.split("/") if p and p != "."]
    if not parts or any(p == ".." for p in parts):
        raise ValueError(f"Caminho inseguro no pacote de atualizacao: {member_name}")
    # Strip optional single top-level wrapper folder like 'VenoreBot/...'
    if parts[0].lower() == "venorebot" and len(parts) > 1:
        parts = parts[1:]
    if parts[0] in PROTECTED_TOP_LEVEL:
        return None
    rel = Path(*parts)
    if rel.suffix.lower() not in ALLOWED_EXTENSIONS:
        return None
    return rel


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().lower()


def apply_update_from_zip_bytes(
    root: Path,
    zip_bytes: bytes,
    *,
    expected_sha256: str = "",
    install_requirements: bool = True,
) -> dict:
    """Validate, back up, and atomically apply an update ZIP into `root` with automatic rollback."""
    root = Path(root).resolve()
    actual_sha = sha256_bytes(zip_bytes)
    if expected_sha256:
        want = expected_sha256.strip().split()[0].lower()
        if actual_sha != want:
            raise ValueError(f"SHA256 invalido: esperado {want[:12]}, recebido {actual_sha[:12]}")

    staged: list[tuple[Path, bytes]] = []
    with tempfile.TemporaryDirectory(prefix="venore_upd_") as tmp_dir:
        tmp_zip = Path(tmp_dir) / ASSET_ZIP_NAME
        tmp_zip.write_bytes(zip_bytes)
        with zipfile.ZipFile(tmp_zip, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                rel = _safe_rel_path(info.filename)
                if rel is None:
                    continue
                payload = zf.read(info.filename)
                if rel.suffix.lower() == ".py":
                    compile(payload, str(rel), "exec")
                elif rel.suffix.lower() == ".json":
                    json.loads(payload.decode("utf-8"))
                staged.append((rel, payload))

    if not staged:
        raise ValueError("Pacote de atualizacao nao contem arquivos validos.")

    req_before = (root / "requirements.txt").read_bytes() if (root / "requirements.txt").is_file() else b""
    backup_dir = root / ".update_backup"
    if backup_dir.exists():
        shutil.rmtree(backup_dir, ignore_errors=True)
    backup_dir.mkdir(parents=True, exist_ok=True)

    changed: list[Path] = []
    try:
        for rel, payload in staged:
            dest = root / rel
            if dest.is_symlink():
                raise ValueError(f"Recusando sobrescrever symlink: {rel}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                bkp = backup_dir / rel
                bkp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, bkp)
            tmp_file = dest.with_name(dest.name + ".upd.tmp")
            tmp_file.write_bytes(payload)
            os.replace(tmp_file, dest)
            changed.append(rel)
    except Exception:
        for rel in changed:
            dest = root / rel
            bkp = backup_dir / rel
            if bkp.exists():
                shutil.copy2(bkp, dest)
            elif dest.exists():
                dest.unlink(missing_ok=True)
        raise

    req_after = (root / "requirements.txt").read_bytes() if (root / "requirements.txt").is_file() else b""
    req_changed = req_after != req_before
    if install_requirements and req_changed:
        venv_py = root / ".venv" / "Scripts" / "python.exe"
        if venv_py.is_file():
            subprocess.run(
                [str(venv_py), "-m", "pip", "install", "-r", str(root / "requirements.txt")],
                cwd=root,
                check=True,
                timeout=300,
            )

    return {
        "updated_files": [str(r).replace("\\", "/") for r in changed],
        "requirements_changed": req_changed,
        "sha256": actual_sha,
    }


def download_and_apply_update(
    root: Path,
    info: dict,
    *,
    token: str = "",
    install_requirements: bool = True,
) -> dict:
    """Download the release ZIP (and optional .sha256) from GitHub and apply it cleanly."""
    dl_url = str(info.get("download_url") or "").strip()
    if not dl_url:
        raise ValueError("URL de download da atualizacao ausente.")
    expected_sha = ""
    sha_url = str(info.get("sha256_url") or "").strip()
    if sha_url:
        try:
            expected_sha = _http_get_bytes(sha_url, token=token, timeout=10.0).decode("utf-8").strip()
        except Exception:
            expected_sha = ""
    zip_bytes = _http_get_bytes(dl_url, token=token, timeout=45.0)
    res = apply_update_from_zip_bytes(
        root,
        zip_bytes,
        expected_sha256=expected_sha,
        install_requirements=install_requirements,
    )
    res["latest"] = info.get("latest", "")
    return res


def _load_update_prefs(root: Path) -> tuple[str, str]:
    cfg_path = root / "config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            return str(cfg.get("update_repo") or DEFAULT_REPO), str(cfg.get("update_token") or "")
        except Exception:
            pass
    return DEFAULT_REPO, ""


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    root = Path(__file__).resolve().parent
    repo, token = _load_update_prefs(root)
    force = "--force" in argv
    apply_flag = "--apply" in argv or force

    print(f"VenoreBot Updater • Versao atual: V{VERSION} • Repo: {repo}")
    info = check_for_update(VERSION, repo=repo, token=token)
    if not info.get("ok"):
        print(f"Falha ao verificar atualizacoes: {info.get('error')}")
        return 1
    if not info.get("available") and not (force and info.get("download_url")):
        print(f"Voce ja esta na versao mais recente (V{info.get('latest', VERSION)}).")
        return 0

    print(f"Nova versao disponivel: V{info['latest']} (atual: V{VERSION})")
    if not apply_flag:
        print("Execute com --apply (ou clique em Atualizar no VenoreBot) para instalar.")
        return 0

    print("Baixando e validando pacote...")
    res = download_and_apply_update(root, info, token=token)
    print(f"Atualizado com sucesso para V{res['latest']} ({len(res['updated_files'])} arquivos)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
