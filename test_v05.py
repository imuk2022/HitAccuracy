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
    def test_damage_only_shells_and_cache(self):
        prefix = "[2026-12-22 00:20:00.000] [30.0] Script(C):"
        lines = ["[HA] loaded v2 mod=0.5.13", "[HA2] OUTCOME NONE 0",
                 "[HA2] SHELL mastiff HP",
                 "[HA2] ROUND SELF_DOWN | mastiff   DMG 2%   10/475   (5 shells)",
                 "[HA] ROUND 1   SHELL DMG 2.1%", "[HA] LAST ROUND 1   SHELL DMG 2.1%"]
        games = history.LogReader().read((prefix + line + "\n").encode() for line in lines)
        row, = games[0]["rounds"]
        self.assertNotIn("shells", row)
        self.assertNotIn("shellEvents", row)
        self.assertEqual(row["shellSources"], {"mastiff": "HP"})
        entry, = history.dashboard_data(games)[0][2][0][5]
        self.assertEqual(entry, ["mastiff", 10, 475, 5, "HP"])
        self.assertEqual(f"{entry[1]/entry[2]:.1%}", "2.1%")
        cache = {"session": {"games": games}}
        self.assertTrue(history.valid_cache(cache))
        row["shellSources"]["mastiff"] = "bad"
        self.assertFalse(history.valid_cache(cache))

    def test_shell_miss_missing_and_legacy(self):
        rows = read_rows([
            "SHELL mastiff EVENT", "ROUND KILL | mastiff DMG -- 0/95 (1 shells)",
            "SHELL mastiff HP", "ROUND SELF_DOWN | mastiff DMG 0% 0/95 (1 shells)",
            "SHELL mastiff 5 5 HP", "ROUND SELF_DOWN | mastiff DMG 2% 10/475 (5 shells); r97 29% 7/24",
            "ROUND SELF_DOWN | mastiff 100% 5/5",
        ])
        self.assertEqual(rows[0][5], [["mastiff", None, 95, 1, "EVENT"]])
        self.assertEqual(rows[1][5], [["mastiff", 0, 95, 1, "HP"]])
        self.assertEqual(rows[2][5], [["mastiff", 10, 475, 5, "HP"], ["r97", 7, 24, 0]])
        self.assertEqual(rows[3][5], [["mastiff", None, 5, 0]])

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
        self.assertEqual(second[5], [["pdw", 1, 2, 0], ["mastiff", None, 95, 1, "HP"]])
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
        self.assertIn("spill && !isShell", match)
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

    def test_no_shell_hit_counter_or_hit_rate(self):
        for token in ("shellConfirmed", "shellHits", "SHELL HIT", "shells hit"):
            self.assertNotIn(token, self.script)
        shell = self.body("HA_AddHit").split("return", 1)[0]
        self.assertIn("HA_EnsureIntKey( file.rWDmg, weaponName )", shell)
        self.assertNotIn("WHits", shell)
        self.assertIn("[HA2] SHELL %s %s", self.body("HA_LogRound"))
        self.assertNotIn("WHits", self.body("HA_LogRound"))
        summary = self.body("HA_PrintSummary")
        self.assertIn("HA_DisplayPct( report.shellDealt, report.shellMax )", summary)
        self.assertIn("report.gunShots == 0 && report.shellShots > 0", summary)
        template = (bridge.ROOT / "report_template.html").read_text("utf8")
        self.assertNotIn("pct(t.sh,t.sn)", template)
        self.assertIn("'EVA-8','23.8%','40','168'", template)

    def test_lethal_shell_sample(self):
        process = self.body("HA_ProcessDamage")
        self.assertIn("firstKill && isShell && !file.directDamage && !file.knockEvent", process)
        self.assertLess(process.index("file.killEvent && ( file.shellTarget != null || file.shellUntil > 0.0 )"), process.index("HA_AddHit("))
        track = self.body("HA_TrackVictim")
        self.assertLess(track.index("now < file.samples[ i ].ignoreUntil"), track.index("total == 1"))
        one = track.split("if ( total == 1 )")[1].split("return")[0]
        self.assertIn("HA_AddShellDamage( weaponName, 1 )", one)
        self.assertIn("file.samples.remove( i )", one)
        self.assertIn("victim == file.duelEnemy", track)
        self.assertIn("file.window < HA_SHELL_SETTLE", track)
        self.assertIn("now > file.shellUntil", self.body("HA_AttributeDamage"))
        self.assertIn("file.shellUntil <= now", self.body("HA_Watcher"))
        self.assertIn("file.shellTarget = null", self.body("HA_ClearTracking"))

    def test_lethal_shell_remainder(self):
        track = self.body("HA_TrackVictim")
        self.assertLess(track.index("victim == file.duelEnemy"), track.index("file.lethalShellRemaining = total"))
        self.assertIn("total <= HA_ShellFull( weaponName ) && !file.otherDamage", track)
        sample = self.body("HA_AttributeDamage")
        self.assertIn("file.lethalShellRemaining = total", sample)
        self.assertEqual(sample.count("file.lethalShellRemaining = 0"), 2)
        end = self.body("HA_EndRound")
        self.assertLess(end.index("HA_AttributeDamage("), end.index("HA_FinishShellDamage()"))
        self.assertLess(end.index("HA_FinishShellDamage()"), end.index("HA_ClearTracking()"))
        finish = self.body("HA_FinishShellDamage")
        self.assertIn("!file.killEvent || file.knockEvent || file.directDamage || file.otherDamage", finish)
        self.assertLess(finish.index("file.lethalShellRemaining = 0"), finish.index("HA_AddShellDamage("))
        self.assertIn("file.lethalShellRemaining = 0", self.body("HA_ClearTracking"))

    def test_shell_popup_no_extra_damage_row(self):
        panel = self.body("HA_RoundPanel")
        for token in ("霰弹伤害", "理论满伤", "SHELL DMG", "MAX DMG", "DMG %"):
            self.assertNotIn(f'"{token}"', panel)
        report = self.body("HA_BuildReport")
        self.assertIn('report.logLines += shortName + "   DMG "', report)
        self.assertNotIn('report.displayLines += shortName + "   DMG "', report)
        template = (bridge.ROOT / "report_template.html").read_text("utf8")
        self.assertNotIn("hudFollow", template)
        self.assertNotIn("SHELL DMG", template)

    def test_missing_shell_samples_excluded_once(self):
        end = self.body("HA_EndRound")
        self.assertLess(end.index("HA_AttributeDamage("), end.index("file.mMissingShots"))
        self.assertLess(end.index("file.mMissingShots"), end.index("HA_MinShots()"))
        self.assertIn("file.mMissingShots.clear()", self.body("HA_ResetMatch"))
        self.assertIn("file.mWDmg, true", self.body("HA_PrintMatch"))
        report = self.body("HA_BuildReport")
        self.assertIn("int maximum = ( fired - missing ) * full", report)
        self.assertIn("report.shellMax += maximum", report)
        self.assertIn("report.shellDealt += dealt", report)
        self.assertIn("file.roundActive && ( name in file.rWDmg )", report)

    def test_panel_uses_separate_columns_and_original_counts(self):
        report = self.body("HA_BuildReport")
        for source in ("row.value = landed", "row.denominator = fired", "row.value = dealt",
                       "row.denominator = maximum", "row.shots = fired", "report.rows.append( row )"):
            self.assertIn(source, report)
        panel = self.body("HA_RoundPanel")
        self.assertIn("count == 1 ? 0 : count", panel)
        self.assertIn("report.shellDealt : report.gunHits", panel)
        self.assertIn("report.shellMax : report.gunShots", panel)
        self.assertIn("row.potential = fired * full", report)
        self.assertIn("row.isShell ? row.potential : row.shots", panel)
        self.assertIn("lastColumn = report.rows[ 0 ].potential", panel)
        self.assertIn("int lastColumn = denominator", panel)
        self.assertIn('messages.append( row.denominator > 0 ? format', panel)
        self.assertIn('messages.append( denominator > 0 ? format', panel)
        self.assertIn("HA_DisplayPct( row.value, row.denominator )", panel)
        layout = self.body("HA_GetHudLayout")
        self.assertIn("slot < 22", layout)
        for key in history.HUD_KEYS:
            self.assertIn(f'GetConVarString( "hap_ui_{key}" )', layout)
        self.assertIn("if ( offsets[ idx ] < 0 )", panel)
        self.assertNotIn("while ( messages.len() < 20 )", panel)
        self.assertIn("HA_HudNumber( board, 4, 3 )", layout)
        self.assertIn('float panelScale = 0.85 * float( GetConVarInt( "hap_hud_scale" ) ) / 100.0', panel)
        for axis in ("width", "height"):
            self.assertIn(f"panelScale / float( size.{axis} )", panel)
        self.assertIn("HA_HudColor( data, start + 10 )", layout)
        self.assertIn("float( item.font ) * panelScale", panel)
        self.assertIn('"thicken", weight', self.body("HA_HudText"))
        aliases = self.body("HA_HudName")
        self.assertIn('case "r97": return "R-99"', aliases)
        self.assertIn('case "pdw": return "Prowler"', aliases)
        self.assertNotIn("HA_HudName", self.body("HA_LogRound"))

    def test_bilingual_damage_headers(self):
        panel = self.body("HA_RoundPanel")
        template = (bridge.ROOT / "report_template.html").read_text("utf8")
        for label in ("命中/伤害", "开火/理论伤害", "HITS/DMG", "FIRED/MAX DMG"):
            self.assertIn(label, panel)
            self.assertIn(label, template)
        self.assertIn("if ( hasShell )", panel)
        self.assertIn('chinese ? "开火" : "FIRED"', panel)
        self.assertIn("if(mixed())head.splice", template)
        self.assertIn("HA_HeaderSize(", panel)
        self.assertIn("dealt, row.potential, fired", self.body("HA_BuildReport"))

    def test_three_weapon_panel(self):
        panel = self.body("HA_RoundPanel")
        self.assertIn("row.isShell = full > 0", self.body("HA_BuildReport"))
        self.assertIn("if ( lines > 3 )", panel)
        self.assertIn("row.isShell != ( group == 1 )", panel)
        self.assertIn("group < 2", panel)
        self.assertNotIn("if ( report.shellShots > 0 )", panel)
        self.assertNotIn("slot >= 20", panel)
        self.assertIn("hap_ui_row3", self.script)
        self.assertEqual(history.HUD_KEYS[-2:], ("row3", "damage"))
        self.assertEqual(len(history.default_layout()), 23)
        self.assertEqual(len(history.HUD_WIDTHS), 22)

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
        self.assertLess(hit.index("if ( file.debug )"), hit.index("int credit ="))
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
                         "20a466a96d9deccecae89e521909d29dee10fc6a4d9fd0a534b4476506612b6f")
        self.assertNotIn("getroottable()", script.read_text("utf-8"))
        self.assertNotIn("expect void functionref", script.read_text("utf-8"))
        manifest = (bridge.ROOT / "mod.vdf").read_bytes()
        # Normalize only validated user settings.
        field = history.hud_value(manifest)
        fields, _ = history.layout_fields(manifest)
        language = history.language_field(manifest)
        baseline = history.replace_fields(manifest, [language, field, *fields],
                                          [b"0", b"60", *history.encode_layout(history.default_layout())])
        self.assertEqual(bridge.digest(baseline),
                         "015b49de5c94d3a5bf884dff35d819d8f942beb271f856b3cf87b9453598d022")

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


class PanelSettingsTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.path = root / "mod.vdf"
        self.original = (bridge.ROOT / "mod.vdf").read_bytes()
        self.path.write_bytes(self.original)
        scope = patch.multiple(history, ROOT=root, REPORT=root / "report.html")
        scope.start()
        self.addCleanup(scope.stop)

    def change(self, size):
        current = history.panel_settings()
        return dict(size=size, layout=history.default_layout(), language=current["language"], previous=current)

    def test_hud_language(self):
        for lang in (2, 1, 0):
            update = self.change(history.panel_settings()["size"])
            update.update(language=lang, layout=update["previous"]["layout"])
            before = self.path.read_bytes()
            self.assertEqual(history.panel_settings(update)["language"], lang)
            self.assertEqual(history.panel_settings()["language"], lang)
            self.assertEqual(self.path.read_bytes(), history.replace_fields(
                before, [history.language_field(before)], [str(lang).encode()]))
        for bad in (True, -1, 3, 1.0, "2", None):
            with self.assertRaises(ValueError):
                history.panel_settings(dict(self.change(60), language=bad))
        stale = self.change(60)
        history.panel_settings(dict(stale, language=2))
        with self.assertRaises(ValueError):
            history.panel_settings(stale)

    def test_roundtrip_and_limits(self):
        initial = history.panel_settings()
        for size in (100, 30, 65, 60):
            update = self.change(size)
            update["layout"][6] = [1, 528, 262, 58, 1, 171, 69, 254]
            update["layout"][12][0] = 0
            update["layout"][0][2] = 0
            self.assertEqual(history.panel_settings(update)["size"], size)
            self.assertEqual(history.panel_settings()["layout"], update["layout"])
        history.panel_settings(dict(initial, previous=history.panel_settings()))
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_reject_invalid_stale_or_duplicate(self):
        for size in (True, 29, 101, "60", 60.0, None):
            with self.assertRaises(ValueError):
                history.panel_settings(self.change(size))
        change = self.change(62)
        change["previous"]["layout"][1][0] ^= 1
        with self.assertRaises(ValueError):
            history.panel_settings(change)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.path.write_bytes(self.original * 2)
        with self.assertRaises(ValueError):
            history.panel_settings()
        self.assertEqual(self.path.read_bytes(), self.original * 2)

    def test_layout_validation(self):
        for index, value in enumerate([2, 529, 263, 73, True, -1, 256, "1"]):
            change = self.change(60)
            change["layout"][6][index] = value
            with self.assertRaises(ValueError):
                history.panel_settings(change)
        change = self.change(60)
        for item in change["layout"][1:17]:
            item[0] = 0
        with self.assertRaises(ValueError):
            history.panel_settings(change)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_third_row_independent_of_damage(self):
        update = self.change(65)
        cells = update["layout"]
        self.assertEqual([cells[i][2] for i in (9,13,17,21)], [112,159,206,253])
        cells[17] = [1, 35, 207, 32, 1, 155, 23, 177]
        cells[20][0] = 0
        history.panel_settings(update)
        self.assertEqual(history.panel_settings()["layout"], cells)
        self.assertIn('value="threeMixed"', (bridge.ROOT / "report_template.html").read_text("utf8"))

    def test_layout_dimensions_and_fields(self):
        defaults = history.default_layout()
        packed = history.encode_layout(defaults)
        self.assertEqual(list(map(len, packed)), [24, 77, 77, 77, 77, 77, 39])
        self.assertEqual(packed[0][1:7], b"500173")
        self.assertEqual(packed[0][21:], b"111")
        for i, entry in enumerate(defaults[1:]):
            pos = 1 + (i % 4) * 19
            data = packed[1 + i // 4][pos:pos+19]
            self.assertEqual([int(data[a:b]) for a,b in [(0,1),(1,4),(4,7),(7,9),(9,10),
                                                           (10,13),(13,16),(16,19)]], entry)

    def test_failed_replace_preserves_settings(self):
        update = self.change(35 if history.panel_settings()["size"] != 35 else 36)
        with patch.object(Path, "replace", side_effect=OSError), self.assertRaises(OSError):
            history.panel_settings(update)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_local_only_routes(self):
        from http.client import HTTPConnection
        import threading
        with history.report_server() as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                for suffix, origin, status in (("layout", "https://example.com", 403),
                                               ("other", "http://" + server.host, 404),
                                               ("layout", "http://" + server.host, 200)):
                    conn = HTTPConnection(server.host, timeout=3)
                    conn.request("POST", server.route + suffix,
                                 json.dumps(self.change(73)),
                                 {"Origin": origin, "Content-Type": "application/json"})
                    response = conn.getresponse()
                    self.assertEqual(response.status, status)
                    response.read()
                    conn.close()
                    if status != 200:
                        self.assertEqual(self.path.read_bytes(), self.original)
                self.assertEqual(history.panel_settings()["size"], 73)
            finally:
                server.shutdown()
                worker.join()


if __name__ == "__main__":
    unittest.main()
