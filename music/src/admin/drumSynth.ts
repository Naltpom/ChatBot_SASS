// Écoute d'une grille dans l'administration (batterie ou instrument à hauteur), sons synthétisés (aucun échantillon à charger).
export interface Grid { bpm: number; steps_per_beat: number; notes: number[][]; instrument?: string }

type Voice = { kind: 'tone'; from: number; to: number; decay: number } | { kind: 'noise'; hp: number; decay: number; body?: number }

// Mêmes pistes que l'app : pédale, charley, crash, caisse claire, tom 1, tom 2, tom basse, ride, grosse caisse.
const VOICES: Voice[] = [
  { kind: 'noise', hp: 7000, decay: 0.04 },
  { kind: 'noise', hp: 7000, decay: 0.06 },
  { kind: 'noise', hp: 4000, decay: 0.9 },
  { kind: 'noise', hp: 1200, decay: 0.16, body: 190 },
  { kind: 'tone', from: 260, to: 190, decay: 0.28 },
  { kind: 'tone', from: 200, to: 145, decay: 0.3 },
  { kind: 'tone', from: 140, to: 95, decay: 0.36 },
  { kind: 'noise', hp: 6000, decay: 0.35 },
  { kind: 'tone', from: 150, to: 45, decay: 0.32 },
]

export function playGrid(grid: Grid, onEnd: () => void): () => void {
  const ctx = new AudioContext()
  const noise = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate)
  const data = noise.getChannelData(0)
  for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1
  const step = 60 / grid.bpm / grid.steps_per_beat
  const t0 = ctx.currentTime + 0.1
  let end = t0

  const env = (at: number, level: number, decay: number) => {
    const g = ctx.createGain()
    g.gain.setValueAtTime(level, at)
    g.gain.exponentialRampToValueAtTime(0.001, at + decay)
    g.connect(ctx.destination)
    return g
  }
  const tone = (at: number, from: number, to: number, decay: number, level: number) => {
    const o = ctx.createOscillator()
    o.frequency.setValueAtTime(from, at)
    o.frequency.exponentialRampToValueAtTime(to, at + decay * 0.5)
    o.connect(env(at, level, decay))
    o.start(at)
    o.stop(at + decay)
  }

  const pitched = !!grid.instrument && grid.instrument !== 'batterie'
  for (const [s, lane, vel] of grid.notes) {
    if (pitched) {
      // Piano, guitare, violon : la case porte la note MIDI, jouée en son pur et court.
      const at = t0 + s * step
      const o = ctx.createOscillator()
      o.type = 'triangle'
      o.frequency.value = 440 * Math.pow(2, (lane - 69) / 12)
      o.connect(env(at, 0.1 + (vel / 127) * 0.3, 0.6))
      o.start(at)
      o.stop(at + 0.6)
      end = Math.max(end, at + 0.6)
      continue
    }
    const v = VOICES[lane]
    if (!v) continue
    const at = t0 + s * step
    const level = 0.15 + (vel / 127) * 0.6
    if (v.kind === 'tone') tone(at, v.from, v.to, v.decay, level)
    else {
      const src = ctx.createBufferSource()
      src.buffer = noise
      const f = ctx.createBiquadFilter()
      f.type = 'highpass'
      f.frequency.value = v.hp
      src.connect(f)
      f.connect(env(at, level * 0.7, v.decay))
      src.start(at)
      src.stop(at + v.decay)
      if (v.body) tone(at, v.body, v.body * 0.8, 0.1, level * 0.6)
    }
    end = Math.max(end, at + v.decay)
  }

  const timer = setTimeout(() => { void ctx.close(); onEnd() }, (end - ctx.currentTime + 0.2) * 1000)
  return () => { clearTimeout(timer); void ctx.close() }
}
