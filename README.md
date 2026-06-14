# OBS 实时字幕

Windows 本地实时字幕工具。它可捕获麦克风或系统输出音频，使用 `faster-whisper` 离线识别，并通过透明网页向 OBS Browser Source 输出字幕。

## 快速开始

1. 安装 Python 3.10 或更高版本。
2. 双击 `run.bat`。第一次启动会创建 `.venv` 并安装依赖。
3. 在自动打开的设置页选择音频设备，保存后点击“启动字幕”。
4. 在 OBS 添加“浏览器”来源，URL 填写 `http://127.0.0.1:8765/overlay`。
5. OBS 来源宽高使用设置页中的相同数值，关闭自定义 CSS，并启用页面透明度。

第一次启动某个 Whisper 模型时会从 Hugging Face 下载模型。下载完成后识别可离线运行。RTX 3080 默认使用 CUDA FP16；如果 CUDA 运行库不可用，会自动回退 CPU INT8。

### 提高识别准确率

- RTX 3080 10GB 建议使用 `large-v3` 和“准确”质量；若延迟偏高，改用 `turbo`。
- 主要说中文时将“主要语言”固定为中文；中英日混说时使用自动检测。
- 将人名、产品名和专业术语填入提示词，多个词可用中文顿号或逗号分隔。
- “自动转为简体”会在中文识别完成后进行繁体到简体转换。
- 手动下载时，`large-v3` 放入 `models\large-v3\`，`turbo` 放入 `models\turbo\`。
- 程序会过滤静音幻觉和异常重复文本，并将超过 20 秒的连续声音自动切段。

## 使用方式

- 系统托盘菜单可以打开设置、启动字幕、停止字幕或退出。
- 每次启动字幕都会新建一次会话。停止后 OBS 字幕立即清空。
- 日志位于 `%LOCALAPPDATA%\SubtitleOverlay\logs\日期\`，同时生成便于阅读的 TXT 和结构化 JSONL。
- 设置页可关闭日志，或将日志目录改到其他硬盘；修改后需在下一次字幕会话生效。
- 字幕样式可启用对话气泡，并调整尾巴四角位置、大小、圆角、边框和内边距；气泡使用字幕背景颜色与透明度。
- 定稿字幕可设置自动停留秒数和淡出动画时长；停留时间设为 `0` 时不会自动消失。
- 设置页可启用敏感词过滤，逐行维护词库或导入 TXT；OBS 字幕会显示等长星号，日志仍保留原始识别文本。
- 设置位于 `%LOCALAPPDATA%\SubtitleOverlay\settings.json`。
- Whisper 模型位于项目根目录的 `models\` 文件夹。
- 手动安装模型时，将完整的 CTranslate2 模型文件放入以模型名命名的目录，例如默认模型放入 `models\small\`。程序检测到该目录后会直接离线加载。
- 需要查看服务日志或托盘不可用时，运行 `run-console.bat`。

## 音频说明

- “麦克风输入”捕获指定输入设备。
- “系统输出”使用 Windows WASAPI loopback 捕获指定扬声器或耳机正在播放的声音。
- 当前版本一次只捕获一个设备；切换设备或模型前先停止当前会话。
- 设置页可在识别前增加 `0–30 dB` 数字增益；声音偏小时建议从 `+6 dB` 开始，过高会同时放大噪声。

## 开发与测试

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python -m subtitle_overlay.main --no-tray
```

## 构建 Windows 发布包

双击 `build.bat`。脚本会安装 PyInstaller 并生成 `dist\SubtitleOverlay\SubtitleOverlay.exe`。整个 `dist\SubtitleOverlay\` 目录是发布包，移动到其他电脑时必须复制整个目录，不能只复制 EXE。

模型不会自动打进发布包。将手动下载的模型目录复制到 `dist\SubtitleOverlay\models\`，例如 `dist\SubtitleOverlay\models\medium\model.bin`。目标电脑无需安装 Python，但 NVIDIA GPU 模式仍需要兼容的显卡驱动和 CUDA/cuDNN 运行库。
