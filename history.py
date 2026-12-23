"""Build an offline report from local R5 script logs. Python 3.10+."""
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import re
import sys
import webbrowser
import secrets
import time
import threading
from contextvars import ContextVar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
LOGS = ROOT.parent.parent / "platform" / "logs"
ENGLISH = "--en" in sys.argv
REPORT = ROOT / "Stats.html"
CACHE = ROOT / "history.json"
BACKUP = ROOT / "history.backup.json"
LABELS = ROOT / "server_labels.json"
WEAPON = re.compile(r"([\w.-]+)\s+(DMG\s+)?(?:\d+%|--)\s+(\d{1,9})/(\d{1,9})(?:\s+\((\d{1,9}) shells\))?")
PREFIX = re.compile(r"^\[([0-9-]{10} [0-9:]{8})\.\d+\] \[[^\]]+\] Script\(([CU])\):\s*")


JOIN = re.compile(r"Connecting to server: .*?Server Name: (.*?) \| Map: (.*?) \| Playlist:")
LEVEL = re.compile(r"UICodeCallback_FullyConnected: ([^,]+)")
OLD_ROUND = re.compile(r"\[HA\] ROUND (\d+)\s+HIT ")
OLD_HEAD = re.compile(r"(?:\[HA\] )?\d+ / \d+ (single shot hits|shots hit)|DMG .*shell damage")
CACHE_VERSION = 10
SHELL_NAMES = {"mastiff", "shotgun", "energy_shotgun"}


def valid_part(part):
    match = WEAPON.fullmatch(part)
    if not match or not int(match[4]):
        return False
    if match[2]:
        return bool(match[5] and int(match[5]))
    return not match[5] and int(match[3]) <= int(match[4])


request_english = ContextVar("request_english", default=None)


def local(zh, en):
    language = request_english.get()
    return en if (ENGLISH if language is None else language) else zh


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
        self.shell_sources = {}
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
        if self.shell_sources:
            row["shellSources"] = self.shell_sources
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
            self.shell_sources = {}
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
            if match := re.fullmatch(r"\[HA2\] SHELL ([\w.-]+) (EVENT|HP)", line):
                self.shell_sources[match[1]] = match[2]
            elif match := re.fullmatch(r"\[HA2\] SHELL ([\w.-]+) (\d{1,6}) (\d{1,6})(?: (EVENT|HP))?", line):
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
    mode = "wb" if isinstance(content, bytes) else "w"
    handle = NamedTemporaryFile(mode, encoding=None if mode == "wb" else "utf-8", dir=path.parent, delete=False)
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
                    sources = row.get("shellSources", {})
                    if not isinstance(sources, dict) or any(s not in ("HP", "EVENT") for s in sources.values()):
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
            print(local(f"{path.name} 的战绩结构不完整，尝试恢复记录。", f"Invalid history in {path.name}. Attempting recovery."))
        except (OSError, ValueError) as error:
            print(local(f"无法读取 {path.name}，尝试恢复记录。{error}", f"Cannot read {path.name}. Attempting recovery. {error}"))
    if CACHE.exists() or BACKUP.exists():
        raise SystemExit(local("战绩缓存和备份均无法读取，已保留原文件。", "History and backup unreadable. Both files preserved."))
    return {}, False


def count_rounds(games):
    return sum(len(g["rounds"]) for g in games)


def collect():
    cache, original_ok = load_cache()
    if not LOGS.is_dir() and not cache:
        raise SystemExit(local(f"找不到日志目录 {LOGS}", f"Log directory missing: {LOGS}"))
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
            print(local(f"{key} 的日志不完整，保留已存战绩。", f"Incomplete log for {key}. Saved results retained."))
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
            raise ValueError(local("标注文件格式错误", "Invalid server labels"))
    except (OSError, ValueError) as exc:
        if edit:
            raise SystemExit(local(f"无法读取标注，原文件保留。{exc}", f"Cannot read labels. Original retained. {exc}")) from exc
        print(local(f"本次暂不应用服务器标注，原文件保留。{exc}", f"Skipping server labels. Original retained. {exc}"))
        labels = {}
    selectable = [g for g in games if g["server"] == "未知"]
    if edit and selectable:
        for index, game in enumerate(selectable, 1):
            stamp = game["rounds"][0]["time"]
            print(index, stamp, game["map"], len(game["rounds"]), local("小局", "rounds"), labels.get(stamp, local("未知", "Unknown")))
        selection = input(local("输入要标注的场次编号，多个用空格分隔，直接回车取消：", "Enter match numbers separated by spaces, or press Enter to cancel: ")).split()
        if selection:
            if not all(i.isdecimal() and 1 <= int(i) <= len(selectable) for i in selection):
                raise SystemExit(local("场次编号无效，没有修改。", "Invalid match number. Nothing changed."))
            name = input(local("输入服务器名，输入 - 清除标注：", "Server name or - to clear: ")).strip()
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
    # Repeated short segments make magazine positions unreliable.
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
                    # Old hit counts only identify missed damage samples. Never export them.
                    source = row.get("shellSources", {}).get(name)
                    missing = bool(re.search(r"\bDMG\s+--", part))
                    if source is None:
                        hits, fired, *old_source = row.get("shells", {}).get(name, (None, None))
                        if fired == count:
                            source = old_source[0] if old_source else "HP"
                            missing |= bool(hits and not entry[1])
                        elif count == 1 and name in row.get("shellEvents", []):
                            missing |= not entry[1]
                    if missing:
                        entry[1] = None
                    entry.append(source or "HP")
                elif name in SHELL_NAMES:
                    entry[1] = None  # Count-only legacy data has no damage measurement.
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


def english_template(template):
    labels = json.loads(Path(__file__).with_name("en.json").read_text("utf-8"))
    # Match longer phrases first. Never run substitutions on player data.
    pattern = "|".join(map(re.escape, sorted(labels, key=len, reverse=True)))
    return re.sub(pattern, lambda m: labels[m[0]], template)


def render(games):
    template = Path(__file__).with_name("report_template.html").read_text("utf-8")
    # Localize only trusted UI code. Both views read one escaped JSON payload.
    head, rest = template.split("<!--LOCALE_START-->")
    view, tail = rest.split("<!--LOCALE_END-->")
    if ENGLISH:
        head = english_template(head)
    template = (head + view.replace("LOCALE_ID", "zh")
                + english_template(view).replace("LOCALE_ID", "en") + tail)
    template = template.replace("<!--HUD-->", json.dumps([default_layout(), HUD_WIDTHS]))
    bundle = json.dumps(dashboard_data(games), ensure_ascii=False, separators=(",", ":"))
    write_atomic(REPORT, template.replace("<!--DATA-->", bundle.replace("<", r"\u003c")))


HUD_FIELD = re.compile(rb'"hap_hud_scale"\s*\{[^{}]*"Values"\s*\{\s*"default"\s*"([0-9]{2,3})"')


HUD_LANGUAGE = re.compile(rb'"hap_panel_language"\s*\{[^{}]*"Values"\s*\{\s*"default"\s*"([012])"')


def language_field(raw):
    match = HUD_LANGUAGE.search(raw)
    if raw.count(b'"hap_panel_language"') != 1 or not match:
        raise ValueError(local("请更新插件清单和游戏脚本。", "Update the mod manifest and game scripts."))
    return match


def hud_value(raw):
    match = HUD_FIELD.search(raw)
    if (raw.count(b'"hap_hud_scale"') != 1 or not match or
            not 30 <= int(match[1]) <= 100 or b'"id" "HitAccuracy"' not in raw):
        raise ValueError(local("插件清单不兼容，请检查版本。", "Incompatible mod manifest. Check the version."))
    return match


# Fixed decimal widths. The engine reads one string per visual row.
BOARD_SPEC = [(3, 0, 999), (3, 0, 999), (3, 0, 100), *[(3, 0, 255)] * 3,
              (2, 0, 48), (2, 0, 24), (1, 0, 1)]
CELL_SPEC = [(1, 0, 1), (3, 0, 759), (3, 0, 319), (2, 16, 72),
             (1, 0, 1), *[(3, 0, 255)] * 3]
HUD_KEYS = ("board", "head", "total", "row1", "row2", "row3", "damage")
HUD_SPECS = [BOARD_SPEC] + [CELL_SPEC * 4] * 5 + [CELL_SPEC * 2]
HUD_WIDTHS = [55, 46, 31, 31, 67, 40, 25, 25] + [67, 40, 25, 25] * 3 + [59, 40]


def default_layout():
    white = [204, 227, 255]
    main = [white, [255, 184, 26], [38, 255, 153], white]
    rows = [(12, [30, 28, 28, 28], main), (43, [36, 58, 50, 50], main),
            (112, [34, 36, 36, 36], [[31, 194, 255]] * 4),
            (159, [34, 36, 36, 36], [[255, 115, 41]] * 4),
            (206, [34, 36, 36, 36], [[199, 128, 255]] * 4),
            (253, [30, 30], [white, white])]
    cells = []
    for i, (y, fonts, colors) in enumerate(rows):
        for x, font, color in zip([24, 294, 512, 634], fonts, colors):
            cells.append([1, x, {36: 59, 58: 43, 50: 48}[font] if i == 1 else y,
                          font, 0, *color])
    return [[500, 173, 86, 1, 3, 7, 22, 11, 1], *cells]


def encode_layout(layout):
    if (type(layout) is not list or len(layout) != 23 or
            any(type(item) is not list or len(item) != (8 if i else 9)
                for i, item in enumerate(layout))):
        raise ValueError(local("布局结构无效。", "Invalid layout structure."))
    groups = [layout[0]] + [sum(layout[i:i+4], []) for i in range(1, 23, 4)]
    result = []
    for group, spec in zip(groups, HUD_SPECS):
        parts = []
        for value, (width, lo, hi) in zip(group, spec):
            if type(value) is not int or not lo <= value <= hi:
                raise ValueError(local("布局参数超出范围。", "Layout value out of range."))
            parts.append(str(value).zfill(width))
        result.append(("H" + "".join(parts)).encode())
    for item, factor in zip(layout[1:], HUD_WIDTHS):
        _, x, y, font = item[:4]
        if x * 10 + factor * font > 7600 or y + font > 320:
            raise ValueError(local("文字超出面板边界。", "Text extends beyond the panel."))
    if not any(item[0] for item in layout[1:17]):
        raise ValueError(local("请至少保留一个双普通枪也能显示的项目。", "Keep at least one item visible for two regular guns."))
    return result


def layout_fields(raw):
    fields, layout = [], []
    for key, spec in zip(HUD_KEYS, HUD_SPECS):
        name = b'"hap_ui_' + key.encode() + b'"'
        field = re.search(name + rb'\s*\{[^{}]*"Values"\s*\{\s*"default"\s*"(H[0-9]+)"', raw)
        if raw.count(name) != 1 or not field or len(field[1]) != 1 + sum(w for w, _, _ in spec):
            raise ValueError(local("布局清单不兼容。", "Incompatible layout manifest."))
        fields.append(field)
        pos, values = 1, []
        for width, _, _ in spec:
            values.append(int(field[1][pos:pos+width]))
            pos += width
        if key == "board":
            layout.append(values)
        else:
            layout.extend(values[i:i+8] for i in range(0, len(values), 8))
    encode_layout(layout)
    return fields, layout


def replace_fields(raw, fields, values):
    for field, value in sorted(zip(fields, values), key=lambda pair: pair[0].start(1), reverse=True):
        raw = raw[:field.start(1)] + value + raw[field.end(1):]
    return raw


def panel_settings(change=None):
    path = ROOT / "mod.vdf"
    if path.is_symlink() or path.resolve().parent != ROOT:
        raise ValueError(local("插件清单路径异常。", "Unexpected manifest path."))
    raw = path.read_bytes()
    scale = hud_value(raw)
    fields, layout = layout_fields(raw)
    language = language_field(raw)
    current = {"size": int(scale[1]), "layout": layout, "language": int(language[1])}
    if change is None:
        return current
    if (type(change) is not dict or set(change) != {"size", "layout", "language", "previous"} or
            type(change["language"]) is not int or change["language"] not in (0, 1, 2) or
            type(change["size"]) is not int or not 30 <= change["size"] <= 100):
        raise ValueError(local("尺寸或布局无效。", "Invalid size or layout."))
    values = encode_layout(change["layout"])
    if change["previous"] != current or path.read_bytes() != raw:
        raise ValueError(local("配置已变化，请重新读取后再应用。", "Settings changed. Reload before applying."))
    updated = replace_fields(raw, [language, scale, *fields],
                             [str(change["language"]).encode(), str(change["size"]).encode(), *values])
    if updated != raw:
        write_atomic(path, updated)
    if path.read_bytes() != updated:
        raise OSError(local("配置回读不一致", "Saved settings did not match."))
    return {"size": int(hud_value(updated)[1]), "layout": layout_fields(updated)[1],
            "language": int(language_field(updated)[1])}


class ReportHandler(BaseHTTPRequestHandler):
    timeout = 4

    def log_message(self, *args):
        pass

    def reply(self, code, data):
        html = isinstance(data, bytes)
        body = data if html else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src blob: data: 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        server = self.server
        if self.headers.get("Host") != server.host:
            return self.reply(403, {})
        if self.command == "GET" and self.path == server.route:
            server.active = time.monotonic()
            return self.reply(200, REPORT.read_bytes())
        if self.path != server.route + "layout":
            return self.reply(404, {})
        if self.command == "POST" and (self.headers.get("Origin") != "http://" + server.host or
                self.headers.get("Content-Type") != "application/json"):
            return self.reply(403, {})
        language = self.headers.get("Accept-Language")
        token = request_english.set(language == "en" if language in ("zh-CN", "en") else None)
        try:
            if self.command == "POST":
                n = int(self.headers.get("Content-Length", "0"))
                if not 1 <= n <= 4096:
                    return self.reply(400, {})
                data = json.loads(self.rfile.read(n))
                if not isinstance(data, dict):
                    return self.reply(400, {})
                with server.settings_lock:
                    settings = panel_settings(data)
            else:
                settings = panel_settings()
        except ValueError as exc:
            return self.reply(400, {"error": str(exc)})
        except OSError:
            return self.reply(500, {"error": local("无法读写 mod.vdf，请检查插件目录与写入权限。", "Cannot access mod.vdf. Check folder permissions.")})
        finally:
            request_english.reset(token)
        server.active = time.monotonic()
        self.reply(200, settings)

    do_POST = do_GET


def report_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), ReportHandler)
    server.settings_lock = threading.Lock()
    server.host = f"127.0.0.1:{server.server_port}"
    server.route = "/" + secrets.token_urlsafe(24) + "/"
    server.active = time.monotonic()
    server.timeout = 1
    return server


def open_report():
    try:
        server = report_server()
    except OSError:
        print(local("无法启动本机设置服务，打开只读战绩。", "Local settings service unavailable. Opening read-only report."))
        webbrowser.open(REPORT.as_uri())
        return
    with server:
        url = "http://" + server.host + server.route
        print(local("设置服务仅本机可用，关闭此窗口或闲置 15 分钟后停止。", "Local settings service stops when this window closes or after 15 idle minutes."), url, flush=True)
        webbrowser.open(url)
        while time.monotonic() - server.active < 900:
            server.handle_request()


if __name__ == "__main__":
    if sys.argv[1:2] in (["--bridge-check"], ["--bridge-restore"]):
        import build_damage_bridge as bridge
        bridge.ROOT = ROOT
        sys.argv[1] = sys.argv[1][9:]
        try:
            sys.exit(bridge.main())
        except (ValueError, KeyError, OSError) as exc:
            sys.exit(f"HitAccuracy: {exc}")
    games = collect()
    apply_server_labels(games, "--label" in sys.argv)
    games = visible_games(games)
    render(games)
    print(REPORT, len(games), count_rounds(games))
    if "--build" not in sys.argv:
        open_report()
