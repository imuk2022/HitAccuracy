"""Offline parser and event relay tests. All installation tests use temporary files."""
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
from pathlib import Path
import unittest

import build_damage_bridge as bridge
import history


def read_rows(lines):
    prefix = "[2026-12-14 01:20:51.880] [30.0] Script(C):[HA2] "
    raw = [(prefix + line + "\n").encode() for line in lines]
    games = history.LogReader().read(raw)
    return history.dashboard_data(games)[0][2]


class TelemetryTests(unittest.TestCase):
    def test_v056_panel_recall_does_not_change_gun_totals(self):
        prefix = "[2026-12-18 13:24:49.299] [1462.396] Script(C):"
        lines = [
            "[HA] loaded v2 mod=0.5.6",
            "[HA2] OUTCOME EVENT 0",
            "[HA2] ROUND KILL | r97   37%   9/24; pdw   70%   7/10",
            "[HA] ROUND 12   HIT 47.1%", "[HA] GUN TOTAL    16 / 34",
            "[HA][DBG] popup submitted  ROUND 12   HIT 47.1%",
            "[HA][DBG] popup cleared  elapsedMs=2500",
            "[HA] LAST ROUND 12   HIT 47.1%", "[HA] panel fallback",
            "[HA][DBG] popup submitted  LAST ROUND 12   HIT 47.1%",
        ]
        games = history.LogReader().read((prefix + line + "\n").encode() for line in lines)
        row, = history.dashboard_data(games)[0][2]
        self.assertEqual(row[5], [["r97", 9, 24, 0], ["pdw", 7, 10, 0]])

    def test_v055_diagnostics_do_not_add_hits_or_rounds(self):
        prefix = "[2026-12-18 12:23:46.346] [1876.665] Script(C):"
        lines = [
            "[HA] loaded v2 mod=0.5.5",
            "[HA][DBG] round 1 start  src=DUEL_ENEMY  gs=Playing",
            "[HA][DBG] shot  r97  +3  round=0/3  batches=1",
            "[HA][DBG] hit   r97  A  hits/shots=1/3  acc=33%  batchLeft=2  credit=1  ageMs=80  type=1024",
            "[HA][DBG] gun repeat position  gapMs=50  types=1024/1024  shots=3",
            "[HA][DBG] hit   r97  A  hits/shots=2/3  acc=66%  batchLeft=1  credit=2  ageMs=130  type=1024",
            "[HA][DBG] clip read failed  stage=count  round=1",
            "[HA2] TRAIN 80 0 r97", "[HA2] MAG r97 24 24 3 3 3",
            "[HA2] OUTCOME NONE 0", "[HA2] ROUND SELF_DOWN | r97 66% 2/3",
            "[HA][DBG] popup submitted  ROUND 1   HIT 66.7%",
            "[HA][DBG] popup cleared  elapsedMs=2500",
        ]
        games = history.LogReader().read((prefix + line + "\n").encode() for line in lines)
        row, = history.dashboard_data(games)[0][2]
        self.assertEqual(row[5:8], [[["r97", 2, 3, 0]], 80, 0])

    def test_same_state_duels_and_recall(self):
        prefix = "[2026-12-18 10:15:44.100] [123.456] Script(C):"
        lines = [
            "[HA] loaded v2 mod=0.5.4",
            "[HA2] TRAIN 73 -1 r97", "[HA2] MAG r97 24 24 4 3 4",
            "[HA2] OUTCOME NONE 0", "[HA2] OPPONENT 1 | A",
            "[HA2] ROUND DUEL_ENEMY | r97 50% 2/4",
            "[HA][DBG] popup cleared  elapsedMs=750",
            "[HA] LAST ROUND 1   HIT 50.0%",
            "[HA][DBG] popup submitted  LAST ROUND 1   HIT 50.0%",
            "[HA2] TRAIN 66 -1 pdw", "[HA2] MAG pdw 30 30 3 2",
            "[HA2] OUTCOME NONE 0", "[HA2] OPPONENT 2 | B",
            "[HA2] ROUND DUEL_LOADOUT | pdw 33% 1/3",
        ]
        games = history.LogReader().read((prefix + line + "\n").encode() for line in lines)
        first, second = history.dashboard_data(games)[0][2]
        self.assertEqual(first[1:6], ["A", "1", False, "DUEL_ENEMY", [["r97", 2, 4, 0]]])
        self.assertEqual(second[1:6], ["B", "2", False, "DUEL_LOADOUT", [["pdw", 1, 3, 0]]])

    def test_v053_popup_and_debug_are_not_extra_rounds(self):
        prefix = "[2026-12-17 20:01:02.123] [10.125] Script(C):"
        lines = [
            "[HA] loaded v2 mod=0.5.3",
            "[HA][DBG] shield break  type=263328  shots=3",
            "[HA][DBG] shield pair merged  type=263328  shots=3",
            "[HA2] TRAIN 42 1 volt_smg", "[HA2] MAG volt_smg 24 24 3 3",
            "[HA2] OUTCOME EVENT 0", "[HA2] ROUND KILL | volt_smg   33%   1/3",
            "[HA] ROUND 1   HIT 33.3%", "[HA][DBG] popup submitted  ROUND 1   HIT 33.3%",
            "[HA2] OUTCOME NONE 0", "[HA2] SHELL mastiff 1 1 HP",
            "[HA2] ROUND SELF_DOWN | pdw   50%   1/2; mastiff   DMG 0%   0/95   (1 shells)",
            "[HA] ROUND 2   HIT 50.0%", "[HA] popup failed",
        ]
        games = history.LogReader().read((prefix + line + "\n").encode() for line in lines)
        first, second = history.dashboard_data(games)[0][2]
        self.assertEqual(first[5:8], [[["volt_smg", 1, 3, 0]], 42, 1])
        self.assertEqual(first[11], ["EVENT", False, []])
        self.assertEqual(second[5], [["pdw", 1, 2, 0], ["mastiff", 0, 95, 1, 1, False, "HP"]])
        self.assertEqual(second[11], ["NONE", False, []])

    def test_outcomes_and_legacy(self):
        rows = read_rows([
            "TRAIN 52 1 pdw", "MAG pdw 30 30 2 1 2", "OUTCOME EVENT 1",
            "AUDIT pdw 3 2", "ROUND KILL | pdw   100%   2/2",
            "OUTCOME NONE 1", "ROUND SELF_DOWN | pdw   50%   1/2",
            "OUTCOME HP 0", "SHELL shotgun 1 2 EVENT",
            "ROUND KILL | shotgun   DMG 50%   56/112   (2 shells)",
            "AUDIT_EMPTY pdw 1 0", "ROUND RESPAWN | pdw   0%   0/1",
        ])
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0][6:8], [52, 1])
        self.assertEqual(rows[0][11], ["EVENT", True, [["pdw", 3, 2]]])
        self.assertEqual(rows[1][11], ["NONE", True, []])
        self.assertEqual(rows[2][11], ["HP", False, []])
        self.assertEqual(rows[2][5][0][-1], "EVENT")
        self.assertIsNone(rows[3][11])

    def test_incomplete_metadata(self):
        rows = read_rows(["OUTCOME EVENT 0", "AUDIT pdw 3 2", "ROUND malformed",
                          "TRAIN -1 0 pdw", "OUTCOME NONE 0", "AUDIT pdw -1 5",
                          "ROUND SELF_DOWN | pdw   0%   0/5"])
        self.assertEqual(rows[0][11], ["NONE", False, []])
        self.assertEqual(rows[0][7], 0)

    def test_quality_and_orphan_header(self):
        rows = read_rows(["TRAIN 11 1 pdw", "OUTCOME EVENT 0", "OPPONENT 8 | stale",
                          "TRAIN 25 0 r97", "OUTCOME NONE 0", "QUALITY 1 1 2 3 4",
                          "ROUND SELF_DOWN | r97   50%   5/10",
                          "ROUND MALFORMED | r97   120%   12/10",
                          "ROUND RESPAWN | pdw   0%   0/1"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][1:3], ["", ""])
        self.assertEqual(rows[0][12], [1, 1, 2, 3, 4])
        self.assertIsNone(rows[1][12])

    def test_partial_log_and_cache_recovery(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            sess = root / "logs" / "session"
            sess.mkdir(parents=True)
            log = sess / "script.log"
            cache, backup = root / "history.json", root / "history.backup.json"
            raw = b"[2026-12-14 01:20:51.880] [30.0] Script(C):[HA2] ROUND KILL | pdw 50% 1/2"
            with patch.multiple(history, CACHE=cache, BACKUP=backup, LOGS=root / "logs"):
                log.write_bytes(raw + b"\n" + raw)
                self.assertEqual(history.count_rounds(history.collect()), 1)
                log.write_bytes(raw + b"\n" + raw + b"\n")
                self.assertEqual(history.count_rounds(history.collect()), 2)
                log.write_bytes(b"")
                self.assertEqual(history.count_rounds(history.collect()), 2)
                saved = backup.read_bytes()
                cache.write_text('{"session":{"games":[{"rounds":[]}]}}')
                self.assertEqual(history.count_rounds(history.collect()), 1)
                self.assertEqual(saved, backup.read_bytes())

    def test_waiting_lg_and_real_duel(self):
        rows = [{"parts": ["lightninggun 0% 0/1"], "waitingLG": True},
                {"parts": ["lightninggun 50% 1/2"]}]
        games = [dict(server="EUW x76", rounds=rows)]
        self.assertEqual(history.visible_games(games)[0]["rounds"], rows[1:])
        self.assertEqual(len(rows), 2)

    def test_repeated_magazine_starts(self):
        for mag in ("MAG r97 24 19 2 1", "MAG wingman 5 5 1 1"):
            name = mag.split()[1]
            row, = read_rows([f"TRAIN 52 0 {name}", *([mag] * 4), "MAG pdw 30 15 6",
                              f"ROUND SELF_DOWN | {name}   40%   4/10"])
            self.assertEqual(row[5][0][:3], [name, 4, 10])
            self.assertEqual(row[6:8], [52, -1])
            self.assertEqual(row[13], [name])
            self.assertEqual([m[0] for m in row[8]], ["pdw"])

    def test_magazine_streak_reset(self):
        short = ["pdw", 30, 30, 1]
        for other in (["pdw", 30, 30, 3], ["pdw", 30, 15, 1],
                      ["pdw", 32, 30, 1], ["r97", 24, 24, 1]):
            self.assertFalse(history.repeated_starts([short]*3 + [other] + [short]*3))
        self.assertFalse(history.repeated_starts([["tiny", 2, 2, 1]] * 6))

    def test_magazine_bounds(self):
        self.assertIsNone(history.magazine_bins(["pdw", 30, 12, 13]))
        self.assertIsNone(history.magazine_bins(["pdw", 30, 30, 2, 1, 1]))
        self.assertEqual(history.magazine_bins(["pdw", 8, 4, 4, 2, 2, 4])[1],
                         [[0, 0], [0, 0], [2, 2], [1, 2]])


class ClientSourceTests(unittest.TestCase):
    """只检查脚本约束和执行顺序，不能替代 R5 编译及实机检查。"""

    @classmethod
    def setUpClass(cls):
        cls.script = (bridge.ROOT / "scripts/vscripts/cl_hit_accuracy.gnut").read_text("utf-8")

    def body(self, name):
        return self.script.split(f" function {name}(", 1)[1].split("\n}", 1)[0]

    def test_shield_pair_needs_a_matched_gun_hit(self):
        damage = self.body("HA_ProcessDamage")
        pair, match = damage.split("int batch = HA_MatchShot")
        for token in ("!file.directDamage", "HA_DF_SHIELD_BREAK", "HA_DF_BYPASS_SHIELD",
                      "HA_DF_SHOTGUN", "previousBreak == victim", "file.breakTime == now",
                      "file.breakPosition == damagePosition", "file.breakShots == file.rShots",
                      "HA_ObserveOutcome( damageType, file.breakMag )"):
            self.assertIn(token, pair)
        self.assertIn("file.breakVictim = null", pair)
        self.assertIn("file.breakVictim = null", self.body("HA_ClearTracking"))
        self.assertLess(match.index("HA_AddHit("), match.index("file.breakVictim = victim"))
        self.assertIn("spill && HA_ShellFull( weaponName ) == 0", match)
        self.assertEqual(damage.count("HA_AddHit("), 1)

    def test_lethal_clip_cutoff_and_round_popup(self):
        poll = self.body("HA_PollShots")
        self.assertLess(poll.index("!file.roundActive || file.killEvent"), poll.index("GetActiveWeapon"))
        self.assertLess(poll.index("HA_WaitingLG("), poll.index("file.rShots == 0 && file.roundPopup"))
        self.assertNotIn("HA_ClearPopup()", poll)
        self.assertLess(poll.index("HA_NextDuelPopup()"), poll.index("HA_AddShots("))
        damage = self.body("HA_ProcessDamage")
        self.assertLess(damage.index("HA_PollShots("), damage.index("HA_ObserveOutcome("))
        end = self.body("HA_EndRound")
        self.assertLess(end.index("HA_LogRound("), end.index("HA_MinShots()"))
        begin = self.body("HA_BeginRound")
        self.assertNotIn("HA_ClearPopup", begin)
        self.assertLess(begin.index("file.last1v1 == HA_1V1_MATCHING"), begin.index("HA_NextDuelPopup()"))
        self.assertLess(begin.index("HA_NextDuelPopup()"), begin.index("HA_ClearRound()"))
        self.assertIn('HA_BeginRound( "RESPAWN" )', self.body("HA_OnYouRespawned"))
        self.assertNotIn("AnnouncementFromClass(", self.script)
        self.assertIn("cockpit_console_text_top_left.rpak", self.body("HA_HudText"))
        self.assertIn("RUI_SORT_SCREENFADE + 2", self.body("HA_HudText"))
        self.assertIn("now >= file.popupUntil", self.body("HA_Watcher"))
        self.assertEqual(self.script.count("thread HA_Watcher()"), 1)

    def test_local_weapon_clip_guard_and_rebase(self):
        poll = self.body("HA_PollShots")
        self.assertEqual(self.script.count(".GetWeaponPrimaryClipCount()"), 1)
        before, after = poll.split("clip = weapon.GetWeaponPrimaryClipCount()")
        for gate in ("!IsValid( player )", "!IsLocalClientPlayer( player )", "player != GetLocalViewPlayer()",
                     "!IsValid( weapon )", "weapon.GetWeaponOwner() != player", "mp_weapon_melee_survival"):
            self.assertIn(gate, before)
        self.assertLess(before.index("try"), before.index("GetActiveWeapon"))
        failure, normal = after.split("if ( weapon != file.lastWeapon )")
        self.assertIn("catch ( error )", failure)
        self.assertIn("file.lastWeapon = null", failure)
        self.assertNotIn("HA_ClearTracking", poll)
        self.assertLess(normal.index("file.lastClip = clip"), normal.index("int delta"))
        burst = self.body("HA_RecordBurst")
        self.assertLess(burst.index("try"), burst.index("GetWeaponPrimaryClipCountMax()"))
        self.assertIn('HA_ClipError( "capacity" )', burst)
        self.assertLess(poll.index("HA_RecordBurst("), poll.index("HA_AddShots("))

    def test_read_deadline_cannot_extend_or_restart(self):
        popup = self.body("HA_Popup")
        self.assertIn('file.popupReadUntil = file.popupSince + float( GetConVarInt( "hap_popup_read_ms" ) ) / 1000.0', popup)
        self.assertIn('isRound ? "LAST " + title : title', popup)
        self.assertLess(popup.index("HA_ClearPopup()"), popup.index("HA_RoundPanel("))
        rematch = self.body("HA_NextDuelPopup")
        self.assertIn("!file.roundPopup", rematch)
        self.assertIn("if ( file.popupUntil > file.popupReadUntil )", rematch)
        self.assertLess(rematch.index("file.popupUntil = file.popupReadUntil"), rematch.index("Time() >= file.popupUntil"))
        self.assertNotIn("file.popupReadUntil =", rematch)
        manifest = (bridge.ROOT / "mod.vdf").read_text("utf8")
        self.assertRegex(manifest, r'(?s)"hap_popup_read_ms".*?"default"\s+"2500"')

    def test_panel_uses_separate_columns_and_original_counts(self):
        report = self.body("HA_BuildReport")
        for source in ("row.hits = hits[ name ]", "row.shots = fired", "report.rows.append( row )"):
            self.assertIn(source, report)
        panel = self.body("HA_RoundPanel")
        self.assertIn("count == 1 ? 0 : count", panel)
        self.assertIn("report.shellHits : report.gunHits", panel)
        self.assertIn("report.shellShots : report.gunShots", panel)
        self.assertIn("report.missingDamage", panel)
        self.assertIn("HA_DisplayPct( row.hits, row.shots )", panel)
        for column in ("labelX", "pctX", "hitsX", "shotsX"):
            self.assertGreaterEqual(panel.count(", " + column + ","), 3)
        self.assertIn("58.0, gold", panel)
        self.assertIn("50.0, mint", panel)
        aliases = self.body("HA_HudName")
        self.assertIn('case "r97": return "R-99"', aliases)
        self.assertIn('case "pdw": return "Prowler"', aliases)
        self.assertNotIn("HA_HudName", self.body("HA_LogRound"))

    def test_panel_cleanup_fallback_and_snapshot(self):
        for name in ("HA_RoundPanel", "HA_HudText"):
            body = self.body(name)
            self.assertLess(body.index("RuiCreate("), body.index("file.popupParts.append("))
            self.assertLess(body.index("file.popupParts.append("), body.index("RuiSet"))
        release = self.body("HA_ReleaseHud")
        self.assertLess(release.index("RuiDestroyIfAlive"), release.index("RuiTopology_Destroy"))
        self.assertIn("file.popupParts.clear()", release)
        popup = self.body("HA_Popup")
        self.assertLess(popup.index("HA_ReleaseHud()"), popup.index("HA_HudText("))
        self.assertIn("isRound || recall", popup)
        self.assertIn("file.lastHudRound = file.roundNum", self.body("HA_PrintSummary"))
        self.assertIn("file.lastResults.clear()", self.body("HA_ResetMatch"))
        self.assertNotIn("file.lastResults.clear()", self.body("HA_ClearRound"))
        self.assertIn("file.lastDetails, false, true", self.body("HA_PollTriggers"))

    def test_credit_logged_only_after_consumption(self):
        self.assertIn("record.lastShot = file.rShots", self.body("HA_AddShots"))
        hit = self.body("HA_AddHit")
        self.assertLess(hit.index(".remaining - 1"), hit.index("int credit ="))
        self.assertLess(hit.index("if ( HA_DebugOn() )"), hit.index("int credit ="))
        self.assertIn("lastShot - file.batches[ batch ].remaining", hit)
        self.assertIn("credit=%d  ageMs=%d  type=%d", hit)
        damage = self.body("HA_ProcessDamage")
        self.assertLess(damage.index("gun repeat position"), damage.index("HA_AddHit("))

    def test_duel_snapshot_lifetime(self):
        self.assertIn("HA_CaptureDuel( player )", self.body("HA_PollShots"))
        self.assertNotIn("HA_ClearDuelSnapshot", self.body("HA_ClearTracking"))
        self.assertIn("HA_ClearDuelSnapshot", self.body("HA_ClearRound"))
        pair = self.body("HA_CheckPair")
        for token in ("file.pendingEnd", "file.last1v1 != HA_1V1_MATCHING", "file.lastFsdm != 0",
                      "file.hadBothGuns", "!changed && !replaced", "!IsAlive( player )"):
            self.assertIn(token, pair)
        for slot in ("first", "second"):
            for previous in ("duelPrimary", "duelSecondary"):
                self.assertIn(f"{slot} != file.{previous}", pair)
        self.assertLess(pair.index("HA_EndRound("), pair.index("HA_BeginRound("))
        self.assertIn("DUEL_ALIVE", self.body("HA_PollLifeState"))

    def test_damage_identity_before_hit(self):
        damage = self.body("HA_ProcessDamage")
        self.assertLess(damage.index("victim != file.duelEnemy"), damage.index("HA_MatchShot("))
        conflict = damage.split("shotgun flag on gun batch", 1)[1].split("HA_AddHit(", 1)[0]
        self.assertLess(conflict.index("batch = -2"), conflict.index("HA_ObserveOutcome("))
        self.assertIn("if ( batch >= 0 )", conflict)


class RelayTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "backups"
        self.base = self.root / "platform"
        live = history.ROOT.parent.parent
        if not (live / "platform/scripts/vscripts").is_dir():
            live = Path(r"E:\R5\R5R Library\LIVE")
        self.orig = {}
        for rel in bridge.FILES:
            data = (live / "platform" / rel).read_bytes()
            if bridge.MARK in data:
                data = bridge.backup_info(live / "mods/HitAccuracy/backups/bridge", rel, data)
            self.orig[rel] = data
            bridge.atomic(self.base / rel, data)

    def operate(self, action):
        return bridge.operate(self.root, self.folder, action)

    def snapshot(self):
        return {rel: (self.base / rel).read_bytes() for rel in bridge.FILES}

    def simulate_legacy_files(self):
        for rel, original in self.orig.items():
            marked = original + b"\n" + bridge.MARK + b"start\n"
            key = bridge.digest(original)
            bridge.atomic(self.folder / (key + ".orig"), original)
            record = dict(path=rel.as_posix(), original=key)
            bridge.atomic(self.folder / (bridge.digest(marked) + ".json"), json.dumps(record).encode())
            bridge.atomic(self.base / rel, marked)

    def test_stable_client(self):
        script = bridge.ROOT / "scripts/vscripts/cl_hit_accuracy.gnut"
        self.assertEqual(bridge.digest(script.read_bytes()),
                         "cacb1c00372ca7b7bfebf16e16c5beed9f4bec2acb7babbc320a1dace92feb02")
        self.assertNotIn("getroottable()", script.read_text("utf-8"))
        self.assertNotIn("expect void functionref", script.read_text("utf-8"))
        self.assertEqual(bridge.digest((bridge.ROOT / "mod.vdf").read_bytes()),
                         "4897adfe9d553f63d99a0ff9f97fa9647fff025d7a61360c67187b0f0769b219")

    def test_script_log_only(self):
        script = (bridge.ROOT / "scripts/vscripts/cl_hit_accuracy.gnut").read_text("utf-8")
        manifest = (bridge.ROOT / "mod.vdf").read_text("utf-8")
        for token in ("DevTextBuffer", "hap_txt", "hap_dump_test", "file.logLines"):
            self.assertNotIn(token, script + manifest)
        for token in ("[HA2] ROUND", "[HA2] OPPONENT", "[HA2] TRAIN", "report.logLines"):
            self.assertIn(token, script)
        self.assertIn('"hap_log"', manifest)

    def test_single_mod_manifest(self):
        self.assertEqual(list(bridge.ROOT.rglob("mod.vdf")), [bridge.ROOT / "mod.vdf"])

    def test_no_installation_in_stable_mode(self):
        with self.assertRaises(ValueError):
            self.operate("install")
        self.assertEqual(self.snapshot(), self.orig)

    def test_restore(self):
        self.simulate_legacy_files()
        self.assertEqual(self.operate("check"), len(self.orig))
        self.assertEqual(self.operate("restore"), len(self.orig))
        self.assertEqual(self.snapshot(), self.orig)
        self.assertEqual(self.operate("restore"), 0)
        self.assertEqual(self.operate("check"), 0)

    def test_foreign_changes(self):
        self.simulate_legacy_files()
        path = self.base / bridge.FILES[-1]
        path.write_bytes(path.read_bytes() + b"\n// other mod\n")
        changed = self.snapshot()
        with self.assertRaises(ValueError):
            self.operate("restore")
        self.assertEqual(self.snapshot(), changed)

    def test_damaged_backup(self):
        self.simulate_legacy_files()
        changed = self.snapshot()
        next(self.folder.glob("*.orig")).write_bytes(b"broken")
        with self.assertRaises(ValueError):
            self.operate("restore")
        self.assertEqual(self.snapshot(), changed)

    def test_partial_failure_rolls_back(self):
        self.simulate_legacy_files()
        before = self.snapshot()
        original_write = bridge.atomic
        def fail(path, data):
            if path == self.base / bridge.FILES[-1]:
                raise OSError("simulated write failure")
            original_write(path, data)
        with patch.object(bridge, "atomic", fail), self.assertRaises(OSError):
            self.operate("restore")
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
