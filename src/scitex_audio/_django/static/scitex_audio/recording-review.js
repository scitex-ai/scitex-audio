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
