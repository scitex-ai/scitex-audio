function mountWaveform(player) {
  const waveform = player.querySelector("[data-waveform]");
  if (!waveform) return;

  const audio = player.querySelector("[data-full-audio]");
  const configuredDuration = Number(waveform.dataset.duration);
  const hasDuration = (value) => Number.isFinite(value) && value > 0;
  let duration = 0;
  let probed = false;
  let restoreTime = null;
  const playhead = waveform.querySelector("[data-playhead]");
  const play = player.querySelector("[data-play-waveform]");
  const position = player.querySelector("[data-position]");
  const error = player.querySelector("[data-playback-error]");
  const segments = Array.from(
    player.querySelectorAll("[data-segment-play]"),
    (button) => ({
      button,
      row: button.closest("li"),
      start: Number(button.dataset.start),
      end: Number(button.dataset.end),
    }),
  );
  let stopAt = null;

  function stamp(seconds) {
    const whole = Math.floor(seconds);
    return [Math.floor(whole / 60), whole % 60]
      .map((n) => String(n).padStart(2, "0"))
      .join(":");
  }

  function update() {
    if (restoreTime !== null) return;
    const time = audio.currentTime;
    const fraction = duration ? Math.min(1, time / duration) : 0;
    const x = fraction * waveform.viewBox.baseVal.width;
    playhead.setAttribute("x1", String(x));
    playhead.setAttribute("x2", String(x));
    position.textContent = stamp(time);
    waveform.setAttribute("aria-valuenow", time.toFixed(2));
    waveform.setAttribute("aria-valuetext", stamp(time));
    play.textContent = audio.paused
      ? player.dataset.playLabel || "Play"
      : player.dataset.pauseLabel || "Pause";
    for (const segment of segments) {
      segment.row.classList.toggle(
        player.dataset.activeSegmentClass || "scitex-audio-segment-active",
        time >= segment.start && time < segment.end,
      );
    }
    if (stopAt !== null && time >= stopAt) {
      stopAt = null;
      audio.pause();
    }
  }

  function seek(seconds, end = null) {
    restoreTime = null;
    stopAt = end;
    audio.currentTime = Math.max(
      0,
      duration ? Math.min(seconds, duration - 0.001) : seconds,
    );
    update();
  }

  function updateDuration() {
    const candidate = hasDuration(configuredDuration)
      ? configuredDuration
      : audio.duration;
    if (hasDuration(candidate)) {
      duration = candidate;
      if (restoreTime !== null) {
        const previousTime = restoreTime;
        restoreTime = null;
        audio.currentTime = Math.min(previousTime, duration);
      }
      waveform.setAttribute("aria-valuemax", String(duration));
      waveform.removeAttribute("aria-disabled");
      waveform.setAttribute("tabindex", "0");
    } else if (
      audio.duration === Infinity &&
      audio.readyState >= 1 &&
      audio.paused &&
      !probed
    ) {
      // MediaRecorder WebM may omit the duration. Chromium discovers it at EOF.
      probed = true;
      restoreTime = audio.currentTime;
      try {
        audio.currentTime = 1e10;
      } catch {
        restoreTime = null;
      }
    }
    update();
  }

  function startPlayback() {
    if (restoreTime !== null) seek(restoreTime);
    error.hidden = true;
    audio.play().catch(() => {
      error.hidden = false;
    });
  }

  function toggle() {
    if (audio.paused) startPlayback();
    else audio.pause();
  }

  waveform.setAttribute("role", "slider");
  waveform.setAttribute("tabindex", "-1");
  waveform.setAttribute("aria-valuemin", "0");
  waveform.setAttribute("aria-disabled", "true");
  waveform.addEventListener("click", (event) => {
    if (!duration) return;
    const bounds = waveform.getBoundingClientRect();
    seek(((event.clientX - bounds.left) / bounds.width) * duration);
    startPlayback();
  });
  waveform.addEventListener("keydown", (event) => {
    if (!duration) return;
    const times = {
      ArrowLeft: audio.currentTime - 1,
      ArrowRight: audio.currentTime + 1,
      Home: 0,
      End: duration,
    };
    if (Object.hasOwn(times, event.key)) seek(times[event.key]);
    else if (event.key === " " || event.key === "Enter") toggle();
    else return;
    event.preventDefault();
  });
  play.addEventListener("click", toggle);
  for (const name of ["timeupdate", "play", "pause", "ended", "seeked"]) {
    audio.addEventListener(name, update);
  }
  audio.addEventListener(
    "error",
    (event) => {
      // A failed <source> emits its own error while the browser tries later sources.
      const sources = audio.querySelectorAll(":scope > source");
      if (
        event.target === audio ||
        event.target === sources[sources.length - 1]
      ) {
        error.hidden = false;
      }
    },
    true,
  );
  audio.addEventListener("loadedmetadata", () => {
    error.hidden = true;
    updateDuration();
  });
  audio.addEventListener("durationchange", updateDuration);
  audio.addEventListener("emptied", () => {
    restoreTime = null;
    probed = false;
    duration = 0;
    waveform.setAttribute("aria-disabled", "true");
    waveform.setAttribute("tabindex", "-1");
    waveform.removeAttribute("aria-valuemax");
    updateDuration();
  });

  for (const segment of segments) {
    segment.button.hidden = false;
    segment.button.addEventListener("click", () => {
      seek(segment.start, segment.end);
      startPlayback();
    });
  }
  play.hidden = false;
  updateDuration();
}

for (const player of document.querySelectorAll(
  "[data-scitex-waveform-player]",
)) {
  mountWaveform(player);
}
