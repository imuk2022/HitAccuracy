# HitAccuracy · User guide

[简体中文](GUIDE.md) · **English**

Track accuracy in R5Reloaded community 1v1 matches. See a breakdown after each round, then review trends, compare opponents and adjust the HUD in a local browser dashboard.

## Install the English version

[Download the compact Windows x64 ZIP](https://github.com/imuk2022/HitAccuracy/releases/download/v0.5.24-panel.0.6.18-compact.1/HitAccuracy-compact-0.5.24-win64.zip) with client 0.5.24 and panel 0.6.18. Extract the ZIP and run the EXE from a writable mod folder. It unpacks temporary files on startup and includes the dashboard, translations and legacy relay tools. No Python installation is required. In-game verification of this client is pending.

Close the game and dashboard. Back up the entire old mod outside `mods`. With client 0.5.24 and its matching manifest, you can replace just HitAccuracy.exe. For older versions, install the complete package and migrate your settings, history, labels and backups.

1. Close R5Reloaded. Place the extracted `HitAccuracy` folder under `LIVE\mods`. Check that the path is `LIVE\mods\HitAccuracy\mod.vdf`.
2. Open `LIVE\mods\mods.vdf`. Inside the existing `ModList` braces, add `"HitAccuracy" "1"` or enable the existing entry.
3. Restart the game, join a 1v1 server and enter `hap_hud_style 2` in the game console. Fire a few shots and finish a round. Use `hap_last 1` to replay the last eligible result without adding a record.
4. Double-click **HitAccuracy.exe** for Chinese or run `.\HitAccuracy.exe --en` in PowerShell from the mod folder for English. For a source installation, use Python 3.10+ and run `python -B -I history.py --en`. The same flags work with either command.

Click **English** or **简体中文** at the top right of the report or HUD editor. Switching keeps your filters and unsaved edits. Reopening uses the language selected at startup. Regenerate older reports once to get the buttons. The in-game HUD uses its own setting. Enter `hap_hud_style 1` for Chinese columns.

## Read a round

Regular guns use hits divided by shots. A 7/24 R-99 and a 7/14 Volt give **14/38 = 36.8%**. The total weights every shot equally. Damage with no matching shot does not add a hit. Ambiguous weapon assignments may remain unresolved.

Shotguns use damage divided by potential damage. Five Mastiff shots at 95 potential damage each and 10 damage dealt give **10/475 = 2.1%**. Misses contribute zero. A damage notification without a usable value excludes that weapon for that round from the ratio. Older records may show shots only.

When a shotgun is used, the round HUD and replay label the last two columns **HITS/DMG** and **FIRED/MAX DMG**. Regular guns show hits and shots fired. Shotguns show damage dealt and potential damage. For example, three EVA-8 shots dealing 40 damage display **23.8% · 40 · 168**. GUN TOTAL covers regular guns only. With shotguns alone, totals use the combined damage and potential damage of valid samples. A missing damage value appears as --. Health and shield sampling can introduce estimation error.

## Review training and edit the HUD

With local panel 0.6.18 and its matching client and manifest, select **HUD language** in the editor, click **Apply to game** and restart. This controls round results and replay independently of the website. **Follow console** (default) uses `hap_hud_style` in game and the page language for previews. The 0.6.14 release only supports console selection.

- **Overview** shows accuracy over time, magazine quarters, training sessions and time to first hit. First-hit timing includes projectile travel and network delay. The median excludes rounds without a hit. An estimated one-clip requires a qualifying full-magazine start and a kill with that first magazine.
- **Weapons** and **Opponents** let you adjust minimum sample sizes. Click a weapon or opponent to narrow the view. **History** shows round details and data quality. A dash indicates unavailable or ineligible data.
- **HUD editor** lets you preview two or three guns with or without a shotgun, move labels, adjust sizes and colors, hide items and compare with the saved layout. Drag text or nudge it with the arrow keys. Hold Space to see the saved layout. Keep the launcher open, click **Apply to game**, then restart R5Reloaded. The editor writes layout settings to `mod.vdf`. Game fonts and spacing may differ.
- Run `.\HitAccuracy.exe --en` again to refresh. **Stats.html** works offline for viewing. Saving needs the local service, which stops on window close or after 15 idle minutes. `.\HitAccuracy.exe --en --label` assigns names to unknown servers. Enter match numbers separated by spaces, then a name or `-` to clear it.

## Console reference

| Command and default | Effect |
| --- | --- |
| `hap_enabled 1` | Toggle collection between rounds. Turning it off clears pending tracking. |
| `hap_hud_style 1` | 2 English, 1 Chinese, 0 classic text. |
| `hap_hud_scale 60` | Scale columns from 30 to 100. Save persistent changes in the editor. |
| `hap_ui_*` | Encoded layout fields managed by the editor. |
| `hap_popup_time 6` | Maximum seconds, 0–30. Zero hides popups while logging can continue. |
| `hap_popup_read_ms 2500` | Reading time during quick restarts, 0–30000 ms, capped by popup duration. |
| `hap_min_shots 1` | Display threshold, 0–1000. Short rounds may still be saved. |
| `hap_log 1` / `hap_training 1` | Save rounds and training details. Enable both before the first shot. |
| `hap_server auto` | Fallback server name. Set before settlement and restore auto when switching servers. |
| `hap_window_ms 400` | Shot matching and sampling window, 0–5000 ms. |
| `hap_audit 1` | Reserved for predicted-shot audits. |
| `hap_debug 0` | Enable detailed diagnostics at the cost of larger logs. |
| `hap_last 1` / `hap_print 1` | Replay the last result or print diagnostics. Both reset automatically. |
| `hap_reset 1` | Discard the pending round and reset match counters. Saved history stays intact. |
| `hap_ready` / `hap_beat` / `hap_gs` | Initialization stage, heartbeat and sampled game state. |

## Troubleshooting and updates

If no popup appears, check that `hap_ready` reaches 2 and `hap_beat` increases while playing. Check the latest session under `LIVE\platform\logs`. Look for `[HA] loaded v2 mod=` and `[HA2] ROUND` in `script.log`, and compilation errors in `error.log`. If the report is empty, check the folder structure, logging and filters. For source installations only, keep `en.json` and `report_template.html` beside `history.py`.

Before updating, back up `mod.vdf`, `history.json`, `history.backup.json`, `server_labels.json` and `backups/`. Preserve your settings when merging manifests. Both languages share the same history and labels. Reports and logs may contain names, IDs or server information. Redact them before [reporting an issue](https://github.com/imuk2022/HitAccuracy/issues). To disable the mod, set its entry in `mods.vdf` to 0 and restart.

## Credits

Thanks to CafeFPS, mkos and the R5Reloaded / Flowstate community. HitAccuracy reads `FS_1v1_PlayerState` and `FSDM_1v1_Enemy`. State values 2–5 come from [Flowstate e1v1State](https://github.com/Mauler125/r5_flowstate/blob/e92b442799c4eca807f6780630ff0d8b07a0bc9b/vscripts/gamemodes/fs_tdm/sh_gamemode_fsdm.nut#L27-L39). The HUD draws on static text techniques in `cl_gamemode_fsdm.nut`. No explicit license was confirmed for that revision. The [S21 notice](https://github.com/R5Flowstate/s21-platform/blob/main/NOTICE) covers only its listed content. Third-party rights remain with their respective owners.

## Local files and maintenance

Both languages write `Stats.html`. Run `.\HitAccuracy.exe --build` to refresh it without opening a browser. Reports include existing local logs. Keep generated reports, caches and labels private.

Only for legacy relay users, run `.\HitAccuracy.exe --bridge-check` from the mod folder. Keep `backups/bridge`. After closing the game, use `.\HitAccuracy.exe --bridge-restore` only to restore matching shared game scripts.

To build from source, install PyInstaller and run `python -m PyInstaller HitAccuracy.spec` in the repository root.
