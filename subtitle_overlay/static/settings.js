const ids = ["device_kind", "device_id", "recognition_engine", "aliyun_nls_appkey", "aliyun_nls_token", "model_size", "compute_preference", "recognition_quality", "language_hint", "chinese_script", "initial_prompt", "audio_gain_db", "silence_ms", "partial_interval_ms"];
const styleIds = ["width", "height", "font_family", "font_size", "text_color", "outline_color", "outline_width", "background_color", "background_opacity", "text_align", "line_height", "max_lines", "caption_hold_seconds", "caption_fade_ms", "bubble_mode", "bubble_image_fit", "bubble_width", "bubble_height", "caption_area_x", "caption_area_y", "caption_area_width", "caption_area_height", "bubble_corner", "bubble_tail_size", "bubble_radius", "bubble_border_color", "bubble_border_width", "bubble_padding_x", "bubble_padding_y"];
let settings;
let devices = [];
let running = false;

const el = id => document.getElementById(id);
const numberIds = new Set(["audio_gain_db", "silence_ms", "partial_interval_ms", "width", "height", "font_size", "outline_width", "background_opacity", "line_height", "max_lines", "caption_hold_seconds", "caption_fade_ms", "bubble_width", "bubble_height", "caption_area_x", "caption_area_y", "caption_area_width", "caption_area_height", "bubble_tail_size", "bubble_radius", "bubble_border_width", "bubble_padding_x", "bubble_padding_y"]);
const builtInBubbleControlIds = ["bubble_corner", "bubble_tail_size", "bubble_radius", "bubble_border_color", "bubble_border_width"];
const commonBubbleControlIds = ["bubble_mode", "bubble_padding_x", "bubble_padding_y"];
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
  bubble_width: "气泡宽度",
  bubble_height: "气泡高度",
  caption_area_x: "字幕区域横向位置",
  caption_area_y: "字幕区域纵向位置",
  caption_area_width: "字幕区域宽度",
  caption_area_height: "字幕区域高度",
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
  updateBubblePreview();
  renderBubbleEditor();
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
  const custom = el("bubble_mode").value === "custom";
  commonBubbleControlIds.forEach(id => { el(id).disabled = !enabled; });
  builtInBubbleControlIds.forEach(id => { el(id).disabled = !enabled || custom; });
  el("bubble_image_fit").disabled = !enabled || !custom;
  el("bubble_image_file").disabled = !enabled;
  el("upload_bubble_image").disabled = !enabled;
  el("delete_bubble_image").disabled = !enabled;
  renderBubbleEditor();
}

function updateBubblePreview(url) {
  const image = el("bubble_image_preview");
  const revision = settings?.style?.bubble_image_revision || 0;
  const source = url || `/api/assets/custom-bubble?v=${revision}`;
  image.onload = () => {
    image.classList.add("available");
    el("bubble_image_status").textContent = "已上传，可在 OBS 预览中查看效果";
    renderBubbleEditor();
  };
  image.onerror = () => {
    image.classList.remove("available");
    el("bubble_image_status").textContent = "尚未上传";
  };
  image.src = source;
}

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

function editorStyle() {
  return {
    bubble_width: Number(el("bubble_width").value) || 1280,
    bubble_height: Number(el("bubble_height").value) || 240,
    caption_area_x: Number(el("caption_area_x").value) || 0,
    caption_area_y: Number(el("caption_area_y").value) || 0,
    caption_area_width: Number(el("caption_area_width").value) || 0.92,
    caption_area_height: Number(el("caption_area_height").value) || 0.78,
  };
}

function renderBubbleEditor() {
  const stage = el("bubble_editor");
  const frame = el("bubble_editor_frame");
  const area = el("caption_area_editor");
  const image = el("bubble_editor_image");
  if (!stage || !frame || !area || !stage.clientWidth) return;
  const s = editorStyle();
  const scaleX = stage.clientWidth / 1920;
  const scaleY = stage.clientHeight / 1080;
  frame.style.width = `${clamp(s.bubble_width, 160, 1920) * scaleX}px`;
  frame.style.height = `${clamp(s.bubble_height, 80, 1080) * scaleY}px`;
  frame.style.background = el("bubble_mode").value === "built-in"
    ? hexRgba(el("background_color").value, Number(el("background_opacity").value))
    : "rgba(0,0,0,.08)";
  area.style.left = `${s.caption_area_x * 100}%`;
  area.style.top = `${s.caption_area_y * 100}%`;
  area.style.width = `${s.caption_area_width * 100}%`;
  area.style.height = `${s.caption_area_height * 100}%`;
  image.style.objectFit = {stretch: "fill", contain: "contain", cover: "cover"}[el("bubble_image_fit").value] || "fill";
  image.style.display = el("bubble_mode").value === "custom" && el("bubble_image_preview").classList.contains("available") ? "block" : "none";
  image.src = el("bubble_image_preview").src || "";
  el("bubble_editor_size").textContent = `气泡 ${Math.round(s.bubble_width)} × ${Math.round(s.bubble_height)} px`;
  updateInteractivePreview();
}

function hexRgba(hex, alpha) {
  const value = hex.replace("#", "");
  const n = Number.parseInt(value.length === 3 ? value.split("").map(x => x + x).join("") : value, 16);
  return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

function setEditorValues(values) {
  Object.entries(values).forEach(([id, value]) => { el(id).value = value; });
  el("width").value = el("bubble_width").value;
  el("height").value = el("bubble_height").value;
  renderBubbleEditor();
}

function updateInteractivePreview() {
  const iframe = el("obs_preview");
  if (!iframe?.contentWindow || !settings) return;
  iframe.contentWindow.postMessage({type: "preview-settings", settings: collect()}, location.origin);
}

el("obs_preview").addEventListener("load", updateInteractivePreview);

function startEditorDrag(event, mode) {
  if (!el("bubble_enabled").checked) return;
  event.preventDefault();
  const startX = event.clientX;
  const startY = event.clientY;
  const start = editorStyle();
  const frameRect = el("bubble_editor_frame").getBoundingClientRect();
  const stageRect = el("bubble_editor").getBoundingClientRect();

  const move = moveEvent => {
    const dx = moveEvent.clientX - startX;
    const dy = moveEvent.clientY - startY;
    if (mode === "bubble") {
      setEditorValues({
        bubble_width: Math.round(clamp(start.bubble_width + (dx / stageRect.width) * 3840, 160, 1920)),
        bubble_height: Math.round(clamp(start.bubble_height - (dy / stageRect.height) * 1080, 80, 1080)),
      });
      return;
    }
    if (mode === "caption-move") {
      setEditorValues({
        caption_area_x: clamp(start.caption_area_x + dx / frameRect.width, 0, 1 - start.caption_area_width),
        caption_area_y: clamp(start.caption_area_y + dy / frameRect.height, 0, 1 - start.caption_area_height),
      });
      return;
    }
    setEditorValues({
      caption_area_width: clamp(start.caption_area_width + dx / frameRect.width, 0.05, 1 - start.caption_area_x),
      caption_area_height: clamp(start.caption_area_height + dy / frameRect.height, 0.05, 1 - start.caption_area_y),
    });
  };
  const end = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", end);
    window.removeEventListener("pointercancel", end);
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", end);
  window.addEventListener("pointercancel", end);
}

async function uploadBubbleImage() {
  const file = el("bubble_image_file").files[0];
  if (!file) {
    notify("请先选择气泡图片");
    return;
  }
  const result = await request("/api/assets/custom-bubble", {
    method: "POST",
    headers: {"Content-Type": file.type || "application/octet-stream"},
    body: file,
  });
  settings = result.settings;
  fillForm();
  updateBubblePreview(result.url);
  notify("自定义气泡已上传并启用");
}

async function deleteBubbleImage() {
  const result = await request("/api/assets/custom-bubble", {method: "DELETE"});
  settings = result.settings;
  fillForm();
  notify("自定义气泡已删除，已切换为内置气泡");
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
el("bubble_mode").addEventListener("change", updateBubbleControls);
el("bubble_image_fit").addEventListener("change", renderBubbleEditor);
el("background_color").addEventListener("input", renderBubbleEditor);
el("background_opacity").addEventListener("input", renderBubbleEditor);
el("bubble_editor_frame").querySelector(".bubble-resize-handle").addEventListener("pointerdown", event => startEditorDrag(event, "bubble"));
el("caption_area_editor").addEventListener("pointerdown", event => {
  if (event.target.classList.contains("caption-resize-handle")) return;
  startEditorDrag(event, "caption-move");
});
el("caption_area_editor").querySelector(".caption-resize-handle").addEventListener("pointerdown", event => startEditorDrag(event, "caption-resize"));
el("upload_bubble_image").addEventListener("click", () => uploadBubbleImage().catch(error => notify(error.message)));
el("delete_bubble_image").addEventListener("click", () => deleteBubbleImage().catch(error => notify(error.message)));
el("select_log_directory").addEventListener("click", () => selectLogDirectory().catch(error => notify(error.message)));
el("sensitive_words").addEventListener("input", updateSensitiveWordCount);
el("import_sensitive_words").addEventListener("click", () => importSensitiveWords().catch(error => notify(error.message)));
el("background_opacity").addEventListener("input", event => el("opacity_value").textContent = event.target.value);
el("save").addEventListener("click", () => save().catch(error => notify(error.message)));
el("toggle").addEventListener("click", toggle);
el("open_overlay").addEventListener("click", () => window.open("/overlay", "_blank"));
setInterval(() => request("/api/session").then(showState).catch(() => {}), 1500);
window.addEventListener("resize", renderBubbleEditor);
init();
