// Outillage des tests de la page de l'aperçu (page.test.ts, page-plan.test.ts) : la page exécutée sur un faux canvas, et
// la comparaison de ses appels de dessin au plan attendu (0,5 px près). Ce module passe par tsc, qui n'a pas les types de
// Node : l'exécution du script (node:vm) et les assertions restent dans les tests.
import type { Clip, Composition, FramePlan, Layer } from '../../../../core/apps/clip/jobs/clip.ts'
import { borderShape, type Frame, type Rect } from '../../../../core/apps/clip/editor/clip-compose.ts'
import { PREVIEW_HTML } from './page.ts'

export const W = 360, H = 640
export const PX = 0.5

const scriptTag = /<script>([\s\S]*)<\/script>/.exec(PREVIEW_HTML)
if (!scriptTag) throw new Error('script de la page introuvable')
const script = scriptTag[1]

export type Call = { op: string; args: number[]; state: Record<string, unknown> }
type Run = (code: string, sandbox: Record<string, unknown>) => unknown

/** Ouvre la page avec `run` (vm.runInNewContext) : contexte isolé, faux canvas qui enregistre les appels, fausse vidéo,
 *  horloge à la main. */
export const pageOpener = (run: Run) => (o: { vw?: number; vh?: number; innerWidth?: number; innerHeight?: number } = {}) => {
  const calls: Call[] = []
  const state: Record<string, unknown> = { filter: 'none', globalAlpha: 1, fillStyle: '#000', strokeStyle: '#000', lineWidth: 1 }
  const stack: Record<string, unknown>[] = []
  const rec = (op: string) => (...args: unknown[]) => { calls.push({ op, args: args.filter(a => typeof a === 'number') as number[], state: { ...state } }) }
  const ctx: Record<string, unknown> = {
    save: () => { stack.push({ ...state }) },
    restore: () => { Object.assign(state, stack.pop()) },
    beginPath: rec('beginPath'), moveTo: rec('moveTo'), lineTo: rec('lineTo'), closePath: rec('closePath'), rect: rec('rect'),
    ellipse: rec('ellipse'), roundRect: rec('roundRect'), arcTo: rec('arcTo'), clip: rec('clip'), stroke: rec('stroke'),
    fillRect: rec('fillRect'), drawImage: rec('drawImage'),
  }
  for (const k of Object.keys(state)) Object.defineProperty(ctx, k, { get: () => state[k], set: v => { state[k] = v } })
  const canvas = { width: W, height: H, getContext: () => ctx }
  const listeners: Record<string, (() => void)[]> = {}
  const video = {
    readyState: 4, videoWidth: o.vw ?? 1920, videoHeight: o.vh ?? 1080, currentTime: 0, duration: 120, paused: true, ended: false,
    error: null as { code: number } | null, src: '', loads: 0, muted: false,
    addEventListener: (type: string, fn: () => void) => { (listeners[type] ||= []).push(fn) },
    play() { this.paused = false; return Promise.resolve() },
    pause() { this.paused = true },
    load() { this.loads++ },
  }
  const sent: Record<string, unknown>[] = []
  let frame: (() => void) | null = null
  const clock = { now: 0 }
  const sandbox: Record<string, unknown> = {
    document: { getElementById: (id: string) => (id === 'c' ? canvas : video) },
    requestAnimationFrame: (fn: () => void) => { frame = fn; return 1 },
    performance: { now: () => clock.now },
    ReactNativeWebView: { postMessage: (s: string) => sent.push(JSON.parse(s)) },
    innerWidth: o.innerWidth ?? W, innerHeight: o.innerHeight ?? H,
    addEventListener: () => {},
  }
  sandbox.window = sandbox
  run(script, sandbox)
  const win = sandbox as {
    __cm(m: unknown): void
    __frame(clip: Clip, plan: FramePlan | null, abs: number, vw: number, vh: number, W: number, H: number): Frame
    __spans(clip: Clip): [number, number][]
  }
  return {
    calls, video, canvas, sent, clock,
    send: (m: unknown) => win.__cm(JSON.parse(JSON.stringify(m))),
    frameOf: (clip: Clip, abs: number, vw: number, vh: number, plan: FramePlan | null = null) =>
      JSON.parse(JSON.stringify(win.__frame(JSON.parse(JSON.stringify(clip)), plan && JSON.parse(JSON.stringify(plan)), abs, vw, vh, W, H))) as Frame,
    spansOf: (clip: Clip) => JSON.parse(JSON.stringify(win.__spans(JSON.parse(JSON.stringify(clip))))) as [number, number][],
    fire: (type: string) => (listeners[type] || []).forEach(fn => fn()),
    step(ms = 16) { clock.now += ms; const f = frame; frame = null; f?.() },
  }
}

/** Compare deux valeurs, nombres à `tol` près ; rend la liste des écarts. */
export function diff(a: unknown, b: unknown, tol: number, path = ''): string[] {
  if (typeof a === 'number' && typeof b === 'number') return Math.abs(a - b) <= tol ? [] : [`${path} : ${a} ≠ ${b}`]
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return [`${path} : longueur ${a.length} ≠ ${b.length}`]
    return a.flatMap((x, i) => diff(x, b[i], tol, `${path}[${i}]`))
  }
  if (a && b && typeof a === 'object' && typeof b === 'object') {
    const keys = new Set([...Object.keys(a), ...Object.keys(b)])
    return [...keys].flatMap(k => diff((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k], tol, `${path}.${k}`))
  }
  return a === b ? [] : [`${path} : ${JSON.stringify(a)} ≠ ${JSON.stringify(b)}`]
}

const filterOf = (blur: number, brightness: number) =>
  [blur > 0 ? `blur(${blur}px)` : '', brightness !== 1 ? `brightness(${brightness})` : ''].filter(Boolean).join(' ') || 'none'

function shapeOps(shape: string, path: [number, number][] | null, r: Rect, radius: number): Omit<Call, 'state'>[] {
  const [x, y, w, h] = r
  if (shape === 'free' && path) {
    return [...path.map(([px, py], i) => ({ op: i ? 'lineTo' : 'moveTo', args: [x + px * w, y + py * h] })), { op: 'closePath', args: [] }]
  }
  if (shape === 'circle' || shape === 'free') return [{ op: 'ellipse', args: [x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2] }]
  if (shape === 'round') return [{ op: 'roundRect', args: [x, y, w, h, radius] }]
  return [{ op: 'rect', args: [x, y, w, h] }]
}

/** Appels de dessin attendus pour un plan : fond noir, fond, vidéo, puis chaque calque (forme, découpe, image, bord). */
function expectedCalls(f: Frame): { op: string; args: number[]; state?: Record<string, unknown> }[] {
  const out: { op: string; args: number[]; state?: Record<string, unknown> }[] = [{ op: 'fillRect', args: [0, 0, W, H], state: { fillStyle: '#000' } }]
  const bg = f.background
  if (bg?.kind === 'color') out.push({ op: 'fillRect', args: [0, 0, W, H], state: { fillStyle: bg.color } })
  else if (bg) out.push({ op: 'drawImage', args: [...bg.src, ...bg.dst], state: { filter: filterOf(bg.blur, bg.brightness), globalAlpha: 1 } })
  if (f.video) out.push({ op: 'drawImage', args: [...f.video.src, ...f.video.dst], state: { filter: 'none', globalAlpha: 1 } })
  for (const l of f.layers) {
    out.push({ op: 'beginPath', args: [] }, ...shapeOps(l.shape, l.path, l.dst, l.radius), { op: 'clip', args: [] })
    out.push({ op: 'drawImage', args: [...l.src, ...l.dst], state: { globalAlpha: l.alpha, filter: 'none' } })
    if (l.border) {
      const b = borderShape(l)
      out.push({ op: 'beginPath', args: [] }, ...shapeOps(l.shape, l.path, b.rect, b.radius))
      out.push({ op: 'stroke', args: [], state: { globalAlpha: l.alpha, lineWidth: l.borderWidth, strokeStyle: l.border } })
    }
  }
  return out
}

/** Écarts entre les appels de dessin et ceux attendus pour le plan `f` ; vide s'ils concordent. */
export function drawnGaps(name: string, calls: Call[], f: Frame): string[] {
  const want = expectedCalls(f)
  const gotOps = calls.map(c => c.op).join(' '), wantOps = want.map(c => c.op).join(' ')
  if (gotOps !== wantOps) return [`${name} : suite des appels ${gotOps} ≠ ${wantOps}`]
  return want.flatMap((w, i) => [
    ...diff(calls[i].args, w.args, PX, `${name} ${w.op}#${i}`),
    ...Object.entries(w.state || {}).flatMap(([k, v]) => diff(calls[i].state[k], v, 1e-6, `${name} ${w.op}#${i}.${k}`)),
  ])
}

export const base = (id: string, patch: Partial<Clip>): Clip => ({
  id, start: 10, end: 40, title: 'Moment', hook: '', reason: '', score: 80, caption: '', hashtags: [], status: 'draft', style: 'karaoke',
  ...patch,
})
export const layer = (patch: Partial<Layer>): Layer => ({
  id: 'l1', name: 'Calque', src: { x: 0.3, y: 0.2, w: 0.3, h: 0.4 }, dst: { x: 0.1, y: 0.2, w: 0.8, h: 0.45 }, shape: 'rect',
  border: false, border_color: '#ffffff', track: null, start: null, end: null, enter: 'cut', exit: 'cut', ...patch,
})
export const compose = (id: string, layers: Layer[], background: Composition['background'] = { type: 'blur', color: '#000000' }): Clip =>
  base(id, { layout: 'compose', composition: { template: 'custom', background, layers } })

export const json = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T
