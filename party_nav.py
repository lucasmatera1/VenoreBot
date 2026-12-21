"""Cross-process Party Navigation synchronization bus for coordinated multi-instance hunts."""
import json
import os
import time
from pathlib import Path


ROLES = ("solo", "leader", "member")


class PartyBus:
    """Atomic JSON IPC bus synchronizing Leader + Members (blessings, Forge, invites, pause, hunts)."""

    def __init__(self, path, profile_name, *, party_id="default", stale_s=20.0):
        self.path = Path(path)
        self.profile_name = str(profile_name)
        self.party_id = str(party_id or "default")
        self.stale_s = max(5.0, float(stale_s))

    def _read_raw(self):
        if not self.path.exists():
            return {"schema": 1, "parties": {}}
        for _ in range(4):
            try:
                data = json.loads(self.path.read_text(encoding="utf8"))
                if isinstance(data, dict) and isinstance(data.get("parties"), dict):
                    return data
            except (OSError, json.JSONDecodeError):
                time.sleep(0.015)
        return {"schema": 1, "parties": {}}

    def _write_raw(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"{self.path.stem}.{os.getpid()}.{time.time_ns()}.tmp")
        payload = json.dumps(data, ensure_ascii=False, indent=2)
        for _ in range(5):
            try:
                tmp.write_text(payload, encoding="utf8")
                tmp.replace(self.path)
                return True
            except OSError:
                time.sleep(0.02)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False

    def publish(
        self,
        *,
        role="solo",
        char_name="",
        state="PRONTO",
        protected=False,
        forge_done=True,
        ready_for_hunt=False,
        in_hunt=False,
        paused=False,
        dead=False,
        hunt="",
        expected_size=3,
        now=None,
    ):
        """Publish this instance's live status to the shared party bus."""
        now = time.time() if now is None else float(now)
        data = self._read_raw()
        party = data["parties"].setdefault(self.party_id, {"members": {}, "pause_all_ts": 0.0})
        members = party.setdefault("members", {})
        members[self.profile_name] = {
            "profile": self.profile_name,
            "role": role if role in ROLES else "solo",
            "char_name": (char_name or "").strip(),
            "state": str(state),
            "protected": bool(protected),
            "forge_done": bool(forge_done),
            "ready_for_hunt": bool(ready_for_hunt),
            "in_hunt": bool(in_hunt),
            "paused": bool(paused),
            "dead": bool(dead),
            "hunt": str(hunt or ""),
            "expected_size": max(1, int(expected_size)),
            "ts": now,
        }
        self._write_raw(data)

    def remove(self):
        """Remove this instance from the active party roster on clean shutdown."""
        data = self._read_raw()
        party = data.get("parties", {}).get(self.party_id)
        if party and self.profile_name in party.get("members", {}):
            del party["members"][self.profile_name]
            self._write_raw(data)

    def broadcast_pause_all(self, now=None):
        """Signal every connected party instance to pause safely (keeping browsers open)."""
        now = time.time() if now is None else float(now)
        data = self._read_raw()
        party = data["parties"].setdefault(self.party_id, {"members": {}, "pause_all_ts": 0.0})
        party["pause_all_ts"] = now
        self._write_raw(data)

    def pause_all_timestamp(self):
        data = self._read_raw()
        party = data.get("parties", {}).get(self.party_id, {})
        return float(party.get("pause_all_ts", 0.0) or 0.0)

    def snapshot(self, *, now=None):
        """Return active (non-stale) party members keyed by profile name."""
        now = time.time() if now is None else float(now)
        data = self._read_raw()
        party = data.get("parties", {}).get(self.party_id, {})
        raw_members = party.get("members", {})
        active = {}
        for pname, info in raw_members.items():
            ts = float(info.get("ts", 0.0) or 0.0)
            if (now - ts) <= self.stale_s:
                active[pname] = dict(info)
        return active

    def evaluate_barrier(self, expected_size, *, now=None):
        """Check whether all expected party instances are online, protected (5/5), Forge-done, and ready.

        Returns dict:
        - `ready`: bool
        - `online`: int
        - `ready_count`: int
        - `expected`: int
        - `members`: dict[str, dict]
        - `pending_names`: list[str]
        - `member_nicks`: list[str] (non-leader char_names to invite)
        - `reason`: str
        """
        expected = max(1, int(expected_size))
        members = self.snapshot(now=now)
        online = len(members)
        ready_list = []
        pending = []
        paused_or_dead = []
        member_nicks = []

        for pname, info in sorted(members.items()):
            if info.get("role") == "member" and info.get("char_name"):
                member_nicks.append(info["char_name"])
            if info.get("paused") or info.get("dead"):
                paused_or_dead.append(pname)
            if info.get("protected") and info.get("forge_done") and info.get("ready_for_hunt") and not info.get("paused") and not info.get("dead"):
                ready_list.append(pname)
            else:
                tag = "PAUSADO" if info.get("paused") else ("MORTO" if info.get("dead") else info.get("state", "AGUARDANDO"))
                pending.append(f"{pname}({tag})")

        if paused_or_dead:
            reason = f"Party pausada/aguardando: {', '.join(paused_or_dead)}"
            ok = False
        elif online < expected:
            reason = f"Aguardando contas da party ({online}/{expected} online)"
            ok = False
        elif len(ready_list) < expected:
            reason = f"Aguardando party pronta ({len(ready_list)}/{expected}): {', '.join(pending)}"
            ok = False
        else:
            reason = f"Party sincronizada ({len(ready_list)}/{expected} prontas com 5/5 bless + Forge)"
            ok = True

        return {
            "ready": ok,
            "online": online,
            "ready_count": len(ready_list),
            "expected": expected,
            "members": members,
            "pending_names": pending,
            "member_nicks": member_nicks,
            "reason": reason,
        }
