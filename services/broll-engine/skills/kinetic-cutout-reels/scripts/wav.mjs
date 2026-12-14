// запись WAV (float → 16-bit PCM)
import fs from "node:fs";
export const writeWav = (file, channels, sampleRate, floatChannels) => {
  const n = floatChannels[0].length;
  const buf = Buffer.alloc(44 + n * channels * 2);
  buf.write("RIFF", 0); buf.writeUInt32LE(36 + n * channels * 2, 4); buf.write("WAVE", 8);
  buf.write("fmt ", 12); buf.writeUInt32LE(16, 16); buf.writeUInt16LE(1, 20); buf.writeUInt16LE(channels, 22);
  buf.writeUInt32LE(sampleRate, 24); buf.writeUInt32LE(sampleRate * channels * 2, 28); buf.writeUInt16LE(channels * 2, 32); buf.writeUInt16LE(16, 34);
  buf.write("data", 36); buf.writeUInt32LE(n * channels * 2, 40);
  let o = 44;
  for (let i = 0; i < n; i++) for (let c = 0; c < channels; c++) { const v = Math.max(-1, Math.min(1, floatChannels[c][i])); buf.writeInt16LE(Math.round(v * 32767), o); o += 2; }
  fs.writeFileSync(file, buf);
};
