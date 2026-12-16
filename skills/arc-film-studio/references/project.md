# 工程约定

## 运行条件与命令

规划只需要 Python 3.10+。渲染和验片需要安装 [requirements.txt](../requirements.txt) 里的 NumPy 和 Pillow，并使 FFmpeg 6+、ffprobe 可从 PATH 调用。编码需 libx264 和 AAC。使用可信的本地素材和配置。

在仓库根目录设置 `SKILL="$PWD/skills/arc-film-studio"`，已安装时指向实际的技能目录。在新目录下分别运行以下命令。脚本拒绝写入非空的输出目录。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r "$SKILL/requirements.txt"
python "$SKILL/scripts/arc.py" plan "$SKILL/examples/road.json" --out out/road
python "$SKILL/scripts/arc.py" render "$SKILL/examples/light.json" --out out/light
python "$SKILL/scripts/arc.py" check out/light/film.mp4 out/light/timeline.json --out out/check
```

- `--width` 默认 960，横版 16∶9，接受 320 到 3840 之间能被 32 整除的宽度。建议先用 640 审看动作，再选 1920 输出。高分辨率程序着色消耗更多内存。
- 字体自动查找 macOS 宋体、Linux 常见 Noto CJK、Windows 中易宋体等。可传 `--font /path/to/file.ttf`，字体集合可再传 `--font-index 0`。选择包含片中文字并允许该用途的字体。没有合适字体时用 `--no-text` 导出无字版，SRT 仍保留。内置排版适合中英文，复杂文字建议另用专业字幕工具。
- `render` 自动执行验片。`check` 可独立复验导出文件。退出码 0 表示结构检查通过或排片成功，1 表示验片不通过，2 表示输入或执行错误。失败时保留已写出的文件供排查。

## brief.json

路径相对于 JSON 文件目录。复制一份示例到新项目，在旁边建立 `assets/`。镜头和字幕均使用从 0 开始的帧号，含起点、不含终点。所有秒数乘以帧率须得到整数总帧数。

| 顶层字段 | 写法与用途 |
|---|---|
| `title`、`seconds`、`fps` | 标题、总秒数、整数帧率，默认 24 fps |
| `loop` | 默认 true。末镜复用首镜，形成连续运动。单向叙事设为 false |
| `target_y`、`grain` | 静帧目标弧顶距上缘比例 0.40–0.65，默认 0.52。颗粒强度 0–8，默认 0，建议先试 1.2 |
| `units` | 可选核对清单，每项为 `id`、`name`、`source`。每个单位至少有一个场景。未声明的编号或漏项会阻止排片 |
| `scenes` | 独立场景库。每个场景写一次，首尾共用同一条记录 |
| `shots` | 可选镜序表。每项用 `scene` 指向场景编号，`frames` 固定帧数，或 `weight` 分配剩余帧数。省略整表时按场景顺序等权排片，循环时自动加末镜 |
| `titles` | 可选字幕时间表。若提供就替代场景标签，空列表去掉全部字幕 |
| `music`、`music_credit` | 使用 WAV、M4A、MP3 或 FLAC 时两项都要填，音轨从 0 开始且需覆盖全片。省略时从零合成立体声音乐，超过 180 秒时循环使用分段乐句 |

### 每个场景

- 必填 `id`（字母、数字、下划线或短横线）、`subject`（具体对象）、`edge`（弧线部位）、`action`（物理动作）、`source`（素材依据）。可补 `material`、`light`、`detail_en`（完整英文画面和动作）、`label`、`sub`、`unit`。场景来源与区划来源需分别查证。
- 用 `asset` 指定项目内的相对路径。PNG、JPG、JPEG、WebP 静帧可用 `crest` 标出实测弧顶比例（0.15–0.85），围绕该点裁切并慢推。取景偏差过大时先换图。视频用 MP4、M4V 或 MOV，先按项目帧率换算再从 `offset_frames` 取连续画面，默认 0。视频居中裁切，`crest` 只用于提示位置偏差，不会调整画面；原声不进入成片。
- 或用 `study` 选择内置程序画面 `dawn`、`tide`、`copper`、`glass`、`dunes`、`eclipse`。其轮廓由各自算法决定。自然语言 `action` 只用于分镜及提示词，不能自动生成动作。两种媒体来源只选一种。
- 明确写出 `shots` 时每个场景须恰好使用一次。开启循环时还需在最后追加首镜。先保留固定镜头，再给每个浮动镜头 1 帧，剩余帧按权重的最大余数法分完。视频首尾的例子见 [road.json](../examples/road.json)，末镜取雪山素材 [0,60)，开场取 [60,108)。素材短缺会中止，不能用尾帧补齐。

### 字幕

`titles` 中每项必填 `start`、`end`、`text`，按时间排序且不重叠。英文副题用 `sub`。标题可横跨切点，`style` 取 `ink`（淡入显字）、`arc`（弯曲基线）或 `plain`（整段常显）。不超过半秒的镜头直接整行显示。小于半秒的文字会触发阅读提示。可写 `seal`（一至两字）、`accent`（正文中的单个字）、`color`（auto、ink 或 ivory）、`size`（画高比例 0.035–0.16）、`y`（距上缘 0.13–0.40）。自动字色在切镜或换句时按背景重新选取。

## 输出与证据边界

排片写出 `timeline.json`、`shots.csv`、`prompts.md`、`titles.srt`、`coverage.csv`。后者只核对输入清单。渲染增加 `film.mp4`、`qa.json` 和 `board.jpg`。输出目录不含原素材或完整配置，重建时需保留原始项目、字体选择和工具版本。

验片会检查 H.264、帧率、总帧数、逐帧时间戳、片长与音轨覆盖。低反差切点、近黑帧、镜内变化小、首尾差异大只作提示。字幕、颗粒都可能抬高变化数值，需要人工检查。共享前先检查配置、素材出处、版权、地名、客户信息和文件元数据。
