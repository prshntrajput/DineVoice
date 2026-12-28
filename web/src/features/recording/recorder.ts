/** Records the microphone. It knows nothing about React or our API. */

export const MAX_SECONDS = 120;
export const BOWLS = 5;

// Chrome makes WebM. iPhones make MP4. The browser takes the first one that it can record.
const FILE_TYPES = ["audio/webm;codecs=opus", "audio/mp4"];
// Good enough for speech. Two minutes are about 1 MB, and the API accepts 5.
const BITS_PER_SECOND = 64_000;

export type Recording = {
  /** Made here and not by the server. So a second try is known as the same recording. */
  id: string;
  audio: Blob;
  seconds: number;
};

export type Recorder = {
  startedAt: number;
  stop: () => void;
  /** Stops and throws everything away. */
  cancel: () => void;
  /** How loud each part of the voice is now, from low to high. Each one is between 0 and 1. */
  loudness: () => number[];
};

/** Asks for the microphone and starts. "onEnd" gets the recording, however it was stopped. */
export async function startRecorder(onEnd: (recording: Recording) => void): Promise<Recorder> {
  // Safari allows sound work only if it starts in the same moment as the tap.
  const sound = new AudioContext();
  let microphone: MediaStream;
  try {
    microphone = await navigator.mediaDevices.getUserMedia({
      audio: { noiseSuppression: true, echoCancellation: true, autoGainControl: true },
    });
  } catch (error) {
    void sound.close();
    throw error;
  }

  const meter = sound.createAnalyser();
  meter.fftSize = 256;
  sound.createMediaStreamSource(microphone).connect(meter);

  const recorder = new MediaRecorder(microphone, {
    mimeType: FILE_TYPES.find((type) => MediaRecorder.isTypeSupported(type)),
    audioBitsPerSecond: BITS_PER_SECOND,
  });
  const id = crypto.randomUUID();
  const parts: Blob[] = [];
  const startedAt = performance.now();
  let cancelled = false;

  recorder.ondataavailable = (event) => parts.push(event.data);
  recorder.onstop = () => {
    clearTimeout(timeUp);
    // Without this, the red microphone sign of the browser stays on.
    microphone.getTracks().forEach((track) => track.stop());
    void sound.close();
    if (!cancelled) {
      const audio = new Blob(parts, { type: recorder.mimeType });
      onEnd({ id, audio, seconds: (performance.now() - startedAt) / 1000 });
    }
  };

  const stop = () => {
    if (recorder.state !== "inactive") recorder.stop();
  };
  const timeUp = setTimeout(stop, MAX_SECONDS * 1000);
  recorder.start();

  return {
    startedAt,
    stop,
    cancel: () => {
      cancelled = true;
      stop();
    },
    loudness: () => readLoudness(meter),
  };
}

function readLoudness(meter: AnalyserNode): number[] {
  const bars = new Uint8Array(meter.frequencyBinCount);
  meter.getByteFrequencyData(bars);
  // Speech lives in the lower part, up to about 6 kHz. Each bowl shows one piece of it.
  const width = Math.floor((bars.length * 0.25) / BOWLS);
  return Array.from({ length: BOWLS }, (_, bowl) => {
    const piece = bars.slice(bowl * width, (bowl + 1) * width);
    return piece.reduce((sum, bar) => sum + bar, 0) / piece.length / 255;
  });
}
