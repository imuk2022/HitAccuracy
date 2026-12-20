"""Build an offline report from local R5 script logs. Python 3.10+."""
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import re
import sys
import webbrowser

ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
LOGS = ROOT.parent.parent / "platform" / "logs"
REPORT = ROOT / "战绩.html"
CACHE = ROOT / "history.json"
BACKUP = ROOT / "history.backup.json"
LABELS = ROOT / "server_labels.json"
WEAPON = re.compile(r"([\w.-]+)\s+(DMG\s+)?(?:\d+%|--)\s+(\d{1,9})/(\d{1,9})(?:\s+\((\d{1,9}) shells\))?")
PREFIX = re.compile(r"^\[([0-9-]{10} [0-9:]{8})\.\d+\] \[[^\]]+\] Script\(([CU])\):\s*")


JOIN = re.compile(r"Connecting to server: .*?Server Name: (.*?) \| Map: (.*?) \| Playlist:")
LEVEL = re.compile(r"UICodeCallback_FullyConnected: ([^,]+)")
OLD_ROUND = re.compile(r"\[HA\] ROUND (\d+)\s+HIT ")
OLD_HEAD = re.compile(r"(?:\[HA\] )?\d+ / \d+ (single shot hits|shots hit)|DMG .*shell damage")
CACHE_VERSION = 9
SHELL_NAMES = {"mastiff", "shotgun", "energy_shotgun"}


def valid_part(part):
    match = WEAPON.fullmatch(part)
    if not match or not int(match[4]):
        return False
    if match[2]:
        return bool(match[5] and int(match[5]))
    return not match[5] and int(match[3]) <= int(match[4])


class LogReader:
    """One R5 session. Connection metadata survives map reloads, round metadata never does."""

    def __init__(self):
        self.games = []
        self.server = self.arena = "未知"
        self.modern = False
        self.compact = False
        self.reset_game()

    def reset_game(self):
        self.game = self.pending = self.duel_state = None
        self.label = self.opponent = self.uid = self.reason = ""
        self.names = set()
        self.diagnostic = False
        self.last_number = 0
        self.reset_metrics()

    def reset_metrics(self):
        self.shot_time = self.elapsed = None
        self.opening = ""
        self.training = {}
        self.shells = {}
        self.shell_events = set()
        self.lg_states = set()
        self.outcome = None
        self.quality = None

    def timing(self, line, raw):
        # Old debug logs store seconds since game startup with millisecond resolution.
        if line.startswith("[HA][DBG] round ") and " start  src=" in line:
            self.reset_metrics()
            return
        if line.startswith("[HA][DBG] 1v1 player state "):
            if state := re.search(r"(?:st=|-> )(\d+)", line):
                self.duel_state = int(state[1])
        elif line.startswith("[HA][DBG] shot  lightninggun "):
            self.lg_states.add(self.duel_state)
        elif line.startswith("[HA][DBG] hit event  "):
            name = line.rpartition("weapon=")[2]
            if name in SHELL_NAMES:
                self.shell_events.add(name)
        if self.elapsed is not None or self.training:
            return
        shot = line.startswith("[HA][DBG] shot  ")
        hit = line.startswith("[HA][DBG] hit   ") or (
            line.startswith("[HA][DBG] hit event  ") and
            line.rpartition("weapon=")[2] in ("shotgun", "energy_shotgun", "mastiff"))
        if (not shot and not hit) or (shot and self.shot_time is not None):
            return
        try:
            tick = float(raw.split(b"[", 2)[2].partition(b"]")[0])
            if not 0 <= tick < 1e10:
                return
        except (ValueError, IndexError):
            return
        if shot:
            self.shot_time = tick
            self.opening = line.split()[2]
        elif self.shot_time is not None and tick >= self.shot_time:
            self.elapsed = round((tick - self.shot_time) * 1000)

    def connection(self, line):
        if line.startswith("[HA2] BROWSER ") or line == "[HA2] BROWSER_UNKNOWN":
            self.reset_game()
            self.server = line.removeprefix("[HA2] BROWSER ") if line.startswith("[HA2] BROWSER ") else "未知"
            self.arena = "未知"
        elif join := JOIN.match(line):
            self.reset_game()
            self.server, self.arena = join.groups()
        elif level := LEVEL.match(line):
            if level[1] == "mp_lobby":
                self.reset_game()
                self.server = "未知"
            elif self.game and level[1] != self.arena:
                self.reset_game()
            self.arena = level[1]

    def append_round(self, row):
        if self.game is None:
            self.game = dict(server=self.server, map=self.arena, rounds=[])
            self.games.append(self.game)
        if self.server == "未知" and self.label:
            self.game["server"] = self.label
        if self.outcome:
            row["outcome"] = self.outcome
        if self.quality:
            row["quality"] = self.quality
        if self.lg_states == {3}:
            row["waitingLG"] = True
        if self.shells:
            row["shells"] = self.shells
        if self.shell_events:
            row["shellEvents"] = sorted(self.shell_events)
        if self.training:
            row.update(self.training)
        elif self.elapsed is not None:
            row.update(first=self.elapsed, estimated=True, opening=self.opening)
        self.reset_metrics()
        self.game["rounds"].append(row)

    def record(self, stamp, line):
        if line.startswith("[HA2] TRAIN "):
            # Debug events precede TRAIN and belong to this same round.
            self.label = self.opponent = self.uid = ""
            self.training = {}
            self.outcome = None
            self.quality = None
            self.shells = {}
            if match := re.fullmatch(r"\[HA2\] TRAIN (-1|\d{1,9}) (-1|0|1) ([\w.-]+)", line):
                self.training = dict(first=int(match[1]), clip=int(match[2]), opening=match[3], mags=[])
        elif line.startswith("[HA2] OUTCOME "):
            if self.outcome is not None:
                self.reset_metrics()
            self.label = self.opponent = self.uid = ""
            match = re.fullmatch(r"\[HA2\] OUTCOME (NONE|HP|EVENT) ([01])", line)
            self.outcome = [match[1], bool(int(match[2])), []] if match else None
        elif line.startswith("[HA2] QUALITY ") and self.outcome:
            if match := re.fullmatch(r"\[HA2\] QUALITY ([0-3]) ([01]) (\d{1,7}) (\d{1,7}) (\d{1,7})", line):
                self.quality = list(map(int, match.groups()))
        elif line.startswith("[HA2] AUDIT ") and self.outcome:
            if match := re.fullmatch(r"\[HA2\] AUDIT ([\w.-]+) (\d{1,6}) (\d{1,6})", line):
                self.outcome[2].append([match[1], int(match[2]), int(match[3])])
        elif line.startswith("[HA2] SHELL "):
            if match := re.fullmatch(r"\[HA2\] SHELL ([\w.-]+) (\d{1,6}) (\d{1,6})(?: (EVENT|HP))?", line):
                if int(match[2]) <= int(match[3]):
                    self.shells[match[1]] = [int(match[2]), int(match[3]), match[4] or "HP"]
        elif line.startswith("[HA2] MAG ") and self.training:
            fields = line.split()[2:]
            if len(fields) >= 4 and all(v.isdecimal() and len(v) <= 6 for v in fields[1:]):
                self.training["mags"].append([fields[0], *map(int, fields[1:])])
        elif line.startswith("[HA2] SERVER "):
            self.label = line.removeprefix("[HA2] SERVER ")
        elif line.startswith("[HA2] OPPONENT "):
            self.uid, _, self.opponent = line.removeprefix("[HA2] OPPONENT ").partition(" | ")
        elif line.startswith("[HA2] ROUND "):
            reason, sep, detail = line.removeprefix("[HA2] ROUND ").partition(" | ")
            parts = detail.split("; ")
            if sep and reason and all(valid_part(p) for p in parts):
                self.append_round(dict(time=stamp, reason=reason, parts=parts,
                                       opponent=self.opponent, uid=self.uid))
            self.reset_metrics()
            # Even an incomplete record consumes its metadata.
            self.label = self.opponent = self.uid = ""

    def legacy(self, stamp, line):
        if line.startswith("[HA][DBG] round "):
            if " start  src=" in line:
                self.names.clear()
                self.reason = ""
            elif " end  reason=" in line:
                self.reason = line.partition("reason=")[2].partition(" ")[0]
        elif line.startswith("[HA][DBG] hit event  ") and "  total(pre)=" in line:
            self.names.add(line.partition("hit event  ")[2].rsplit("  total(pre)=", 1)[0])
        elif line.startswith("[HA] state "):
            self.diagnostic = True
        elif line.startswith("[HA] ROUND "):
            if self.diagnostic:
                self.diagnostic = False
                return
            match = OLD_ROUND.match(line)
            if not match:
                return
            number = int(match[1])
            if number <= self.last_number:
                self.game = None
            self.last_number = number
            name = next(iter(self.names)) if len(self.names) == 1 else ""
            self.pending = dict(time=stamp, reason=self.reason, parts=[], opponent=name, inferred=True)
            self.names.clear()
            self.reason = ""

    def read(self, stream):
        for raw in stream:
            if not raw.endswith(b"\n"):
                break  # A writer may still be appending this line.
            if self.pending is None:
                if b"[HA" not in raw:
                    if (b"Connecting to server:" not in raw and
                            b"UICodeCallback_FullyConnected:" not in raw):
                        continue
                elif self.compact and b"Script(C):[HA][DBG]" in raw:
                    continue
            line = raw.decode("utf-8", "replace").strip()
            prefix = PREFIX.match(line)
            if prefix:
                stamp, vm = prefix.groups()
                line = line[prefix.end():]
                if vm == "U":
                    self.connection(line)
                    continue
            if self.pending is not None:
                if OLD_HEAD.match(line):
                    continue
                if valid_part(line):
                    if not self.pending["parts"]:
                        self.append_round(self.pending)
                    self.pending["parts"].append(line)
                    continue
                self.pending = None
            if not prefix:
                continue
            if not self.compact and line.startswith("[HA][DBG]"):
                self.timing(line, raw)
            if line.startswith("[HA] loaded"):
                self.reset_game()
                self.modern = line.startswith("[HA] loaded v2")
                self.compact = line.startswith("[HA] loaded v2 mod=0.6")
            elif line in ("[HA2] END", "[HA2] RESET", "[HA][DBG] counters reset from the console"):
                self.reset_game()
            elif line.startswith("[HA2] "):
                self.modern = True
                self.record(stamp, line)
            elif not self.modern:
                self.legacy(stamp, line)
        return self.games


def write_atomic(path, content):
    # Close the temporary handle before replacing an existing file on Windows.
    handle = NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False)
    tmp = Path(handle.name)
    try:
        with handle:
            handle.write(content)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def valid_cache(entries):
    """Do not promote a structurally broken cache to the last known good backup."""
    if not isinstance(entries, dict):
        return False
    try:
        for item in entries.values():
            if not isinstance(item["games"], list):
                return False
            for game in item["games"]:
                if not (isinstance(game["server"], str) and isinstance(game["map"], str)
                        and isinstance(game["rounds"], list) and game["rounds"]):
                    return False
                for row in game["rounds"]:
                    if not (isinstance(row["time"], str) and isinstance(row["reason"], str)
                            and isinstance(row["parts"], list) and row["parts"]
                            and all(valid_part(p) for p in row["parts"])):
                        return False
                    if not isinstance(row.get("shells", {}), dict):
                        return False
                    if not all(isinstance(m, list) and len(m) >= 4 and isinstance(m[0], str)
                               and all(type(x) is int for x in m[1:]) for m in row.get("mags", [])):
                        return False
                    for pair in row.get("shells", {}).values():
                        if not isinstance(pair, list) or len(pair) not in (2, 3):
                            return False
    except (KeyError, TypeError, AttributeError):
        return False
    return True


def load_cache():
    for path in (CACHE, BACKUP):
        if not path.exists():
            continue
        try:
            entries = json.loads(path.read_text("utf-8"))
            if valid_cache(entries):
                return entries, path == CACHE
            print(f"{path.name} 的战绩结构不完整，尝试恢复记录。")
        except (OSError, ValueError) as error:
            print(f"无法读取 {path.name}，尝试恢复记录。{error}")
    if CACHE.exists() or BACKUP.exists():
        raise SystemExit("战绩缓存和备份均无法读取，已保留原文件。")
    return {}, False


def count_rounds(games):
    return sum(len(g["rounds"]) for g in games)


def collect():
    cache, original_ok = load_cache()
    if not LOGS.is_dir() and not cache:
        raise SystemExit(f"找不到日志目录 {LOGS}")
    changed = not original_ok
    for path in LOGS.glob("*/script.log"):
        key = path.parent.name
        old = cache.get(key, {})
        try:
            stat = path.stat()
            version = [CACHE_VERSION, stat.st_size, stat.st_mtime_ns]
            if old.get("version") == version:
                continue
            if stat.st_size == 0:
                games = []
            else:
                with path.open("rb") as stream:
                    games = LogReader().read(stream)
        except OSError as error:
            print(error)
            continue
        # Logs are append-only within a session. A partial read must not erase saved rounds.
        if count_rounds(games) < count_rounds(old.get("games", [])):
            print(f"{key} 的日志不完整，保留已存战绩。")
            continue
        cache[key] = dict(version=version, games=games)
        changed = True
    if changed:
        if original_ok:
            write_atomic(BACKUP, CACHE.read_text("utf-8"))
        write_atomic(CACHE, json.dumps(cache, ensure_ascii=False, separators=(",", ":")))
    return sorted((g for item in cache.values() for g in item["games"]),
                  key=lambda g: g["rounds"][0]["time"], reverse=True)


def apply_server_labels(games, edit=False):
    # Store user corrections separately so re-importing a log cannot erase them.
    try:
        labels = json.loads(LABELS.read_text("utf-8")) if LABELS.exists() else {}
        if not isinstance(labels, dict) or not all(isinstance(x, str) for x in labels.values()):
            raise ValueError("标注文件格式错误")
    except (OSError, ValueError) as exc:
        if edit:
            raise SystemExit(f"无法读取标注，原文件保留。{exc}") from exc
        print(f"本次暂不应用服务器标注，原文件保留。{exc}")
        labels = {}
    selectable = [g for g in games if g["server"] == "未知"]
    if edit and selectable:
        for index, game in enumerate(selectable, 1):
            stamp = game["rounds"][0]["time"]
            print(index, stamp, game["map"], len(game["rounds"]), "小局", labels.get(stamp, "未知"))
        selection = input("输入要标注的场次编号，多个用空格分隔，直接回车取消：").split()
        if selection:
            if not all(i.isdecimal() and 1 <= int(i) <= len(selectable) for i in selection):
                raise SystemExit("场次编号无效，没有修改。")
            name = input("输入服务器名，输入 - 清除标注：").strip()
            if name:
                for i in selection:
                    stamp = selectable[int(i) - 1]["rounds"][0]["time"]
                    if name == "-":
                        labels.pop(stamp, None)
                    else:
                        labels[stamp] = name
                write_atomic(LABELS, json.dumps(labels, ensure_ascii=False, indent=2))
    for game in selectable:
        name = labels.get(game["rounds"][0]["time"])
        if name:
            game["server"] = name + "（手动标注）"


def magazine_bins(mag):
    """Allocate each callback to the most recent unused observed round, never a future one."""
    name, capacity, start, fired, *marks = mag
    if not 0 < fired <= start <= capacity <= 1000:
        return None
    bins = [[0, 0] for _ in range(4)]
    available = []
    used = 0
    for pos in marks:
        if not used <= pos <= fired or not pos:
            return None
        available.extend(range(used, pos))
        used = pos
        if not available:
            return None
        bins[(capacity - start + available.pop()) * 4 // capacity][0] += 1
    for pos in range(fired):
        bins[(capacity - start + pos) * 4 // capacity][1] += 1
    return [name, bins]


def repeated_starts(mags):
    """同枪、同容量、同起点连续四个短段，无法可靠还原本局该枪的弹匣位置。"""
    suspect = set()
    previous = None
    run = 0
    for mag in mags:
        name, capacity, start, fired = mag[:4]
        key = (name, capacity, start)
        if 2 < capacity <= 1000 and 0 < fired <= min(2, start) and start <= capacity:
            run = run + 1 if key == previous else 1
            if run == 4:
                suspect.add(name)
        else:
            run = 0
        previous = key
    return suspect


def dashboard_data(games):
    # Keep the original cache portable. Only put a compact, numeric view in the HTML.
    output = []
    for game in reversed(games):
        rows = []
        for row in game["rounds"]:
            weapons = []
            for part in row["parts"]:
                name, damage, a, b, n = WEAPON.fullmatch(part).groups()
                count = int(n) if damage and n else 0
                entry = [name, int(a), int(b), count]
                if count:
                    hits, fired, *source = row.get("shells", {}).get(name, (None, None))
                    if fired == count:
                        entry.extend([hits, False, source[0] if source else "HP"])
                    elif count == 1 and name in row.get("shellEvents", []):
                        entry.extend([1, True])
                weapons.append(entry)
            raw = row.get("mags", [])
            suspect = repeated_starts(raw) if len(raw) >= 4 else set()
            mags = [x for m in raw if m[0] not in suspect and (x := magazine_bins(m))]
            rows.append([row["time"], row.get("opponent", ""), row.get("uid", ""),
                         bool(row.get("inferred")), row["reason"], weapons, row.get("first"),
                         -1 if suspect else row.get("clip"), mags, bool(row.get("estimated")), row.get("opening", ""),
                         row.get("outcome"), row.get("quality"), sorted(suspect)])
        output.append([game["server"], game["map"], rows])
    return output


def visible_games(games):
    # Keep the original rows in the cache, including their state evidence.
    result = []
    for game in games:
        rows = [r for r in game["rounds"] if not (
            "x76" in game["server"].lower() and r.get("waitingLG") and
            len(r["parts"]) == 1 and r["parts"][0].split()[0] == "lightninggun")]
        if rows:
            result.append(dict(game, rounds=rows))
    return result


def render(games):
    template = (ROOT / "report_template.html").read_text("utf-8")
    bundle = json.dumps(dashboard_data(games), ensure_ascii=False, separators=(",", ":"))
    write_atomic(REPORT, template.replace("<!--DATA-->", bundle.replace("<", r"\u003c")))


if __name__ == "__main__":
    games = collect()
    apply_server_labels(games, "--label" in sys.argv)
    games = visible_games(games)
    render(games)
    print(REPORT, len(games), count_rounds(games))
    if "--build" not in sys.argv:
        webbrowser.open(REPORT.as_uri())
