# HitAccuracy

[下载 Windows x64 精简版 ZIP](https://github.com/imuk2022/HitAccuracy/releases/download/v0.5.24-panel.0.6.18-compact.1/HitAccuracy-compact-0.5.24-win64.zip) · [发行说明](https://github.com/imuk2022/HitAccuracy/releases/latest) · [English](README.en.md)

给 R5Reloaded 1v1 用的命中率插件。每局打完，游戏里就会显示你开了多少枪、打中了几发。

解压后将 `HitAccuracy` 文件夹放进 `LIVE\mods`，按[安装说明](GUIDE.md)启用插件。面板和翻译已集成到 EXE，无需 Python。升级前请备份旧插件目录。战绩从本机日志读取，首次运行可能显示以前的对局。

![游戏内实机截图，Volt 和 Havoc 合计命中 13 发，开火 44 发](docs/screenshots/game.png)

有霰弹枪时，结算和回看的后两列显示「命中/伤害」和「开火/理论伤害」。普通枪行读作命中数和开火数，霰弹枪行读作实际伤害和理论满伤。例如 EVA-8 三发打出 40 点，显示 **23.8% · 40 · 168**。原生模式按血盾变化估算，确认击杀但没采到归零时，可用击杀前的剩余血盾补估。百分比按估算伤害除以理论满伤计算，例如獒犬开一枪打掉最后 1 点血，显示 1.1%。打空显示 0.0%，有通知但没采到伤害显示 --。混搭时普通枪合计只算普通枪。

## 网页战绩

双击 **HitAccuracy.exe**，就能看命中率走势、首次命中用时和一梭击杀率。还可以按武器或对手筛选。

![训练总览，使用示例战绩展示命中率曲线和分段表现](docs/screenshots/stats-zh.png)

## 自己调面板 UI

点 **游戏内 UI 设置**，拖动文字、改字号和颜色。在 **游戏内语言** 选简体中文或 English，再点 **应用到游戏**，重启游戏就能看到。

![面板编辑器预览两把普通枪和一把霰弹枪](docs/screenshots/editor-zh.png)

<details>
<summary>展开看更多设置：面板位置、行列显隐和背景透明度</summary>

![面板位置、间距、显隐和透明度设置](docs/screenshots/more-zh.png)

</details>

战绩页和编辑器都能切换中英文。上面第一张是游戏内截图，网页用的是示例数据。

[安装和常用命令](GUIDE.md) · [来源与致谢](GUIDE.md#来源与致谢)
