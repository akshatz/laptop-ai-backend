// The chime for an answer that arrives while you're looking elsewhere, made with Web Audio (no
// sound file). Browsers only play sound after a click or key press on the page, so `prepareSound`
// runs when a question is sent.
let context: AudioContext | null = null;

export function prepareSound() {
  try {
    context ??= new AudioContext();
    if (context.state === 'suspended') context.resume();
  } catch { /* no audio: the sidebar dot still shows */ }
}

// Two short notes: rising for an answer, falling and lower when there is none.
export function chime(ok: boolean) {
  if (!context || context.state !== 'running') return;
  const notes = ok ? [660, 880] : [330, 247];
  notes.forEach((frequency, i) => {
    const start = context!.currentTime + i * 0.16;
    const tone = context!.createOscillator();
    const volume = context!.createGain();
    tone.frequency.value = frequency;
    volume.gain.setValueAtTime(0.12, start);
    volume.gain.exponentialRampToValueAtTime(0.001, start + 0.15);
    tone.connect(volume).connect(context!.destination);
    tone.start(start);
    tone.stop(start + 0.16);
  });
}
