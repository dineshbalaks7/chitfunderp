/**
 * AudioWorkletProcessor with anti-aliasing box-average downsampling
 * from mic sample rate (typically 48 kHz) to 16 kHz mono PCM16 (pcm_s16le),
 * sending ~100 ms (1600 sample) frames to the backend for Sarvam AI saaras:v4.
 */
class Pcm16Processor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetSampleRate = 16000;
    this.chunkSize = 1600; // 100ms at 16kHz
    this.buffer = new Int16Array(this.chunkSize);
    this.bufferIndex = 0;
    this.accum = 0;
    this.accumCount = 0;
    this.phase = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }

    const channel = input[0];
    const ratio = sampleRate / this.targetSampleRate;

    if (ratio <= 1.001) {
      for (let i = 0; i < channel.length; i++) {
        this._pushSample(channel[i]);
      }
      return true;
    }

    // Box-average anti-aliasing filter removes high-frequency noise folding into speech band
    for (let i = 0; i < channel.length; i++) {
      this.accum += channel[i];
      this.accumCount += 1;
      this.phase += 1;
      if (this.phase >= ratio) {
        this._pushSample(this.accum / this.accumCount);
        this.accum = 0;
        this.accumCount = 0;
        this.phase -= ratio;
      }
    }

    return true;
  }

  _pushSample(floatSample) {
    const clamped = Math.max(-1, Math.min(1, floatSample));
    this.buffer[this.bufferIndex++] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;

    if (this.bufferIndex >= this.chunkSize) {
      const out = new Int16Array(this.buffer);
      let sumSq = 0;
      for (let i = 0; i < out.length; i++) {
        const n = out[i] / 32768;
        sumSq += n * n;
      }
      const rms = Math.sqrt(sumSq / out.length);
      this.port.postMessage({ pcm: out.buffer, rms }, [out.buffer]);
      this.bufferIndex = 0;
    }
  }
}

registerProcessor('pcm16-processor', Pcm16Processor);
