# HitAccuracy

[Download the compact Windows x64 ZIP](https://github.com/imuk2022/HitAccuracy/releases/download/v0.5.24-panel.0.6.18-compact.1/HitAccuracy-compact-0.5.24-win64.zip) · [Release notes](https://github.com/imuk2022/HitAccuracy/releases/latest) · [简体中文](README.md)

See how many shots you hit after each round of R5Reloaded 1v1.

Back up your existing mod before upgrading. Extract `HitAccuracy` into `LIVE\mods` and follow the [installation guide](GUIDE.en.md). The EXE includes the dashboard and translations. No Python installation is required. Your first report may include past matches from your local logs.

![In-game HUD showing 13 hits from 44 shots with the Volt and Havoc](docs/screenshots/game.png)

With a shotgun in the round, the HUD and replay show **HITS/DMG** and **FIRED/MAX DMG**. Regular guns show hits and shots fired. Shotguns show damage dealt and potential damage. Three EVA-8 shots dealing 40 damage appear as **23.8% · 40 · 168**. Damage is estimated from health and shield changes. GUN TOTAL covers regular guns only.

## Review your matches

Double-click **HitAccuracy.exe** and select **English**, or run `.\HitAccuracy.exe --en` in PowerShell from the mod folder. Review accuracy trends, time to first hit and estimated one-clip rates. Filter by weapon or opponent to dig into a matchup.

![Dashboard with sample accuracy trends and session breakdowns](docs/screenshots/stats-en.png)

## Customize your HUD

Open **HUD editor** to drag text, change its size and pick colors. Choose Chinese or English under **HUD language**. Click **Apply to game** and restart the game to see your changes.

![HUD editor preview with two regular guns and a shotgun](docs/screenshots/editor-en.png)

<details>
<summary>More settings for panel position, row visibility and background opacity</summary>

![Position, spacing, visibility and opacity controls](docs/screenshots/more-en.png)

</details>

The first screenshot shows the Chinese HUD in-game. The dashboard and editor use sample data and support both English and Chinese.

[Installation and commands](GUIDE.en.md) · [Credits](GUIDE.en.md#credits)
