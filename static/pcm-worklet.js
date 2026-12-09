// Downsamples mic audio to 16 kHz mono Int16 and posts ~0.2 s chunks to the main thread.
class PCMProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.pos = 0;
    this.out = [];
  }
  process(inputs) {
    const ch = inputs[0][0];
    if (!ch) return true;
    let i = this.pos;
    for (; i < ch.length; i += this.ratio) {
      const i0 = Math.floor(i), i1 = Math.min(i0 + 1, ch.length - 1), f = i - i0;
      this.out.push(ch[i0] * (1 - f) + ch[i1] * f);
    }
    this.pos = i - ch.length;
    if (this.out.length >= 3200) {
      const pcm = new Int16Array(this.out.length);
      for (let k = 0; k < pcm.length; k++) {
        const s = Math.max(-1, Math.min(1, this.out[k]));
        pcm[k] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }
      this.port.postMessage(pcm.buffer, [pcm.buffer]);
      this.out = [];
    }
    return true;
  }
}
registerProcessor("pcm-processor", PCMProcessor);
