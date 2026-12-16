# 弧光短片 · Arc Film Studio

把行星的晨线切成海浪，再把海浪接到一圈铜纹。镜头里换了材质，观众的视线仍然落在同一条弧线上。

**[下载可安装技能](https://github.com/SimonAnonymous/arc-film-studio/releases/latest/download/arc-film-studio.zip)　·　[观看《循光》1080p 样片](https://github.com/SimonAnonymous/arc-film-studio/releases/latest/download/light-1080p.mp4)　·　[查看分镜](skills/arc-film-studio/examples/light.json)　·　[工程手册](skills/arc-film-studio/references/project.md)**

[![《循光》六幅成片抽帧，依次为日出、潮汐、铜纹、玻璃、沙丘与日食](docs/light.jpg)](https://github.com/SimonAnonymous/arc-film-studio/releases/latest/download/light-1080p.mp4)

这是一套能在本地运行的 Codex 技能和 Python 工具。先选画面、写动作、定切点，再混剪视频与静帧，加上跨镜双语字幕、弧形字、朱印和音乐。成片附逐帧检查报告。自带样片的画面与声音均由程序生成，无需 API 密钥、生成点数或额外素材。

## 选一个起点

| 示例 | 时间线 | 能直接做什么 |
|---|---|---|
| [《循光》材质概念片](skills/arc-film-studio/examples/light.json) | 16 秒 · 24 fps · 7 镜 | **直接渲染**。六种程序动画、原创立体声配乐和首尾连续的日出 |
| [《山路初晴》汽车广告](skills/arc-film-studio/examples/road.json) | 16 秒 · 24 fps · 7 镜 | **先排片**。雪脊接车顶、轮眉和弯道，保留 4 秒完整跟车。渲染前准备 5 段视频和 1 张静帧 |
| [《潮生港》虚构城市](skills/arc-film-studio/examples/harbor.json) | 20.08 秒 · 25 fps · 38 镜 | **先排片**。五个分区、37 个意象和七段跨镜双语标题。渲染前准备 37 段视频 |

三个示例都可改写。镜头数和时长取自自己的配置。汽车与城市示例提供的是分镜、提示词和素材窗口，仓库不含这两部片的外部影像。

## 在 Codex 中用

下载上方技能 ZIP，把其中的 `arc-film-studio` 文件夹解压到 `~/.codex/skills/`，确保能在 `~/.codex/skills/arc-film-studio/SKILL.md` 读到技能说明。重开会话后可以直接提出需求。

```text
$arc-film-studio 为一辆银色旅行车做 16 秒横版广告，保留四秒实拍侧跟车。
用雪线、车顶和轮拱匹配硬切。先只交付分镜、提示词和素材清单。
```

```text
$arc-film-studio 用《循光》示例渲染 960 像素宽的预览。
检查中文字体、切点、时间戳、音轨和首尾接缝，给我成片和验片报告。
```

也可让支持 Markdown 技能的工具直接读 [SKILL.md](skills/arc-film-studio/SKILL.md)。渲染仍需以下本机依赖。

## 不用智能体也能跑

需要 Python 3.10+。仅排片可直接运行以下命令。

```sh
git clone https://github.com/SimonAnonymous/arc-film-studio.git
cd arc-film-studio
SKILL="$PWD/skills/arc-film-studio"
python3 "$SKILL/scripts/arc.py" plan "$SKILL/examples/harbor.json" --out out/harbor
```

导出视频需要 FFmpeg 6+（含 libx264 和 AAC）、ffprobe 和合适的中文字体。以下是 macOS 或 Linux 下的示例。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r "$SKILL/requirements.txt"
python "$SKILL/scripts/arc.py" render "$SKILL/examples/light.json" --width 960 --out out/light
```

打开 `out/light/film.mp4`，对照 `board.jpg` 和 `qa.json`。每次输出使用新目录。字体未找到时传入 `--font` 指定字体文件，或用 `--no-text` 保留独立字幕。切换到自己的工程时，把配置与 `assets/` 放在一起，按[字段说明](skills/arc-film-studio/references/project.md)填写。

## 怎样让镜头接起来

1. **形状先接上。** 在静帧中标出原弧顶位置 `crest`，用 `target_y` 对准下一镜。视频预先构图，渲染时居中裁切，保留真实运动。
2. **动作要留时间。** 用 `frames` 锁住关键镜，其他镜头按 `weight` 分配剩余帧。让一句话跨镜停留。短于半秒的文字会提示复查。
3. **片尾继续片头的动作。** 例如《山路初晴》的雪山视频，先取前 60 帧作片尾，再取紧接着的 48 帧作片头。循环播放时自然接上。
4. **用画面与数据一起验收。** 检查逐帧时间戳和音轨覆盖，再核对切点强弱、近黑帧、镜内变化和首尾画面差。数值不能判断车型是否正确、字幕是否易读或动作是否自然。

[拍摄和剪辑指南](skills/arc-film-studio/references/direction.md) · [《循光》1080p 验片记录](docs/light-qa.json)

## 范围与参考

输出为 16∶9 横版 H.264/AAC。脚本支持本地文件、内置程序动画和自备音乐，原视频声音默认不进入成片。分镜里的动作会写入提示词。需要新的真实动作时，要另拍或使用获授权的生成工具取得视频。项目不联网调用模型，不自动发布。

创作方法参考了以下项目。这里独立实现排片、画面、字幕、配乐和验片程序，不需要另外安装它们。

- [Kevin-730325 / Opus5.5-Promo-skill](https://github.com/Kevin-730325/Opus5.5-Promo-skill) 提供了材质转换、宽浅弧线和跨镜递进文字的启发。
- [luvio-arlan / hometown-arc-film](https://github.com/luvio-arlan/hometown-arc-film) 启发了地方物件选题、每镜独立动作和带印章的双语标签。
- [VR-Jobs / GPT6.3Astra-AI-WenLv](https://github.com/VR-Jobs/GPT6.3Astra-AI-WenLv) 启发了分区核对、实测弧顶和首尾连续运动的安排。

仓库未打包上述项目的源码、影片、配乐、提示词库或字体。自行使用的媒体与字体需确认授权。本项目目前未另行指定开源许可证。

开发者安装依赖后，可在仓库根目录运行 `python -m unittest discover -s tests -v` 验证排片和混剪。
