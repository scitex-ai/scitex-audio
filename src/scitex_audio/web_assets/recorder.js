function wav(chunks, sampleRate) {
  const bytes = chunks.reduce((total, chunk) => total + chunk.byteLength, 0);
  const header = new DataView(new ArrayBuffer(44));
  const ascii = (offset, text) => {
    for (let i = 0; i < text.length; i++) header.setUint8(offset + i, text.charCodeAt(i));
  };
  ascii(0, "RIFF");
  header.setUint32(4, 36 + bytes, true);
  ascii(8, "WAVEfmt ");
  header.setUint32(16, 16, true);
  header.setUint16(20, 1, true);
  header.setUint16(22, 1, true);
  header.setUint32(24, sampleRate, true);
  header.setUint32(28, sampleRate * 2, true);
  header.setUint16(32, 2, true);
  header.setUint16(34, 16, true);
  ascii(36, "data");
  header.setUint32(40, bytes, true);
  return new Blob([header.buffer, ...chunks], { type: "audio/wav" });
}

function mountRecorder(form) {
  const endpoint = new URL(form.dataset.transcribeUrl, location.href);
  const worklet = new URL(form.dataset.workletUrl, location.href);
  if (endpoint.origin !== location.origin || worklet.origin !== location.origin) return;

  const start = form.querySelector("[data-record-start]");
  const stop = form.querySelector("[data-record-stop]");
  const status = form.querySelector("[data-record-status]");
  const output = form.querySelector("[data-record-text]");
  const download = form.querySelector("[data-record-download]");
  let session;
  let objectUrl;

  async function transcribe(chunk, sampleRate, offset) {
    const data = new FormData();
    data.set("audio", wav([chunk], sampleRate), "recording.wav");
    if (form.dataset.language) data.set("language", form.dataset.language);
    const headers = {};
    const csrf = form.elements.namedItem("csrfmiddlewaretoken");
    if (csrf?.value) headers["X-CSRFToken"] = csrf.value;
    const response = await fetch(endpoint, {
      method: "POST",
      body: data,
      headers,
      mode: "same-origin",
      redirect: "error",
      signal: AbortSignal.timeout(45000),
    });
    if (!response.ok) throw new Error("Transcription failed");
    const result = await response.json();
    if (!result.success || typeof result.text !== "string") throw new Error("Transcription failed");
    if (result.text.trim()) {
      const seconds = Math.floor(offset / sampleRate);
      const stamp = [Math.floor(seconds / 60), seconds % 60]
        .map((part) => String(part).padStart(2, "0")).join(":");
      output.value += (output.value ? "\n" : "") + stamp + " " + result.text.trim();
    }
  }

  function finish() {
    const active = session;
    if (!active) return;
    clearTimeout(active.timer);
    session = null;
    active.stream.getTracks().forEach((track) => track.stop());
    void active.context.close();
    stop.disabled = true;
    if (active.chunks.length) {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      objectUrl = URL.createObjectURL(wav(active.chunks, active.context.sampleRate));
      download.href = objectUrl;
      download.hidden = false;
    }
    status.textContent = form.dataset.finishingLabel;
    void active.queue.finally(() => {
      status.textContent = active.incomplete ? form.dataset.errorLabel : form.dataset.completeLabel;
      start.disabled = false;
    });
  }

  function requestStop() {
    if (!session) return;
    stop.disabled = true;
    session.stream.getTracks().forEach((track) => track.stop());
    session.node.port.postMessage("stop");
    clearTimeout(session.timer);
    session.timer = setTimeout(finish, 1000);
  }

  start.addEventListener("click", async () => {
    start.disabled = true;
    let stream;
    let context;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } });
      context = new AudioContext({ sampleRate: 16000 });
      await context.resume();
      await context.audioWorklet.addModule(worklet);
      const node = new AudioWorkletNode(context, "scitex-pcm-capture");
      const active = { stream, context, node, chunks: [], frames: 0, queue: Promise.resolve(), pending: 0 };
      session = active;
      node.port.onmessage = ({ data }) => {
        if (data.stopped) {
          finish();
          return;
        }
        const chunk = data.samples;
        const offset = active.frames;
        active.frames += chunk.length;
        active.chunks.push(chunk);
        if (active.pending >= 3) {
          active.incomplete = true;
          status.textContent = form.dataset.errorLabel;
          return;
        }
        active.pending++;
        active.queue = active.queue.then(() => transcribe(chunk, context.sampleRate, offset)).catch(() => {
          active.incomplete = true;
          status.textContent = form.dataset.errorLabel;
        }).finally(() => active.pending--);
      };
      context.createMediaStreamSource(stream).connect(node).connect(context.destination);
      active.timer = setTimeout(requestStop, 60 * 60 * 1000);
      status.textContent = form.dataset.recordingLabel;
      output.value = "";
      download.hidden = true;
      stop.disabled = false;
    } catch {
      session = null;
      stream?.getTracks().forEach((track) => track.stop());
      if (context) void context.close();
      status.textContent = form.dataset.errorLabel;
      start.disabled = false;
    }
  });
  stop.addEventListener("click", requestStop);
  window.addEventListener("pagehide", () => {
    session?.stream.getTracks().forEach((track) => track.stop());
    if (objectUrl) URL.revokeObjectURL(objectUrl);
  });
}

for (const form of document.querySelectorAll("[data-scitex-recorder]")) mountRecorder(form);
