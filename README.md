本项目由gpt-5.5 vibe coding生成
# OBS 实时字幕

Windows 实时字幕工具。程序可以捕获麦克风输入或 Windows 系统输出音频，使用本地 Whisper、本地 FunASR 或阿里云智能语音交互 NLS 生成字幕，再通过透明网页输出到 OBS 浏览器源。

## 主要功能

- 捕获麦克风或 WASAPI 系统回放音频。
- 支持本地 Whisper、本地 FunASR Paraformer、阿里云 NLS 三种识别引擎。
- 提供实时中间字幕、停顿断句、简繁转换和自定义术语。
- 字幕新增或修正时从左到右逐字出现，定稿后可自动渐隐。
- 支持敏感词过滤，OBS 显示星号，日志保留原始文本。
- 支持内置气泡和自定义 PNG、WebP、JPEG 气泡图片。
- 可视化拖拽调整气泡尺寸、字幕位置和字幕安全区。
- 设置页提供与 OBS 一致的 1920x1080 实时字幕预览。
- 每次启动字幕建立独立日志会话，可关闭日志或更改保存目录。

## 快速开始

1. 安装 64 位 Python 3.10 或更高版本。
2. 双击 `run.bat`。首次运行会创建 `.venv` 并安装基础依赖。
3. 在设置页选择音频设备和识别引擎，然后点击“启动字幕”。
4. 在 OBS 添加“浏览器”来源，地址填写：

```text
http://127.0.0.1:8765/overlay
```

5. 将 OBS 浏览器源宽度设为 `1920`、高度设为 `1080`，不要添加自定义 CSS。

设置页地址为 `http://127.0.0.1:8765/settings`。系统托盘菜单可以打开设置、启动字幕、停止字幕或退出程序。

## 识别引擎

### Whisper

Whisper 适合中文、英语、日语及混合语言。程序使用 `faster-whisper`，支持 `base`、`small`、`medium`、`turbo` 和 `large-v3`。

- RTX 3080 建议先尝试 `large-v3` 和“准确”质量；延迟过高时改用 `turbo`。
- 主要使用一种语言时，固定语言通常比自动检测稳定。
- 中文输出可自动转换为简体。
- 人名、产品名和专业词可以填写到“自定义术语 / 提示词”。
- 程序会过滤静音幻觉、异常重复文本，并将超过 20 秒的声音切段。

Whisper 模型存放在项目根目录的 `models` 中，例如：

```text
models\medium\model.bin
models\large-v3\model.bin
models\turbo\model.bin
```

目录必须是完整的 CTranslate2 模型目录。`models` 可以是指向其他硬盘的 Windows Junction。

### FunASR Paraformer

FunASR 适合以中文为主、夹杂少量英语的低延迟识别，不建议用于日语。

1. 双击 `install-funasr.bat`。
2. 等待 CUDA 版 PyTorch、FunASR 和 ModelScope 安装完成。
3. 重启程序并选择“FunASR Paraformer（本地中文）”。

当前安装脚本使用 PyTorch `2.11.0+cu130`，适用于项目测试使用的 RTX 3080。CUDA 不可用时 FunASR 会自动回退 CPU。

自动下载和手动模型目录：

```text
models\funasr\cache\
models\funasr\paraformer-zh\
models\funasr\ct-punc\
```

程序会强制将 ModelScope 缓存写入项目 `models` 目录，即使该目录是 Junction。自定义术语会作为 FunASR 热词传入。

### 阿里云智能语音交互 NLS

此功能使用阿里云智能语音交互产品，不是阿里云百炼。

1. 在[智能语音交互控制台](https://nls-portal.console.aliyun.com/applist)创建项目。
2. 在项目功能配置中选择实时语音识别的语言和场景模型。
3. 获取项目 `Appkey` 和临时 `Token`。
4. 在设置页选择“阿里云智能语音交互 NLS（在线）”并填写这两个值。

程序通过上海公网 NLS WebSocket 网关持续发送 16kHz、16-bit、单声道 PCM 音频，每个音频帧为 100ms。NLS 会返回中间结果和最终结果，服务端负责标点、数字转换和断句。

NLS 稳定性处理：

- NLS 网关强制直连，不继承系统的 HTTP、HTTPS 或 ALL_PROXY 代理。
- WebSocket 意外断开后自动重连三次。
- 重连期间短暂缓存音频，并保证重连后的字幕编号不覆盖旧字幕。
- 断线时尚未收到 `SentenceEnd` 的临时字幕会自动定稿。
- 控制台会记录断线原因、连接持续时间、已发送音频时长和重连结果。
- Token 有有效期，过期后需要重新获取并保存。

控制台日志示例：

```text
Connecting to Aliyun NLS, proxy=bypassed
Aliyun NLS connection interrupted, connected=..., audio_sent=..., reason=...
Aliyun NLS reconnect attempt 1/3
Aliyun NLS reconnected successfully
```

## 字幕与动画

- 流式识别更新同一句字幕时，会保留未变化的文字，只让新增或修正部分从左到右逐字出现。
- 定稿字幕从定稿时间开始计算停留时间，然后按设置的动画时长渐隐。
- 临时字幕长时间没有更新时也会自动消失，防止网络断线留下永久字幕。
- 停留时间设为 `0` 时不会自动消失。
- 字幕超过最大行数后，最旧的字幕会渐隐并移除。

## 气泡与 OBS 预览

气泡支持两种来源：

- 内置 CSS 气泡：可调整尾巴位置、大小、圆角、边框、背景颜色和透明度。
- 自定义图片：支持 PNG、WebP、JPEG，上传后统一转换为 RGBA PNG。

自定义图片限制为 10 MB、最大 8192x8192 像素，保存位置为：

```text
%LOCALAPPDATA%\SubtitleOverlay\assets\custom-bubble.png
```

图片适配方式：

- 拉伸铺满：完整填充气泡区域，可能改变图片比例。
- 完整显示：保持比例且不裁剪，可能留空白。
- 裁剪填充：保持比例铺满，可能裁掉图片边缘。

可视化编辑器使用 1920x1080 画布：

- 拖动蓝色气泡框右上角调整实际气泡像素尺寸。
- 拖动黄色字幕安全区调整文字位置。
- 拖动黄色区域右下角限制字幕范围。
- OBS 字幕会被裁剪在安全区内，不会越过气泡边缘。

设置页下方的 OBS 预览使用相同的 1920x1080 虚拟画布。未启动识别时显示占位字幕，启动后实时显示实际字幕。OBS 浏览器源也必须设置为 1920x1080，才能保持字体、气泡和安全区一致。

## 音频设置

- “麦克风输入”捕获指定输入设备。
- “系统输出”通过 Windows WASAPI loopback 捕获扬声器或耳机正在播放的声音。
- 当前一次只能捕获一个设备，切换设备或识别引擎前需要停止字幕。
- 音频增益支持 `0-30 dB`。声音较小时可从 `+6 dB` 开始，增益过高会放大噪声并造成削波。
- WASAPI 使用约 400ms 录音缓冲，降低系统负载或网络发送导致的音频不连续概率。

## 敏感词与日志

敏感词可以逐行输入或从 TXT 导入，保存后立即应用，无需重启字幕。OBS 中命中的文字会替换为等长星号，TXT 和 JSONL 日志仍保存原始识别结果。

默认数据位置：

```text
设置：%LOCALAPPDATA%\SubtitleOverlay\settings.json
日志：%LOCALAPPDATA%\SubtitleOverlay\logs\日期\
气泡：%LOCALAPPDATA%\SubtitleOverlay\assets\custom-bubble.png
模型：项目根目录\models\
```

设置页可以关闭日志或将日志目录改到其他硬盘。每次打开字幕功能都会创建新的日志会话。

## 常见问题

### NLS 频繁断开

查看控制台中的 `reason=`、`connected=` 和 `audio_sent=`。`Connection to remote host was lost` 表示底层连接被远端或网络设备关闭，不是 NLS 业务状态码。程序已对 NLS 网关绕过本地代理并自动重连。

### NLS 运行后显示错误

确认 Token 未过期、Appkey 与 Token 属于同一阿里云账号，并检查控制台是否返回 `NLS 服务错误 4xxxxxxx`。

### 模型没有下载到项目目录

Whisper 使用项目 `models` 作为下载目录；FunASR 使用 `models\funasr\cache`。如果 `models` 是 Junction，文件会写入链接指向的目标硬盘。

### 控制台出现 data discontinuity

这是 Windows WASAPI 音频缓冲不连续警告。程序已经增加录音缓冲，并精确过滤该可恢复警告。若识别仍断续，应检查系统负载、音频设备和采样率。

## 开发与测试

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m subtitle_overlay.main --no-tray
```

需要查看控制台日志时可以运行 `run-console.bat`。

## 构建 Windows 发布包

双击 `build.bat`，输出目录为：

```text
dist\SubtitleOverlay\
```

移动软件时必须复制整个 `dist\SubtitleOverlay` 目录，不能只复制 EXE。模型不会自动打入发布包，需要放入：

```text
dist\SubtitleOverlay\models\模型名\
```

发布包若需要 FunASR，应先运行 `install-funasr.bat` 再运行 `build.bat`。PyTorch 和 FunASR 会显著增加发布包体积。阿里云 NLS 不需要本地模型，但目标电脑需要能访问阿里云 NLS 网关。
