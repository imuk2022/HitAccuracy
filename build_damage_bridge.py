"""Check or restore legacy R5 relays. The stable client never installs them."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parent
REL = Path("scripts/vscripts/client/cl_player.gnut")
FLOW = Path("scripts/vscripts/gamemodes/fs_tdm/cl_gamemode_fsdm.nut")
WEAPONS = {
    "rspn101": ["R101", "Generic"],
    "vinson": ["Vinson"],
    "shotgun": ["weapon_shotgun"],
    "energy_shotgun": ["weapon_energy_shotgun"],
    "mastiff": ["weapon_mastiff"],
}
FILES = (REL, FLOW, *(Path(f"scripts/vscripts/weapons/mp_weapon_{key}.nut") for key in WEAPONS))
MARK = b"// HitAccuracy bridge "


def digest(data):
    return sha256(data).hexdigest()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        tmp = Path(fp.name)
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def backup_info(folder, rel, current):
    """Identify the matching original by the installed content hash."""
    record = folder / (digest(current) + ".json")
    if not record.exists():
        raise ValueError(f"Unrecognized or changed relay, no files overwritten: {rel}")
    meta = json.loads(record.read_bytes())
    key = meta["original"]
    if meta["path"] != rel.as_posix() or not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError(f"Invalid backup metadata: {rel}")
    data = (folder / (key + ".orig")).read_bytes()
    if digest(data) != key:
        raise ValueError(f"Corrupt backup: {rel}")
    return data


def operate(live, folder, action):
    if action not in ("restore", "check"):
        raise ValueError(action)
    base = (live / "platform").resolve(strict=True)
    if base.parent != live.resolve():
        raise ValueError("Unexpected platform directory")
    planned = []
    for rel in FILES:
        path = base / rel
        if path.resolve(strict=True) != path:
            raise ValueError(f"Unexpected link: {rel}")
        current = path.read_bytes()
        if MARK in current:
            original = backup_info(folder, rel, current)
            planned.append((rel, path, current, original))
    if action == "check":
        return len(planned)
    done = []
    try:
        for rel, path, current, desired in planned:
            if path.read_bytes() != current:
                raise ValueError(f"File changed during operation: {rel}")
            atomic(path, desired)
            done.append((path, current, desired))
            if path.read_bytes() != desired:
                raise OSError(f"Write verification failed: {path}")
    except BaseException:
        for path, old, new in reversed(done):
            if path.read_bytes() == new:
                atomic(path, old)
        raise
    return len(done)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["restore", "check"], nargs="?", default="check")
    args = parser.parse_args()
    if ROOT.parent.name.lower() != "mods" or ROOT.name.lower() != "hitaccuracy":
        raise ValueError("Run this tool from LIVE/mods/HitAccuracy")
    folder = ROOT / "backups" / "bridge"
    count = operate(ROOT.parent.parent, folder, args.action)
    print(args.action, count, "of", len(FILES), "files changed" if args.action != "check" else "legacy relays still present")
    print("Backup:", folder)
    return 1 if args.action == "check" and count else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(f"HitAccuracy: {exc}")
