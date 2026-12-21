/** A short beep and a buzz, where the device has them. Silence is fine: the result is also written on screen. */
export function feedback(ok: boolean): void {
  navigator.vibrate?.(ok ? 40 : [80, 60, 80]);
  if (!('AudioContext' in window)) return;
  const audio = new AudioContext();
  const tone = audio.createOscillator();
  const volume = audio.createGain();
  tone.frequency.value = ok ? 1200 : 300;
  volume.gain.value = 0.08;
  tone.connect(volume).connect(audio.destination);
  tone.start();
  tone.stop(audio.currentTime + (ok ? 0.08 : 0.25));
  tone.onended = () => void audio.close();
}
