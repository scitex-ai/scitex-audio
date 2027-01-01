// Audio App: drag-and-drop upload, live progress, transcript view with
// click-to-play timestamps, inline speaker naming and a download menu.
// All URLs are relative to the app mount (no absolute /api paths).
import {
  bindSentenceEditor,
  renderTranscriptRegions,
} from "./recording-review.js";

(function () {
  "use strict";
  const root = document.querySelector("[data-audio-app]");
  if (!root) return;
  const query = window.location.search; // keeps ?project=owner/slug
  const csrf = root.dataset.csrf;
  const $ = (sel, el) => (el || root).querySelector(sel);
  const el = (tag, attrs, text) => {
    const e = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => e.setAttribute(k, v));
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const clock = (t) => {
    t = Math.max(0, Math.floor(t));
    const p = (n) => String(n).padStart(2, "0");
    return `${p(Math.floor(t / 3600))}:${p(Math.floor((t % 3600) / 60))}:${p(t % 60)}`;
  };
  const url = (path) => path + query;
  const editSentence = bindSentenceEditor($("#audio-correction"), csrf);

  // ---------------------------------------------------------- upload
  const drop = $("#audio-drop");
  const input = $("#audio-files");
  const message = $("#audio-message");
  drop.addEventListener("click", () => input.click());
  drop.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") input.click();
  });
  ["dragenter", "dragover"].forEach((t) =>
    drop.addEventListener(t, (e) => {
      e.preventDefault();
      drop.classList.add("is-over");
    }),
  );
  ["dragleave", "drop"].forEach((t) =>
    drop.addEventListener(t, (e) => {
      e.preventDefault();
      drop.classList.remove("is-over");
    }),
  );
  drop.addEventListener("drop", (e) => upload(e.dataTransfer.files));
  input.addEventListener("change", () => upload(input.files));

  async function upload(files) {
    const list = Array.from(files || []);
    for (const [i, file] of list.entries()) {
      message.textContent = `Uploading ${file.name} (${i + 1}/${list.length})…`;
      const form = new FormData($("#audio-options"));
      form.append("file", file);
      const r = await fetch(url("transcriptions/"), {
        method: "POST",
        body: form,
        credentials: "same-origin",
        headers: { "X-CSRFToken": csrf },
      });
      const body = await r.json();
      if (!r.ok) {
        message.textContent = `${file.name}: ${body.error || "upload failed"}`;
        continue;
      }
      addRow(body);
    }
    if (list.length) message.textContent = "Queued. Progress updates below.";
    input.value = "";
  }

  // ------------------------------------------------------------ jobs
  const tbody = $("#audio-jobs");
  function addRow(st) {
    const empty = tbody.querySelector("[data-empty]");
    if (empty) empty.remove();
    const row = el("tr", { "data-job": st.id });
    row.innerHTML =
      '<td class="name"></td><td class="state"></td><td><progress max="1"></progress></td>' +
      '<td class="quality"></td><td class="speakers"></td><td class="actions"></td>';
    tbody.prepend(row);
    render(row, st);
    poll(row);
  }

  function render(row, st) {
    row.dataset.state = st.state;
    $(".name", row).textContent =
      (st.options && st.options.title) || st.source || st.id.slice(0, 8);
    const state = $(".state", row);
    state.textContent =
      st.state + (st.state === "running" && st.stage ? ` (${st.stage})` : "");
    state.classList.toggle(
      "is-failed",
      st.state === "failed" || st.state === "interrupted",
    );
    if (st.error) state.title = st.error;
    $("progress", row).value = st.progress || 0;
    $(".quality", row).textContent = st.quality ? st.quality.status : "";
    const names = st.speaker_names || {};
    $(".speakers", row).textContent = (st.speakers || [])
      .map((k) => names[k] || k)
      .join(", ");
    const actions = $(".actions", row);
    actions.replaceChildren();
    if (st.formats && st.formats.length) {
      const open = el(
        "button",
        { type: "button", class: "stx-button stx-button--primary" },
        "Open",
      );
      open.addEventListener("click", () => openTranscript(st.id, row));
      actions.append(open, " ", downloadMenu(st.id));
    }
    if (st.state === "interrupted" || st.state === "failed") {
      const again = el(
        "button",
        { type: "button", class: "stx-button" },
        "Resume",
      );
      again.addEventListener("click", async () => {
        const r = await fetch(url(`transcriptions/${st.id}/resume`), {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRFToken": csrf },
        });
        const body = await r.json();
        if (r.ok) {
          render(row, body);
          poll(row);
        } else {
          message.textContent = body.error;
        }
      });
      actions.append(" ", again);
    }
  }

  function poll(row) {
    fetch(url(`transcriptions/${row.dataset.job}/`), {
      credentials: "same-origin",
    })
      .then((r) => r.json())
      .then((st) => {
        render(row, st);
        if (st.state === "queued" || st.state === "running")
          setTimeout(() => poll(row), 2000);
      });
  }

  function downloadMenu(id) {
    const menu = el("details", { class: "audio-menu" });
    menu.append(el("summary", { class: "stx-button" }, "Download ▾"));
    const ul = el("ul");
    [
      ["Minutes (Word)", `minutes.docx`],
      ["Minutes (Markdown)", `minutes.md`],
      ["Minutes (text)", `minutes.txt`],
      ["Transcript (txt)", `result.txt`],
      ["Subtitles (srt)", `result.srt`],
      ["Data (json)", `result.json`],
    ].forEach(([label, file]) => {
      const li = el("li");
      li.append(el("a", { href: url(`transcriptions/${id}/${file}`) }, label));
      ul.append(li);
    });
    menu.append(ul);
    return menu;
  }

  // Server-rendered rows: fetch the live status once (names, menus), keep polling if active.
  tbody.querySelectorAll("tr[data-job]").forEach(poll);

  // ------------------------------------------------------ transcript
  const panel = $("#audio-transcript");
  const player = $("#audio-player");
  const wavePlayer = $("#audio-wave-player");
  const waveform = $("#audio-waveform");
  const waveSpeakers = $("#audio-wave-speakers");
  const play = $("#audio-wave-play");
  const filters = $("#audio-speaker-filters");
  let segRows = [];
  let selectedSpeaker = null;

  let opening = 0;
  let waveRequest;

  async function openTranscript(id, row) {
    const request = ++opening;
    waveRequest?.abort();
    tbody
      .querySelectorAll("tr.is-open")
      .forEach((r) => r.classList.remove("is-open"));
    if (row) row.classList.add("is-open");
    const r = await fetch(url(`transcriptions/${id}/transcript`), {
      credentials: "same-origin",
    });
    const data = await r.json();
    if (request !== opening) return;
    if (!r.ok) {
      player.pause();
      panel.hidden = true;
      message.textContent = data.error;
      return;
    }
    panel.hidden = false;
    panel.dataset.job = id;
    $("#audio-transcript-title").textContent = row
      ? $(".name", row).textContent
      : id.slice(0, 8);
    $("#audio-transcript-meta").textContent =
      `${clock(data.duration)} · ${data.language || "?"} · quality ${data.quality.status || "?"}`;
    $("#audio-transcript-menu").replaceChildren(downloadMenu(id));
    wavePlayer.hidden = true;
    waveSpeakers.replaceChildren();
    player.hidden = false;
    player.src = url(`transcriptions/${id}/audio`);
    waveRequest = new AbortController();
    loadWaveform(id, waveRequest.signal);
    selectedSpeaker = null;
    $("#audio-speaker-editor").open = false;
    renderSpeakers(id, data);
    renderSegments(data);
    renderSpeakerFilters(data);
    panel.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function loadWaveform(id, signal) {
    try {
      const response = await fetch(url(`transcriptions/${id}/waveform`), {
        signal,
      });
      if (!response.ok) return;
      const { peaks } = await response.json();
      if (signal.aborted || !peaks.length) return;
      const width = waveform.viewBox.baseVal.width;
      const stride = Math.ceil(peaks.length / 220);
      const samples = [];
      for (let i = 0; i < peaks.length; i += stride) {
        samples.push(Math.max(...peaks.slice(i, i + stride)));
      }
      const path = samples.map((peak, index) => {
        const x = (((index + 0.5) * width) / samples.length).toFixed(2);
        const height = Math.max(0.4, peak * 42);
        return `M${x} ${(50 - height).toFixed(2)}V${(50 + height).toFixed(2)}`;
      });
      $("#audio-wave-peaks").setAttribute("d", path.join(" "));
      wavePlayer.hidden = false;
      player.hidden = true;
      renderWaveSpeakers();
      updateWaveform();
    } catch {
      // The native player is already available if the waveform request fails.
    }
  }

  function renderWaveSpeakers() {
    const regions = segRows
      .filter(({ row }) => !row.hidden)
      .map(({ seg, speakerClass, speakerName }) => ({
        start: seg.start,
        end: seg.end,
        className: `audio-wave-region ${speakerClass}`,
        label: `${clock(seg.start)} · ${speakerName} · ${seg.text}`,
      }));
    renderTranscriptRegions(waveform, waveSpeakers, player.duration, regions);
  }

  function updateWaveform() {
    const t = player.currentTime;
    const duration = Number.isFinite(player.duration) ? player.duration : 0;
    const x = duration ? (t / duration) * waveform.viewBox.baseVal.width : 0;
    const head = $("#audio-wave-head");
    head.setAttribute("x1", x);
    head.setAttribute("x2", x);
    waveform.setAttribute("aria-valuemax", duration.toFixed(2));
    waveform.setAttribute("aria-valuenow", t.toFixed(2));
    waveform.setAttribute(
      "aria-valuetext",
      `${clock(t)} of ${clock(duration)}`,
    );
    $("#audio-wave-time").textContent = `${clock(t)} / ${clock(duration)}`;
    play.setAttribute("aria-label", player.paused ? "Play" : "Pause");
    play.dataset.playing = String(!player.paused);
  }

  function updateTimeline() {
    if (Number.isFinite(player.duration)) {
      $("#audio-wave-start").textContent = clock(0);
      $("#audio-wave-mid").textContent = clock(player.duration / 2);
      $("#audio-wave-end").textContent = clock(player.duration);
    }
    renderWaveSpeakers();
  }

  function seekWaveform(time) {
    if (Number.isFinite(player.duration)) {
      player.currentTime = Math.max(0, Math.min(time, player.duration));
      updateWaveform();
    }
  }

  function togglePlayback() {
    if (player.paused)
      player.play().catch(() => {
        message.textContent = "Could not play this recording.";
      });
    else player.pause();
  }

  play.addEventListener("click", togglePlayback);
  waveform.addEventListener("click", (event) => {
    const bounds = waveform.getBoundingClientRect();
    seekWaveform(
      ((event.clientX - bounds.left) / bounds.width) * player.duration,
    );
  });
  waveform.addEventListener("keydown", (event) => {
    const times = {
      ArrowLeft: player.currentTime - 1,
      ArrowRight: player.currentTime + 1,
      ArrowDown: player.currentTime - 1,
      ArrowUp: player.currentTime + 1,
      Home: 0,
      End: player.duration,
    };
    if (Object.hasOwn(times, event.key)) seekWaveform(times[event.key]);
    else if (event.key === " " || event.key === "Enter") togglePlayback();
    else return;
    event.preventDefault();
  });
  for (const event of [
    "loadedmetadata",
    "durationchange",
    "seeked",
    "timeupdate",
    "play",
    "pause",
    "ended",
  ]) {
    player.addEventListener(event, updateWaveform);
  }
  player.addEventListener("durationchange", updateTimeline);

  function nameOf(data, label) {
    const s = data.speakers.find((x) => x.label === label);
    return (s && s.name) || label || "Unknown speaker";
  }

  function renderSpeakerFilters(data) {
    filters.replaceChildren();
    const choices = [{ label: null }, ...data.speakers];
    const labels = new Set(data.speakers.map(({ label }) => label));
    if (data.segments.some((seg) => !labels.has(seg.label))) {
      choices.push({ label: "" });
    }
    choices.forEach(({ label, index }) => {
      const button = el("button", {
        type: "button",
        class: "stx-button audio-speaker-filter",
        "aria-pressed": String(label === selectedSpeaker),
      });
      if (label !== null) {
        button.classList.add(
          index == null ? "spk-unknown" : `spk-${index % 8}`,
        );
        button.append(el("span", { class: "dot", "aria-hidden": "true" }, "●"));
      }
      button.append(label === null ? "All speakers" : nameOf(data, label));
      button.addEventListener("click", () => {
        selectedSpeaker = label;
        filters.querySelectorAll("button").forEach((choice) => {
          choice.setAttribute("aria-pressed", String(choice === button));
        });
        showSelectedSpeaker(data);
      });
      filters.append(button);
    });
    showSelectedSpeaker(data);
  }

  function showSelectedSpeaker(data) {
    const labels = new Set(data.speakers.map(({ label }) => label));
    let visible = 0;
    segRows.forEach(({ row, seg }) => {
      const label = labels.has(seg.label) ? seg.label : "";
      row.hidden = selectedSpeaker !== null && selectedSpeaker !== label;
      if (!row.hidden) visible += 1;
    });
    $("#audio-speaker-count").textContent =
      `${visible} of ${segRows.length} segments`;
    renderWaveSpeakers();
  }

  function renderSpeakers(id, data) {
    const box = $("#audio-speakers");
    box.replaceChildren();
    const datalist = $("#audio-known-names");
    datalist.replaceChildren(
      ...data.known_names.map((n) => el("option", { value: n })),
    );
    data.speakers.forEach((s) => {
      const chip = el("label", { class: `audio-speaker spk-${s.index % 8}` });
      chip.append(el("span", { class: "dot" }, "●"), el("strong", {}, s.label));
      const name = el("input", {
        class: "stx-input stx-input--compact",
        value: s.name,
        placeholder: "Name…",
        list: "audio-known-names",
        "aria-label": `Name for ${s.label}`,
      });
      const save = async () => {
        if (name.value === s.name) return;
        const r = await fetch(url(`transcriptions/${id}/speakers`), {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRFToken": csrf, "Content-Type": "application/json" },
          body: JSON.stringify({ names: { [s.label]: name.value } }),
        });
        const body = await r.json();
        if (!r.ok) {
          message.textContent = body.error;
          return;
        }
        s.name = name.value.trim();
        renderSegments(data);
        renderSpeakerFilters(data);
        message.textContent = `Saved: ${s.label} → ${s.name || s.label}`;
      };
      name.addEventListener("change", save);
      name.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          save();
        }
      });
      chip.append(name, el("small", {}, `${s.minutes} min`));
      box.append(chip);
    });
  }

  function renderSegments(data) {
    const list = $("#audio-segments");
    list.replaceChildren();
    const idx = Object.fromEntries(
      data.speakers.map((s) => [s.label, s.index]),
    );
    segRows = data.segments.map((seg, sentenceIndex) => {
      const index = idx[seg.label];
      const speakerClass = index == null ? "spk-unknown" : `spk-${index % 8}`;
      const row = el("div", {
        class: `audio-seg ${speakerClass}${seg.low ? " is-low" : ""}`,
      });
      const time = el(
        "button",
        { type: "button", class: "audio-time", title: "Play from here" },
        clock(seg.start),
      );
      time.addEventListener("click", () => {
        player.currentTime = seg.start;
        player.play();
      });
      const who = el("span", { class: "audio-who" }, nameOf(data, seg.label));
      if (seg.p !== null && seg.p !== undefined)
        who.title = `p = ${seg.p.toFixed(2)}`;
      const sentence = el("span", { class: "audio-sentence" });
      const words = el("span", {}, seg.corrected_text ?? seg.text);
      const edit = el(
        "button",
        {
          type: "button",
          class: "audio-edit",
          "aria-label": `Edit transcript at ${clock(seg.start)}`,
        },
        "Edit",
      );
      edit.addEventListener("click", () => {
        editSentence(
          url(
            `transcriptions/${encodeURIComponent(data.id)}/corrections/${sentenceIndex}`,
          ),
          (corrected) => {
            seg.corrected_text = corrected;
            words.textContent = corrected;
          },
        );
      });
      sentence.append(words, edit);
      row.append(time, who, sentence);
      list.append(row);
      return { row, seg, speakerClass, speakerName: who.textContent };
    });
  }

  player.addEventListener("timeupdate", () => {
    const t = player.currentTime;
    segRows.forEach(({ row, seg }) =>
      row.classList.toggle("is-active", t >= seg.start && t < seg.end),
    );
  });
})();
