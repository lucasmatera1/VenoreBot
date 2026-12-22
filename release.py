"""Build clean shareable & auto-update ZIPs and publish GitHub Releases in 1 command."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

from diagnostics import VERSION
from updater import ASSET_SHA_NAME, ASSET_ZIP_NAME, DEFAULT_REPO

ROOT = Path(__file__).resolve().parent

RELEASE_PY_FILES = (
    "app.py",
    "bestiary.py",
    "browser_backend.py",
    "core.py",
    "diagnostics.py",
    "hunt_profiles.py",
    "painel.py",
    "party_hub_ui.py",
    "party_nav.py",
    "profiles.py",
    "route.py",
    "safety.py",
    "study_recorder.py",
    "teste_menus.py",
    "updater.py",
    "vision.py",
    "windows_capture.py",
)

RELEASE_STATIC_FILES = (
    "labels.json",
    "requirements.txt",
    "ABRIR.bat",
    "INSTALAR.bat",
    "ATUALIZAR.bat",
)

DEFAULT_CLEAN_CFG = {
    "hunt": "Rookgaard",
    "vocation": "Qualquer (ativa)",
    "combat_profile": "Âncora / Tanque",
    "mob_trigger": 8,
    "mode": "bestiario",
    "background": True,
    "resume_active": True,
    "sound_alert": True,
    "max_runs": 10,
    "max_deaths": 1,
    "viewport": [0.245, 0.008, 0.758, 0.802],
    "center": [0.5, 0.397],
    "tile_at_1920": 64,
    "ocr_interval": 0.65,
    "movement_hold": 0.18,
    "tesseract_path": r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    "auto_study": False,
    "auto_buy_blessings": True,
    "auto_forge_dust": True,
    "party_role": "solo",
    "party_size": 3,
    "char_name": "",
    "party_members": "",
    "update_repo": DEFAULT_REPO,
}

COMO_USAR_TXT = """VenoreBot Studio V{version} - Guia Rapido (1-Clique)
====================================================

Como instalar (Windows 10/11 - sem baixar nada separado):
1. Extraia este ZIP inteiro em uma pasta (ex: C:\\VenoreBot).
2. Clique duas vezes em INSTALAR.bat.
   -> Ele instala automaticamente Python 3.12, Tesseract OCR, idioma Portugues (por),
      as bibliotecas do bot e suporte ao Chrome em 2o plano!
3. Clique duas vezes em ABRIR.bat.
4. No VenoreBot, clique em "Login 2o plano (auto-detecta char)", faca login no
   Venore Survivors no Chrome dedicado que abrir e feche esse Chrome.
5. Escolha a Hunt, deixe Vocacao em "Qualquer (ativa)" (ou selecione a sua) e clique em "Iniciar".
6. Para varias contas: clique em "+ Adicionar perfil" no topo.
7. Atualizacoes online: quando sair versao nova, o botao "Atualizar" acende no topo
   (ou rode ATUALIZAR.bat). Seus logins e configuracoes nunca sao apagados.
8. Tecla de emergencia: F8 para tudo imediatamente.
"""

_AUDIT_FORBIDDEN_PATHS = ("chrome_profile", "capturas", ".venv", "session.log", "profiles/")


def _audit_zip(zip_path: Path) -> None:
    with zipfile.ZipFile(zip_path, "r") as zf:
        for name in zf.namelist():
            low = name.lower()
            for bad in _AUDIT_FORBIDDEN_PATHS:
                if bad in low:
                    raise RuntimeError(f"Arquivo proibido detectado no ZIP: {name}")
            if low.endswith("/config.json") or low == "config.json":
                cfg = json.loads(zf.read(name).decode("utf-8"))
                if cfg.get("char_name") or cfg.get("party_members") or cfg.get("update_token"):
                    raise RuntimeError(f"config.json nao esta zerado em {name}")


def build_release_artifacts(root: Path = ROOT, out_dir: Path | None = None, version: str = VERSION) -> dict:
    """Create audited VenoreBot_update.zip (+ .sha256) and VenoreBot_V<version>_Compartilhar.zip."""
    root = Path(root).resolve()
    dest = Path(out_dir).resolve() if out_dir else root
    dest.mkdir(parents=True, exist_ok=True)

    update_zip = dest / ASSET_ZIP_NAME
    sha_file = dest / ASSET_SHA_NAME
    share_zip = dest / f"VenoreBot_V{version}_Compartilhar.zip"
    readme = COMO_USAR_TXT.format(version=version).replace("\n", "\r\n")

    def _write_common(zf: zipfile.ZipFile, prefix: str) -> None:
        for fname in RELEASE_PY_FILES + RELEASE_STATIC_FILES:
            src = root / fname
            if not src.is_file():
                raise FileNotFoundError(f"Arquivo obrigatorio ausente: {src}")
            zf.write(src, f"{prefix}{fname}")
        tdir = root / "templates"
        if tdir.is_dir():
            for tpl in sorted(tdir.glob("*.png")):
                zf.write(tpl, f"{prefix}templates/{tpl.name}")
        zf.writestr(f"{prefix}COMO_USAR.txt", readme)

    # 1. Update ZIP (no config.json, so existing user settings are never touched)
    with zipfile.ZipFile(update_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        _write_common(zf, "VenoreBot/")
    _audit_zip(update_zip)

    sha_hex = hashlib.sha256(update_zip.read_bytes()).hexdigest().lower()
    sha_file.write_text(f"{sha_hex}  {ASSET_ZIP_NAME}\n", encoding="utf-8")

    # 2. Full fresh shareable ZIP for friends (includes clean zeroed config.json)
    with zipfile.ZipFile(share_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        _write_common(zf, "VenoreBot/")
        zf.writestr(
            "VenoreBot/config.json",
            json.dumps(DEFAULT_CLEAN_CFG, indent=2, ensure_ascii=False),
        )
    _audit_zip(share_zip)

    return {
        "version": version,
        "update_zip": update_zip,
        "sha_file": sha_file,
        "sha256": sha_hex,
        "share_zip": share_zip,
    }


def _run(cmd: list[str], cwd: Path = ROOT, check: bool = True) -> subprocess.CompletedProcess:
    print(">", " ".join(cmd))
    return subprocess.run(cmd, cwd=str(cwd), check=check)


def publish_github_release(
    root: Path = ROOT,
    *,
    version: str = VERSION,
    notes: str = "",
    skip_tests: bool = False,
) -> dict:
    py = str(root / ".venv" / "Scripts" / "python.exe") if (root / ".venv" / "Scripts" / "python.exe").is_file() else sys.executable
    if not skip_tests:
        _run([py, "-m", "unittest", "discover", "-s", "tests"], cwd=root)
        _run([py, "diagnose.py"], cwd=root)

    artifacts = build_release_artifacts(root, out_dir=root, version=version)
    tag = f"v{version}"
    rel_notes = notes.strip() or f"VenoreBot Studio V{version}\n\nAtualização automática disponível pelo botão **Atualizar** ou `ATUALIZAR.bat`."

    # Push git commits if repo has an origin remote
    if (root / ".git").is_dir():
        _run(["git", "add", "-A"], cwd=root)
        diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=str(root))
        if diff.returncode != 0:
            _run(["git", "commit", "-m", f"Release {tag}"], cwd=root)
        _run(["git", "push", "-u", "origin", "main"], cwd=root)

    # Create or update GitHub Release with assets
    exists = subprocess.run(["gh", "release", "view", tag], cwd=str(root), capture_output=True)
    assets = [str(artifacts["update_zip"]), str(artifacts["sha_file"]), str(artifacts["share_zip"])]
    if exists.returncode == 0:
        _run(["gh", "release", "upload", tag, "--clobber", *assets], cwd=root)
        _run(["gh", "release", "edit", tag, "--notes", rel_notes], cwd=root)
    else:
        _run([
            "gh", "release", "create", tag,
            *assets,
            "--title", f"VenoreBot Studio {tag}",
            "--notes", rel_notes,
        ], cwd=root)
    return artifacts


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    publish = "--publish" in argv
    skip_tests = "--skip-tests" in argv
    notes = ""
    if "--notes" in argv:
        idx = argv.index("--notes")
        if idx + 1 < len(argv):
            notes = argv[idx + 1]

    if publish:
        res = publish_github_release(ROOT, version=VERSION, notes=notes, skip_tests=skip_tests)
    else:
        res = build_release_artifacts(ROOT, out_dir=ROOT, version=VERSION)
    print(f"OK! Versao V{res['version']}")
    print(f"  - Update ZIP: {res['update_zip'].name} ({res['update_zip'].stat().st_size / 1024:.1f} KB)")
    print(f"  - Share  ZIP: {res['share_zip'].name} ({res['share_zip'].stat().st_size / 1024:.1f} KB)")
    print(f"  - SHA256:     {res['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
