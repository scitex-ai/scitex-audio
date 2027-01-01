function mountWaveform(player) {
  const waveform = player.querySelector("[data-waveform]");
  if (!waveform) return;

  const audio = player.querySelector("[data-full-audio]");
  const duration = Number(waveform.dataset.duration);
  if (!(duration > 0)) return;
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
    const time = audio.currentTime;
    const x = Math.min(1, time / duration) * waveform.viewBox.baseVal.width;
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
    stopAt = end;
    audio.currentTime = Math.max(0, Math.min(seconds, duration - 0.001));
    update();
  }

  function startPlayback() {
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
  waveform.setAttribute("tabindex", "0");
  waveform.setAttribute("aria-valuemin", "0");
  waveform.setAttribute("aria-valuemax", String(duration));
  waveform.addEventListener("click", (event) => {
    const bounds = waveform.getBoundingClientRect();
    seek(((event.clientX - bounds.left) / bounds.width) * duration);
    startPlayback();
  });
  waveform.addEventListener("keydown", (event) => {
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
  });

  for (const segment of segments) {
    segment.button.hidden = false;
    segment.button.addEventListener("click", () => {
      seek(segment.start, segment.end);
      startPlayback();
    });
  }
  play.hidden = false;
  update();
}

for (const player of document.querySelectorAll(
  "[data-scitex-waveform-player]",
)) {
  mountWaveform(player);
}
