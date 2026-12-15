// Sons du questionnaire de la liste d'attente : l'intro (souffle qui monte, coup sourd quand le prénom claque, tics du
// compteur, « ding » final), un « pop » au choix d'une réponse (un seul son : pas de glissement en plus), un glissement
// quand on passe à la question suivante avec le bouton, un carillon quand le ticket arrive. Synthétisés avec Web Audio (aucun fichier à charger), discrets,
// et seulement après un geste de la personne (règle des navigateurs). Coupables depuis l'en-tête (réglage gardé
// sur cet appareil). Les mêmes fonctions rendent une piste hors ligne (renderTimeline) : la vidéo de démonstration
// a ainsi exactement les sons de la page.

export type Sfx = 'pop' | 'swoosh' | 'back' | 'chime' | 'rise' | 'thump' | 'tick' | 'ding'
const KEY = 'cm.waitlist.sound'

let ctx: AudioContext | null = null
export function soundOn(): boolean {
  try { return localStorage.getItem(KEY) !== 'off' } catch { return true }
}
export function setSoundOn(on: boolean) {
  try { localStorage.setItem(KEY, on ? 'on' : 'off') } catch { /* stockage indisponible : réglage de la session */ }
}

function noiseBuffer(c: BaseAudioContext, seconds: number): AudioBuffer {
  const buf = c.createBuffer(1, Math.ceil(c.sampleRate * seconds), c.sampleRate)
  const d = buf.getChannelData(0)
  let seed = 12345
  for (let i = 0; i < d.length; i++) { seed = (seed * 1103515245 + 12345) & 0x7fffffff; d[i] = (seed / 0x3fffffff) - 1 }
  return buf
}

/** Joue un son dans `c` à l'instant `t` (secondes du contexte). */
export function voice(c: BaseAudioContext, kind: Sfx, t: number, out: AudioNode = c.destination) {
  if (kind === 'pop') {
    // Petite goutte : sinus qui descend vite, attaque nette.
    const o = c.createOscillator(); const g = c.createGain()
    o.type = 'sine'; o.frequency.setValueAtTime(1150, t); o.frequency.exponentialRampToValueAtTime(420, t + 0.09)
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.22, t + 0.006); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.13)
    o.connect(g).connect(out); o.start(t); o.stop(t + 0.15)
    return
  }
  if (kind === 'swoosh' || kind === 'back') {
    // Souffle filtré qui balaie l'aigu (vers l'avant) ou le grave (retour).
    const s = c.createBufferSource(); s.buffer = noiseBuffer(c, 0.32)
    const f = c.createBiquadFilter(); f.type = 'bandpass'; f.Q.value = 1.6
    const [a, b] = kind === 'swoosh' ? [500, 3800] : [3200, 450]
    f.frequency.setValueAtTime(a, t); f.frequency.exponentialRampToValueAtTime(b, t + 0.26)
    const g = c.createGain()
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.11, t + 0.08); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.3)
    s.connect(f).connect(g).connect(out); s.start(t); s.stop(t + 0.32)
    return
  }
  if (kind === 'rise') {
    // Souffle qui monte doucement sous les lettres de l'intro.
    const s = c.createBufferSource(); s.buffer = noiseBuffer(c, 1.1)
    const f = c.createBiquadFilter(); f.type = 'bandpass'; f.Q.value = 2.2
    f.frequency.setValueAtTime(300, t); f.frequency.exponentialRampToValueAtTime(2600, t + 0.9)
    const g = c.createGain()
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.09, t + 0.75); g.gain.exponentialRampToValueAtTime(0.0001, t + 1.05)
    s.connect(f).connect(g).connect(out); s.start(t); s.stop(t + 1.1)
    return
  }
  if (kind === 'thump') {
    // Coup sourd et un scintillement : le prénom qui claque.
    const o = c.createOscillator(); const g = c.createGain()
    o.type = 'sine'; o.frequency.setValueAtTime(140, t); o.frequency.exponentialRampToValueAtTime(48, t + 0.25)
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.45, t + 0.008); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.4)
    o.connect(g).connect(out); o.start(t); o.stop(t + 0.42)
    ;[2637, 3136, 3951].forEach((hz, i) => {
      const at = t + 0.03 + i * 0.045; const p = c.createOscillator(); const pg = c.createGain()
      p.type = 'sine'; p.frequency.setValueAtTime(hz, at)
      pg.gain.setValueAtTime(0.0001, at); pg.gain.exponentialRampToValueAtTime(0.035, at + 0.005); pg.gain.exponentialRampToValueAtTime(0.0001, at + 0.35)
      p.connect(pg).connect(out); p.start(at); p.stop(at + 0.37)
    })
    return
  }
  if (kind === 'tick') {
    // Tic très court du compteur.
    const o = c.createOscillator(); const g = c.createGain()
    o.type = 'triangle'; o.frequency.setValueAtTime(1900, t)
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.05, t + 0.002); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.035)
    o.connect(g).connect(out); o.start(t); o.stop(t + 0.04)
    return
  }
  if (kind === 'ding') {
    // « Ding » clair à la fin du compteur (avec les étincelles).
    for (const [hz, vol] of [[1760, 0.12], [3520, 0.035], [2637, 0.04]] as const) {
      const o = c.createOscillator(); const g = c.createGain()
      o.type = 'sine'; o.frequency.setValueAtTime(hz, t)
      g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(vol, t + 0.006); g.gain.exponentialRampToValueAtTime(0.0001, t + 1.1)
      o.connect(g).connect(out); o.start(t); o.stop(t + 1.15)
    }
    return
  }
  // Carillon : trois notes montantes (do, mi, sol, puis do aigu), un peu de brillance.
  ;[1046.5, 1318.5, 1568, 2093].forEach((hz, i) => {
    const at = t + i * 0.085
    for (const [mult, vol] of [[1, 0.13], [2, 0.03]] as const) {
      const o = c.createOscillator(); const g = c.createGain()
      o.type = 'sine'; o.frequency.setValueAtTime(hz * mult, at)
      g.gain.setValueAtTime(0.0001, at); g.gain.exponentialRampToValueAtTime(vol, at + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, at + 0.9)
      o.connect(g).connect(out); o.start(at); o.stop(at + 0.95)
    }
  })
}

/** À appeler sur un geste (clic, toucher) : prépare le son pour la suite (Safari ne le permet qu'ainsi). */
export function primeAudio() {
  try {
    if (!soundOn()) return
    const AC = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (!AC) return
    ctx ||= new AC()
    if (ctx.state === 'suspended') void ctx.resume()
  } catch { /* rien */ }
}

/** Joue un son maintenant (si le son n'est pas coupé). Ne lève jamais : si le navigateur bloque encore le son
 *  (aucun geste sur la page), il ne se passe rien. */
export function play(kind: Sfx) {
  try {
    const w = window as unknown as { __wzSfx?: [Sfx, number][] }
    if (w.__wzSfx) w.__wzSfx.push([kind, Date.now()])           // vidéo de démonstration : instants des sons
    if (!soundOn()) return
    const AC = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (!AC) return
    ctx ||= new AC()
    if (ctx.state === 'suspended') void ctx.resume()
    voice(ctx, kind, ctx.currentTime + 0.005)
  } catch { /* pas de son : rien de grave */ }
}

/** Piste hors ligne (vidéo de démonstration) : les sons aux instants donnés (secondes), en WAV mono 44,1 kHz. */
export async function renderTimeline(events: [Sfx, number][], seconds: number): Promise<Uint8Array> {
  const rate = 44100
  const c = new OfflineAudioContext(1, Math.ceil(rate * seconds), rate)
  for (const [k, at] of events) voice(c, k, Math.max(0, at))
  const buf = await c.startRendering()
  const d = buf.getChannelData(0)
  const out = new DataView(new ArrayBuffer(44 + d.length * 2))
  const w = (o: number, s: string) => { for (let i = 0; i < s.length; i++) out.setUint8(o + i, s.charCodeAt(i)) }
  w(0, 'RIFF'); out.setUint32(4, 36 + d.length * 2, true); w(8, 'WAVE'); w(12, 'fmt ')
  out.setUint32(16, 16, true); out.setUint16(20, 1, true); out.setUint16(22, 1, true); out.setUint32(24, rate, true)
  out.setUint32(28, rate * 2, true); out.setUint16(32, 2, true); out.setUint16(34, 16, true); w(36, 'data'); out.setUint32(40, d.length * 2, true)
  for (let i = 0; i < d.length; i++) out.setInt16(44 + i * 2, Math.max(-1, Math.min(1, d[i])) * 0x7fff, true)
  return new Uint8Array(out.buffer)
}
