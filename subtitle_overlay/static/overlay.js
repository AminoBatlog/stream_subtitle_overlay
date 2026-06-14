(() => {
  const shell = document.getElementById("captions");
  const root = document.getElementById("caption-lines");
  let maxLines = 4;
  let holdDurationMs = 5000;
  let fadeDurationMs = 800;
  let currentId = null;
  let finalizedThrough = 0;

  function applySettings(settings) {
    const s = settings.style;
    const css = document.documentElement.style;
    css.setProperty("--caption-width", `${s.width}px`);
    css.setProperty("--caption-height", `${s.height}px`);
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
    shell.className = s.bubble_enabled ? `bubble-enabled bubble-${s.bubble_corner}` : "";
    maxLines = s.max_lines;
    holdDurationMs = s.caption_hold_seconds * 1000;
    fadeDurationMs = s.caption_fade_ms;
    [...root.children].forEach(line => {
      if (!line.classList.contains("partial") && !line.classList.contains("leaving")) {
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
    const finalizedAt = Number(line.dataset.finalizedAt || Date.now());
    line.dataset.finalizedAt = finalizedAt;
    const remaining = Math.max(0, finalizedAt + holdDurationMs - Date.now());
    line._expiryTimer = setTimeout(() => removeLine(line), remaining);
  }

  function trimLines() {
    const activeLines = [...root.children].filter(line => !line.classList.contains("leaving"));
    activeLines.slice(0, Math.max(0, activeLines.length - maxLines)).forEach(removeLine);
  }

  function updateLineText(line, text, isNew, targetOpacity) {
    if (line.textContent === text) return;
    line.textContent = text;
    if (isNew || line.classList.contains("leaving") || !line.animate) return;

    if (line._textAnimation) line._textAnimation.cancel();
    const animation = line.animate(
      [
        {opacity: targetOpacity * 0.55, transform: "translateY(3px)", filter: "blur(1.5px)"},
        {opacity: targetOpacity, transform: "translateY(0)", filter: "blur(0)"},
      ],
      {duration: 180, easing: "cubic-bezier(.2, .75, .25, 1)"},
    );
    line._textAnimation = animation;
    const release = () => {
      if (line._textAnimation === animation) line._textAnimation = null;
    };
    animation.onfinish = release;
    animation.oncancel = release;
  }

  function caption(event) {
    if (event.kind === "partial" && event.utterance_id <= finalizedThrough) return;
    let line = root.querySelector(`[data-id="${event.utterance_id}"]:not(.leaving)`);
    if (event.kind === "final" && !event.text) {
      removeLine(line);
      finalizedThrough = Math.max(finalizedThrough, event.utterance_id);
      return;
    }
    const isNew = !line;
    if (isNew) {
      line = document.createElement("div");
      line.className = "caption-line partial entering";
      line.dataset.id = event.utterance_id;
      root.appendChild(line);
      requestAnimationFrame(() => requestAnimationFrame(() => line.classList.remove("entering")));
    }
    updateLineText(line, event.text, isNew, event.kind === "partial" ? 0.82 : 1);
    currentId = event.utterance_id;
    if (event.kind === "final") {
      line.classList.remove("partial");
      line.dataset.finalizedAt = Date.now();
      scheduleLineExpiry(line);
      finalizedThrough = Math.max(finalizedThrough, event.utterance_id);
      currentId = null;
    }
    trimLines();
  }

  function connect() {
    const protocol = location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${protocol}://${location.host}/ws/overlay`);
    socket.onmessage = ({data}) => {
      const event = JSON.parse(data);
      if (event.type === "init") applySettings(event.settings);
      if (event.type === "settings") applySettings(event.settings);
      if (event.type === "caption") caption(event);
      if (event.type === "clear") clear();
    };
    socket.onclose = () => setTimeout(connect, 1500);
  }
  connect();
})();
