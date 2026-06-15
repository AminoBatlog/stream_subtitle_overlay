const ids = ["device_kind", "device_id", "recognition_engine", "aliyun_nls_appkey", "aliyun_nls_token", "model_size", "compute_preference", "recognition_quality", "language_hint", "chinese_script", "initial_prompt", "audio_gain_db", "silence_ms", "partial_interval_ms"];
const styleIds = ["width", "height", "font_family", "font_size", "text_color", "outline_color", "outline_width", "background_color", "background_opacity", "text_align", "line_height", "max_lines", "caption_hold_seconds", "caption_fade_ms", "bubble_corner", "bubble_tail_size", "bubble_radius", "bubble_border_color", "bubble_border_width", "bubble_padding_x", "bubble_padding_y"];
let settings;
let devices = [];
let running = false;

const el = id => document.getElementById(id);
const numberIds = new Set(["audio_gain_db", "silence_ms", "partial_interval_ms", "width", "height", "font_size", "outline_width", "background_opacity", "line_height", "max_lines", "caption_hold_seconds", "caption_fade_ms", "bubble_tail_size", "bubble_radius", "bubble_border_width", "bubble_padding_x", "bubble_padding_y"]);
const bubbleControlIds = ["bubble_corner", "bubble_tail_size", "bubble_radius", "bubble_border_color", "bubble_border_width", "bubble_padding_x", "bubble_padding_y"];
const fieldNames = {
  model_size: "模型",
  recognition_engine: "识别引擎",
  aliyun_nls_appkey: "阿里云 NLS Appkey",
  aliyun_nls_token: "阿里云 NLS Token",
  recognition_quality: "识别质量",
  language_hint: "主要语言",
  chinese_script: "中文输出",
  initial_prompt: "自定义术语 / 提示词",
  audio_gain_db: "音频增益",
  log_directory: "日志目录",
  silence_ms: "停顿断句",
  partial_interval_ms: "临时更新",
  width: "字幕宽度",
  height: "字幕高度",
  font_size: "字号",
  outline_width: "描边宽度",
  background_opacity: "背景透明度",
  line_height: "行距",
  max_lines: "最大行数",
  caption_hold_seconds: "定稿后停留时间",
  caption_fade_ms: "消失动画时间",
  bubble_tail_size: "尾巴大小",
  bubble_radius: "气泡圆角",
  bubble_border_width: "气泡边框宽度",
  bubble_padding_x: "水平内边距",
  bubble_padding_y: "垂直内边距",
};

function formatErrorDetail(detail, fallback) {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail.map(item => {
      if (!item || typeof item !== "object") return String(item);
      const path = Array.isArray(item.loc) ? item.loc.filter(part => part !== "body") : [];
      const field = path.length ? fieldNames[path.at(-1)] || path.join(".") : "设置";
      return `${field}：${item.msg || "输入值无效"}`;
    });
    return messages.filter(Boolean).join("；") || fallback;
  }
  if (detail && typeof detail === "object") {
    return detail.message || detail.msg || fallback;
  }
  return fallback;
}

async function request(url, options = {}) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    const fallback = `请求失败 (${response.status})`;
    throw new Error(formatErrorDetail(payload.detail, fallback));
  }
  return response.json();
}

function notify(message) {
  el("notice").textContent = typeof message === "string" ? message : "操作失败，请检查设置";
  el("notice").classList.add("show");
  setTimeout(() => el("notice").classList.remove("show"), 2400);
}

function fillForm() {
  ids.forEach(id => {
    if (id !== "device_id") el(id).value = settings[id];
  });
  styleIds.forEach(id => el(id).value = settings.style[id]);
  el("bubble_enabled").checked = settings.style.bubble_enabled;
  updateBubbleControls();
  el("opacity_value").textContent = settings.style.background_opacity;
  el("logging_enabled").checked = settings.logging_enabled;
  el("log_directory").value = settings.log_directory || "";
  updateLogControls();
  el("sensitive_filter_enabled").checked = settings.sensitive_filter_enabled;
  el("sensitive_words").value = (settings.sensitive_words || []).join("\n");
  updateSensitiveWordCount();
  updateEngineControls();
  renderDevices();
}

function renderDevices() {
  const kind = el("device_kind").value;
  const list = devices.filter(device => device.kind === kind);
  el("device_id").replaceChildren();
  list.forEach(device => {
    const option = document.createElement("option");
    option.value = device.id;
    option.textContent = `${device.name}${device.is_default ? "（默认）" : ""}`;
    el("device_id").appendChild(option);
  });
  const selectedExists = list.some(device => device.id === settings.device_id);
  el("device_id").value = selectedExists ? settings.device_id : (list.find(x => x.is_default)?.id || list[0]?.id || "");
}

function collect() {
  const result = {...settings};
  ids.forEach(id => {
    if (numberIds.has(id)) result[id] = Number(el(id).value);
    else if (id === "device_id") result[id] = el(id).value || null;
    else result[id] = el(id).value;
  });
  result.style = {...settings.style};
  result.logging_enabled = el("logging_enabled").checked;
  result.log_directory = el("log_directory").value.trim();
  result.sensitive_filter_enabled = el("sensitive_filter_enabled").checked;
  result.sensitive_words = normalizeSensitiveWords(el("sensitive_words").value.split(/\r?\n/));
  styleIds.forEach(id => result.style[id] = numberIds.has(id) ? Number(el(id).value) : el(id).value);
  result.style.bubble_enabled = el("bubble_enabled").checked;
  return result;
}

function normalizeSensitiveWords(words) {
  const seen = new Set();
  const normalized = [];
  words.forEach(word => {
    const value = word.trim();
    const key = value.toLocaleLowerCase();
    if (!value || seen.has(key)) return;
    seen.add(key);
    normalized.push(value);
  });
  return normalized;
}

function updateSensitiveWordCount() {
  const words = normalizeSensitiveWords(el("sensitive_words").value.split(/\r?\n/));
  el("sensitive_word_count").textContent = `${words.length} 个有效词条`;
}

async function importSensitiveWords() {
  const file = el("sensitive_words_file").files[0];
  if (!file) {
    notify("请先选择 TXT 文件");
    return;
  }
  const text = await file.text();
  const current = el("sensitive_words").value.split(/\r?\n/);
  const imported = text.split(/\r?\n/);
  el("sensitive_words").value = normalizeSensitiveWords([...current, ...imported]).join("\n");
  updateSensitiveWordCount();
  notify("敏感词已导入，保存设置后生效");
}

function updateLogControls() {
  const enabled = el("logging_enabled").checked;
  el("log_directory").disabled = !enabled;
  el("select_log_directory").disabled = !enabled;
}

function updateBubbleControls() {
  const enabled = el("bubble_enabled").checked;
  bubbleControlIds.forEach(id => { el(id).disabled = !enabled; });
}

function updateEngineControls() {
  const funasr = el("recognition_engine").value === "funasr";
  const aliyun = el("recognition_engine").value === "aliyun";
  ["model_size", "recognition_quality", "chinese_script"].forEach(id => {
    el(id).disabled = funasr || aliyun;
  });
  el("compute_preference").disabled = aliyun;
  el("language_hint").disabled = funasr || aliyun;
  el("initial_prompt").disabled = aliyun;
  el("aliyun_nls_appkey").disabled = !aliyun;
  el("aliyun_nls_token").disabled = !aliyun;
  el("partial_interval_ms").disabled = aliyun;
  if (aliyun) {
    el("engine_hint").textContent = "音频将发送到阿里云智能语音交互 NLS。语言和场景模型需要在 NLS 控制台配置；停顿断句支持 250 到 2000 毫秒。Token 会过期，失效后需要重新获取并保存。";
  } else if (funasr) {
    el("engine_hint").textContent = "FunASR Paraformer 主要识别中文和英语，并使用自定义术语作为热词。首次使用前运行 install-funasr.bat；切换引擎需要停止并重新启动字幕。";
  } else {
    el("engine_hint").textContent = "Whisper 适合中英日多语言。声音偏小时建议先尝试 +6 到 +12 dB；切换引擎需要停止并重新启动字幕。";
  }
}

async function selectLogDirectory() {
  const currentPath = el("log_directory").value.trim();
  const query = currentPath ? `?initial_directory=${encodeURIComponent(currentPath)}` : "";
  const result = await request(`/api/dialog/select-log-directory${query}`, {method: "POST"});
  if (result.path) el("log_directory").value = result.path;
}

function showState(state) {
  running = state.running;
  el("status").textContent = state.status;
  el("toggle").textContent = state.running ? "停止字幕" : "启动字幕";
  el("toggle").disabled = Boolean(state.stopping);
}

async function save() {
  settings = await request("/api/settings", {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify(collect())});
  notify("设置已保存");
}

async function toggle() {
  el("toggle").disabled = true;
  try {
    if (!running) await save();
    showState(await request(running ? "/api/session/stop" : "/api/session/start", {method: "POST"}));
  } catch (error) {
    notify(error.message);
    showState(await request("/api/session"));
  }
}

async function init() {
  try {
    [settings, devices] = await Promise.all([request("/api/settings"), request("/api/devices")]);
    fillForm();
    showState(await request("/api/session"));
  } catch (error) { notify(error.message); }
}

el("device_kind").addEventListener("change", renderDevices);
el("recognition_engine").addEventListener("change", updateEngineControls);
el("logging_enabled").addEventListener("change", updateLogControls);
el("bubble_enabled").addEventListener("change", updateBubbleControls);
el("select_log_directory").addEventListener("click", () => selectLogDirectory().catch(error => notify(error.message)));
el("sensitive_words").addEventListener("input", updateSensitiveWordCount);
el("import_sensitive_words").addEventListener("click", () => importSensitiveWords().catch(error => notify(error.message)));
el("background_opacity").addEventListener("input", event => el("opacity_value").textContent = event.target.value);
el("save").addEventListener("click", () => save().catch(error => notify(error.message)));
el("toggle").addEventListener("click", toggle);
el("open_overlay").addEventListener("click", () => window.open("/overlay", "_blank"));
setInterval(() => request("/api/session").then(showState).catch(() => {}), 1500);
init();
