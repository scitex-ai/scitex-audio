// Render time-aligned transcript regions over an existing waveform.
// Each segment may carry a CSS class and a label for the host's presentation.
export function renderTranscriptRegions(waveform, layer, duration, segments) {
  const regions = document.createDocumentFragment();
  if (Number.isFinite(duration) && duration > 0) {
    const { width, height } = waveform.viewBox.baseVal;
    for (const { start, end, className, label } of segments) {
      if (!Number.isFinite(start) || !Number.isFinite(end)) continue;
      const from = Math.max(0, start);
      const to = Math.min(duration, end);
      if (to <= from) continue;

      const region = document.createElementNS(waveform.namespaceURI, "rect");
      if (className) region.setAttribute("class", className);
      region.setAttribute("x", (from / duration) * width);
      region.setAttribute("width", ((to - from) / duration) * width);
      region.setAttribute("height", height);
      if (label) {
        const title = document.createElementNS(waveform.namespaceURI, "title");
        title.textContent = label;
        region.append(title);
      }
      regions.append(region);
    }
  }
  layer.replaceChildren(regions);
}

export function bindSentenceEditor(dialog, csrf) {
  const form = dialog.querySelector("form");
  const text = form.querySelector("textarea");
  const original = form.querySelector("[data-original]");
  const error = form.querySelector("[data-error]");
  const save = form.querySelector('[type="submit"]');
  let current;

  async function request(path, options) {
    const response = await fetch(path, {
      credentials: "same-origin",
      ...options,
    });
    const result = await response.json();
    if (!response.ok)
      throw new Error(result.error || "Transcript edit failed.");
    return result;
  }

  form.querySelector("[data-cancel]").onclick = () => dialog.close();
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const session = current;
    if (!session?.record || save.disabled) return;
    save.disabled = true;
    error.textContent = "";
    const { sentence, revision } = session.record;
    try {
      const result = await request(session.path, {
        method: "POST",
        headers: { "X-CSRFToken": csrf, "Content-Type": "application/json" },
        body: JSON.stringify({ sentence, revision, text: text.value }),
      });
      session.onSave(result.text);
      if (current === session && dialog.open) dialog.close();
    } catch (reason) {
      if (current === session) error.textContent = reason.message;
    } finally {
      if (current === session) save.disabled = false;
    }
  });

  return async (path, onSave) => {
    const session = { path, onSave };
    current = session;
    original.textContent = "";
    error.textContent = "Loading…";
    text.value = "";
    save.disabled = true;
    dialog.showModal();
    try {
      const result = await request(path);
      if (current !== session || !dialog.open) return;
      session.record = result;
      original.textContent = result.heard;
      text.value = result.text;
      error.textContent = "";
      save.disabled = false;
      text.focus();
    } catch (reason) {
      if (current === session) error.textContent = reason.message;
    }
  };
}
