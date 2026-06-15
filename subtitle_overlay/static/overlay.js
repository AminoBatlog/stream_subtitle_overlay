(() => {
  const shell = document.getElementById("captions");
  const root = document.getElementById("caption-lines");
  const customBubble = document.getElementById("custom-bubble");
  const previewMode = new URLSearchParams(location.search).get("preview") === "1";
  let maxLines = 4;
  let holdDurationMs = 5000;
  let fadeDurationMs = 800;
  let currentId = null;
  let finalizedThrough = 0;
  let previewHasLiveCaption = false;
  customBubble.onload = () => customBubble.classList.add("ready");
  customBubble.onerror = () => customBubble.classList.remove("ready");

  function updatePreviewScale() {
    if (!previewMode) return;
    const scale = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
    document.documentElement.style.setProperty("--preview-scale", scale);
  }

  if (previewMode) {
    document.documentElement.classList.add("preview-mode");
    updatePreviewScale();
    window.addEventListener("resize", updatePreviewScale);
  }

  function applySettings(settings) {
    const s = settings.style;
    const css = document.documentElement.style;
    css.setProperty("--caption-width", `${s.width}px`);
    css.setProperty("--caption-height", `${s.height}px`);
    css.setProperty("--bubble-width", `${s.bubble_width || s.width}px`);
    css.setProperty("--bubble-height", `${s.bubble_height || s.height}px`);
    css.setProperty("--caption-area-x", `${s.caption_area_x * 100}%`);
    css.setProperty("--caption-area-y", `${s.caption_area_y * 100}%`);
    css.setProperty("--caption-area-width", `${s.caption_area_width * 100}%`);
    css.setProperty("--caption-area-height", `${s.caption_area_height * 100}%`);
    css.setProperty("--font-family", `"${s.font_family}", sans-serif`);
    css.setProperty("--font-size", `${s.font_size}px`);
    css.setProperty("--text-color", s.text_color);
    css.setProperty("--outline-color", s.outline_color);
    css.setProperty("--outline-width", `${s.outline_width}px`);
    css.setProperty("--background", hexRgba(s.background_color, s.background_opacity));
    css.setProperty("--text-align", s.text_align);
    css.setProperty("--line-height", s.line_height);
    css.setProperty("--caption-fade-duration", `${s.caption_fade_ms}ms`);
    css.setProperty("--bubble-tail-size", `${s.bubble_tail_size}px`);
    css.setProperty("--bubble-tail-inset", `${Math.round(s.bubble_tail_size * 0.55)}px`);
    css.setProperty("--bubble-radius", `${s.bubble_radius}px`);
    css.setProperty("--bubble-border-color", s.bubble_border_color);
    css.setProperty("--bubble-border-width", `${s.bubble_border_width}px`);
    css.setProperty("--bubble-padding-x", `${s.bubble_padding_x}px`);
    css.setProperty("--bubble-padding-y", `${s.bubble_padding_y}px`);
    const fit = {stretch: "fill", contain: "contain", cover: "cover"}[s.bubble_image_fit] || "fill";
    css.setProperty("--bubble-image-fit", fit);
    const custom = s.bubble_enabled && s.bubble_mode === "custom";
    const bubbleSource = custom ? `/api/assets/custom-bubble?v=${s.bubble_image_revision || 0}` : "";
    if (customBubble.getAttribute("src") !== bubbleSource) {
      customBubble.classList.remove("ready");
      customBubble.src = bubbleSource;
    }
    shell.className = s.bubble_enabled
      ? `bubble-enabled bubble-${s.bubble_corner}${custom ? " custom-bubble" : ""}`
      : "";
    maxLines = s.max_lines;
    holdDurationMs = s.caption_hold_seconds * 1000;
    fadeDurationMs = s.caption_fade_ms;
    [...root.children].forEach(line => {
      if (!line.classList.contains("leaving") && !line.classList.contains("preview-placeholder")) {
        scheduleLineExpiry(line);
      }
    });
    trimLines();
  }

  function hexRgba(hex, alpha) {
    const value = hex.replace("#", "");
    const n = Number.parseInt(value.length === 3 ? value.split("").map(x => x + x).join("") : value, 16);
    return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
  }

  function clear() {
    [...root.children].forEach(removeLine);
    currentId = null;
    finalizedThrough = 0;
  }

  function showPreviewPlaceholder() {
    if (!previewMode || previewHasLiveCaption || root.querySelector(".preview-placeholder")) return;
    const line = document.createElement("div");
    line.className = "caption-line preview-placeholder";
    line.textContent = "字幕安全区域预览：启动字幕后这里会显示实时识别内容";
    root.appendChild(line);
  }

  function removePreviewPlaceholder() {
    root.querySelector(".preview-placeholder")?.remove();
  }

  function removeLine(line) {
    if (!line || line.classList.contains("leaving")) return;
    clearTimeout(line._expiryTimer);
    line._expiryTimer = null;
    line.classList.remove("entering", "partial");
    line.classList.add("leaving");
    setTimeout(() => line.remove(), fadeDurationMs);
  }

  function scheduleLineExpiry(line) {
    clearTimeout(line._expiryTimer);
    line._expiryTimer = null;
    if (holdDurationMs <= 0 || line.classList.contains("leaving")) return;
    const timestampKey = line.classList.contains("partial") ? "updatedAt" : "finalizedAt";
    const startedAt = Number(line.dataset[timestampKey] || Date.now());
    line.dataset[timestampKey] = startedAt;
    const remaining = Math.max(0, startedAt + holdDurationMs - Date.now());
    line._expiryTimer = setTimeout(() => removeLine(line), remaining);
  }

  function trimLines() {
    const activeLines = [...root.children].filter(line => !line.classList.contains("leaving"));
    activeLines.slice(0, Math.max(0, activeLines.length - maxLines)).forEach(removeLine);
  }

  function splitCharacters(text) {
    if (typeof Intl !== "undefined" && Intl.Segmenter) {
      return [...new Intl.Segmenter(undefined, {granularity: "grapheme"}).segment(text)]
        .map(item => item.segment);
    }
    return Array.from(text);
  }

  function commonPrefixLength(previous, next) {
    const limit = Math.min(previous.length, next.length);
    let index = 0;
    while (index < limit && previous[index] === next[index]) index += 1;
    return index;
  }

  function updateLineText(line, text) {
    if (line.textContent === text) return;
    const previous = splitCharacters(line.textContent || "");
    const next = splitCharacters(text);
    const prefixLength = commonPrefixLength(previous, next);
    const fragment = document.createDocumentFragment();
    if (prefixLength) {
      fragment.appendChild(document.createTextNode(next.slice(0, prefixLength).join("")));
    }
    const changed = next.slice(prefixLength);
    const delayStep = changed.length > 1 ? Math.min(38, 700 / changed.length) : 0;
    changed.forEach((character, index) => {
      const span = document.createElement("span");
      span.className = "caption-char entering-char";
      span.style.setProperty("--char-delay", `${Math.round(index * delayStep)}ms`);
      span.textContent = character;
      fragment.appendChild(span);
    });
    line.replaceChildren(fragment);
  }

  function caption(event) {
    if (event.kind === "partial" && event.utterance_id <= finalizedThrough) return;
    let line = root.querySelector(`[data-id="${event.utterance_id}"]:not(.leaving)`);
    if (event.kind === "final" && !event.text) {
      removeLine(line);
      finalizedThrough = Math.max(finalizedThrough, event.utterance_id);
      return;
    }
    if (!line) {
      line = document.createElement("div");
      line.className = "caption-line partial";
      line.dataset.id = event.utterance_id;
      root.appendChild(line);
    }
    updateLineText(line, event.text);
    currentId = event.utterance_id;
    if (event.kind === "final") {
      line.classList.remove("partial");
      line.dataset.finalizedAt = Date.now();
      scheduleLineExpiry(line);
      finalizedThrough = Math.max(finalizedThrough, event.utterance_id);
      currentId = null;
    } else {
      line.dataset.updatedAt = Date.now();
      scheduleLineExpiry(line);
    }
    trimLines();
  }

  function connect() {
    const protocol = location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${protocol}://${location.host}/ws/overlay`);
    socket.onmessage = ({data}) => {
      const event = JSON.parse(data);
      if (event.type === "init") {
        applySettings(event.settings);
        showPreviewPlaceholder();
      }
      if (event.type === "settings") applySettings(event.settings);
      if (event.type === "caption") {
        if (previewMode) {
          previewHasLiveCaption = true;
          removePreviewPlaceholder();
        }
        caption(event);
      }
      if (event.type === "clear") {
        clear();
        if (previewMode) {
          previewHasLiveCaption = false;
          setTimeout(showPreviewPlaceholder, fadeDurationMs);
        }
      }
    };
    socket.onclose = () => setTimeout(connect, 1500);
  }
  window.addEventListener("message", event => {
    if (event.origin !== location.origin || event.data?.type !== "preview-settings") return;
    applySettings(event.data.settings);
  });
  connect();
})();
