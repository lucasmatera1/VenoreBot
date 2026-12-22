"""Multi-instance profile isolation: separate Chrome profile, config.json, and logs per account."""
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROFILES_DIR = ROOT / "profiles"
DEFAULT_PROFILE = "padrao"


def _pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return code.value == STILL_ACTIVE
            return True
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def sanitize_profile_name(name):
    raw = (name or DEFAULT_PROFILE).strip().lower()
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", raw).strip("_")
    return cleaned or DEFAULT_PROFILE


class ProfilePaths:
    """Isolated runtime paths for a single VenoreBot instance."""

    def __init__(self, name=DEFAULT_PROFILE, root=ROOT):
        self.root = Path(root)
        self.name = sanitize_profile_name(name)
        self.is_default = self.name == DEFAULT_PROFILE
        if self.is_default:
            self.base_dir = self.root
            self.cfg_path = self.root / "config.json"
            self.chrome_profile = self.root / ".chrome_profile"
            self.log_path = self.root / "logs" / "session.log"
        else:
            self.base_dir = self.root / "profiles" / self.name
            self.cfg_path = self.base_dir / "config.json"
            self.chrome_profile = self.base_dir / "chrome_profile"
            self.log_path = self.base_dir / "session.log"
        self.lock_path = self.root / "profiles" / f".{self.name}.pid"
        self.party_bus_path = self.root / "profiles" / "party_nav.json"

    def active_pid(self):
        """Return PID of an already-running instance for this profile, or None."""
        if not self.lock_path.exists():
            return None
        try:
            pid = int(self.lock_path.read_text(encoding="utf8").strip())
        except (OSError, ValueError):
            return None
        if pid == os.getpid() or not _pid_alive(pid):
            return None
        return pid

    def acquire_lock(self):
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        other = self.active_pid()
        if other is not None:
            return False
        self.lock_path.write_text(str(os.getpid()), encoding="utf8")
        return True

    def release_lock(self):
        try:
            if self.lock_path.exists() and self.lock_path.read_text(encoding="utf8").strip() == str(os.getpid()):
                self.lock_path.unlink(missing_ok=True)
        except OSError:
            pass

    def ensure_ready(self):
        """Ensure isolated profile directories and config.json exist."""
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.party_bus_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.cfg_path.exists():
            seed_path = self.root / "config.json"
            if seed_path.exists():
                base_cfg = json.loads(seed_path.read_text(encoding="utf8"))
            else:
                base_cfg = {}
            # Secondary profiles start independent (Solo) with auto vocation so any class works immediately.
            if not self.is_default:
                base_cfg["party_role"] = "solo"
                base_cfg["vocation"] = "Qualquer (ativa)"
                base_cfg["background"] = True
                base_cfg["char_name"] = ""
            self.save_cfg(base_cfg)
        return self

    def load_cfg(self):
        self.ensure_ready()
        return json.loads(self.cfg_path.read_text(encoding="utf8"))

    def save_cfg(self, cfg):
        self.cfg_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cfg_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf8")
        tmp.replace(self.cfg_path)


def existing_profiles(root=ROOT):
    """Return ONLY actually-created profile names (default first, then created folders in profiles/)."""
    root = Path(root)
    names = [DEFAULT_PROFILE]
    pdir = root / "profiles"
    if pdir.is_dir():
        for child in sorted(pdir.iterdir()):
            if child.is_dir() and not child.name.startswith("."):
                if (child / "config.json").exists() or (child / "chrome_profile").exists():
                    s = sanitize_profile_name(child.name)
                    if s not in names:
                        names.append(s)
    return names


def next_profile_name(root=ROOT):
    """Generate the next clean profile id: perfil2, perfil3, perfil4..."""
    used = set(existing_profiles(root))
    idx = 2
    while f"perfil{idx}" in used:
        idx += 1
    return f"perfil{idx}"


def list_profiles(root=ROOT):
    """Return available profile names, always including default + conta2/conta3 presets."""
    names = existing_profiles(root)
    for preset in ("conta2", "conta3"):
        if preset not in names:
            names.append(preset)
    return names
