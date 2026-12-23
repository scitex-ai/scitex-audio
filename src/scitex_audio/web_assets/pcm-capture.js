class PcmCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.samples = new Int16Array(sampleRate * 8);
    this.offset = 0;
    this.port.onmessage = () => {
      this.flush();
      this.port.postMessage({ stopped: true });
    };
  }

  flush() {
    if (!this.offset) return;
    const samples = this.samples.slice(0, this.offset);
    this.offset = 0;
    this.port.postMessage({ samples }, [samples.buffer]);
  }

  process([input]) {
    for (const value of input?.[0] ?? []) {
      const clipped = Math.max(-1, Math.min(1, value));
      this.samples[this.offset++] = Math.round(clipped * (clipped < 0 ? 32768 : 32767));
      if (this.offset === this.samples.length) this.flush();
    }
    return true;
  }
}

registerProcessor("scitex-pcm-capture", PcmCapture);
