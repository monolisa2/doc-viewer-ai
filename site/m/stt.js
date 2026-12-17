// 모아 모바일 받아쓰기 일꾼: 녹음(16kHz 소리)을 전화기 안에서 Whisper 로 글로 바꾼다. 소리는 밖으로 나가지 않는다.
// 처음 한 번 모델을 내려받아 브라우저에 넣어 두고, 다음부터는 인터넷 없이도 된다.
import { pipeline, env } from "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2";

env.allowLocalModels = false;
const MODELS = { small: "onnx-community/whisper-small", base: "onnx-community/whisper-base" };
const CHUNK = 28 * 16000;      // 28초씩 나눠 받아쓴다(진행률과 시각 표시용)
let asr = null, loaded = "";

const say = (m) => self.postMessage(m);
const clock = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

async function load(size) {
  if (asr && loaded === size) return asr;
  const files = {};
  asr = await pipeline("automatic-speech-recognition", MODELS[size] || MODELS.small, {
    dtype: { encoder_model: "q8", decoder_model_merged: "q8" },
    device: "wasm",
    progress_callback: (p) => {
      if (p.status === "progress" && p.total) {
        files[p.file] = [p.loaded, p.total];
        const v = Object.values(files), got = v.reduce((a, x) => a + x[0], 0), all = v.reduce((a, x) => a + x[1], 0);
        say({ type: "download", loaded: got, total: all });
      }
    },
  });
  loaded = size;
  return asr;
}

self.onmessage = async (e) => {
  const { audio, size } = e.data;
  try {
    say({ type: "status", text: "받아쓰기 준비 중" });
    const run = await load(size);
    const n = Math.max(1, Math.ceil(audio.length / CHUNK));
    const lines = [];
    for (let i = 0; i < n; i++) {
      say({ type: "progress", done: i, total: n });
      const part = audio.subarray(i * CHUNK, Math.min(audio.length, (i + 1) * CHUNK));
      if (part.length < 8000) continue;
      // 거의 조용한 부분은 건너뛴다(Whisper 가 없는 말을 지어내는 것을 막는다)
      let sum = 0; for (let j = 0; j < part.length; j += 4) sum += part[j] * part[j];
      if (Math.sqrt(sum / (part.length / 4)) < 0.004) continue;
      const out = await run(part, { language: "korean", task: "transcribe" });
      const t = String(out?.text || "").trim();
      if (t) { lines.push(`[${clock((i * CHUNK) / 16000)}] ${t}`); say({ type: "partial", text: lines.join("\n") }); }
    }
    say({ type: "done", text: lines.join("\n") });
  } catch (err) {
    say({ type: "error", text: String(err?.message || err) });
  }
};
