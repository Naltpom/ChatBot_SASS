// Vidéos d'exemple à publier pendant la démo TikTok (10 s, 1080x1920, 30 i/s) : motion design simple, texte en
// anglais qui dit ce que la publication démontre. Pas de logo ni de nom d'app : les guidelines interdisent à
// l'app d'ajouter une marque sur le contenu, le relecteur ne doit pas croire à un filigrane.
import React from 'react'
import { AbsoluteFill, Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion'
import '@fontsource/bricolage-grotesque/400.css'
import '@fontsource/bricolage-grotesque/600.css'
import '@fontsource/bricolage-grotesque/800.css'

export const POST_FPS = 30
export const POST_DURATION = 10 * POST_FPS

const FONT = '"Bricolage Grotesque", system-ui, sans-serif'
const PINK = '#fe2c55'
const CYAN = '#25f4ee'

export type PostProps = {
  number: string            // « 01 »
  kicker: string            // ligne du haut
  title: string[]           // titre en grosses lettres, une entrée par ligne
  facts: string[]           // 3 lignes de détail qui s'affichent tour à tour
  accent: 'pink' | 'cyan' | 'violet'
}

const ACCENTS = { pink: [PINK, CYAN], cyan: [CYAN, PINK], violet: ['#9b7bff', CYAN] } as const

const clamp = { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' } as const

// Texte façon TikTok : deux ombres décalées cyan / rose qui se rejoignent à l'entrée.
const Glitch: React.FC<{ children: React.ReactNode; at: number; size: number; a: string; b: string }> = ({ children, at, size, a, b }) => {
  const f = useCurrentFrame()
  const { fps } = useVideoConfig()
  const sp = spring({ frame: f - at, fps, config: { damping: 14, stiffness: 120 } })
  const off = interpolate(sp, [0, 1], [18, 3])
  return (
    <div style={{ fontSize: size, fontWeight: 800, lineHeight: 0.98, letterSpacing: -2, color: '#fff',
                  opacity: interpolate(f - at, [0, 6], [0, 1], clamp),
                  transform: `translateY(${(1 - sp) * 80}px) scale(${0.9 + sp * 0.1})`,
                  textShadow: `${-off}px 0 0 ${a}, ${off}px 0 0 ${b}` }}>
      {children}
    </div>
  )
}

export const Post: React.FC<PostProps> = ({ number, kicker, title, facts, accent }) => {
  const f = useCurrentFrame()
  const { fps, durationInFrames } = useVideoConfig()
  const [a, b] = ACCENTS[accent]
  const t = f / fps
  const out = interpolate(f, [durationInFrames - 12, durationInFrames], [1, 0], clamp)

  // Fond : dégradé qui tourne, grille qui défile, anneaux qui respirent.
  const rot = t * 18
  const ring = (i: number) => {
    const p = ((t * 0.35 + i / 4) % 1)
    return (
      <div key={i} style={{ position: 'absolute', left: '50%', top: '42%', width: 1500 * p, height: 1500 * p,
                            transform: 'translate(-50%,-50%)', borderRadius: '50%', border: `3px solid ${i % 2 ? a : b}`,
                            opacity: (1 - p) * 0.35 }} />
    )
  }
  const barIn = interpolate(f, [8, 30], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) })

  return (
    <AbsoluteFill style={{ background: '#07090f', fontFamily: FONT, overflow: 'hidden', opacity: out }}>
      <AbsoluteFill style={{ background: `conic-gradient(from ${rot}deg at 50% 42%, ${a}33, transparent 30%, ${b}33, transparent 70%, ${a}33)` }} />
      <AbsoluteFill style={{ backgroundImage: 'linear-gradient(rgba(255,255,255,.05) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,.05) 1px, transparent 1px)',
                             backgroundSize: '90px 90px', backgroundPosition: `0 ${(t * 40) % 90}px` }} />
      {[0, 1, 2, 3].map(ring)}

      {/* Grand numéro en fond */}
      <div style={{ position: 'absolute', right: -40, top: 140, fontSize: 620, fontWeight: 800, color: 'transparent',
                    WebkitTextStroke: `4px ${a}55`, lineHeight: 1,
                    transform: `translateY(${interpolate(f, [0, durationInFrames], [40, -60])}px)` }}>{number}</div>

      <div style={{ position: 'absolute', left: 90, right: 90, top: 300 }}>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 16, background: '#ffffff12', border: `2px solid ${a}`,
                      borderRadius: 999, padding: '14px 30px', color: '#fff', fontSize: 40, fontWeight: 600,
                      opacity: barIn, transform: `translateX(${(1 - barIn) * -60}px)` }}>
          <span style={{ width: 18, height: 18, borderRadius: 9, background: a,
                         boxShadow: `0 0 ${12 + 10 * Math.sin(t * 6)}px ${a}` }} />
          {kicker}
        </div>
        <div style={{ marginTop: 60 }}>
          {title.map((line, i) => <Glitch key={i} at={18 + i * 8} size={150} a={a} b={b}>{line}</Glitch>)}
        </div>
      </div>

      {/* Détails : un par un, chacun avec sa coche */}
      <div style={{ position: 'absolute', left: 90, right: 90, top: 1130 }}>
        {facts.map((txt, i) => {
          const at = 60 + i * 40
          const sp = spring({ frame: f - at, fps, config: { damping: 200 } })
          const tick = interpolate(f - at - 8, [0, 10], [0, 1], clamp)
          return (
            <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 28, marginBottom: 34, opacity: sp,
                                  transform: `translateX(${(1 - sp) * 80}px)` }}>
              <div style={{ width: 66, height: 66, borderRadius: 18, border: `3px solid ${i % 2 ? b : a}`, flexShrink: 0,
                            display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 42, color: '#fff',
                            background: tick > 0.5 ? `${i % 2 ? b : a}44` : 'transparent' }}>
                <span style={{ transform: `scale(${tick})` }}>✓</span>
              </div>
              <div style={{ color: '#fff', fontSize: 52, fontWeight: 600, lineHeight: 1.15 }}>{txt}</div>
            </div>
          )
        })}
      </div>

      {/* Barre de temps + mention test */}
      <div style={{ position: 'absolute', left: 90, right: 90, bottom: 210 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', color: '#ffffffaa', fontSize: 34, marginBottom: 18 }}>
          <span>Test post · original content</span>
          <span style={{ fontVariantNumeric: 'tabular-nums' }}>00:{String(Math.min(10, Math.floor(t))).padStart(2, '0')} / 00:10</span>
        </div>
        <div style={{ height: 12, borderRadius: 6, background: '#ffffff1f', overflow: 'hidden' }}>
          <div style={{ height: 12, width: `${(f / durationInFrames) * 100}%`, background: `linear-gradient(90deg, ${a}, ${b})` }} />
        </div>
      </div>
    </AbsoluteFill>
  )
}

export const POSTS: { id: string; props: PostProps; caption: string }[] = [
  {
    id: 'Post1-DirectPost',
    caption: 'Demo post #1 · Direct Post test',
    props: { number: '01', kicker: 'Demo post #1', title: ['DIRECT', 'POST', 'TEST'], accent: 'pink',
             facts: ['Posted via a third-party app', 'Privacy set to “Only me”', 'Content Posting API · demo'] },
  },
  {
    id: 'Post2-Retake',
    caption: 'Demo post #2 · Direct Post retake',
    props: { number: '02', kicker: 'Demo post #2', title: ['SECOND', 'TAKE'], accent: 'cyan',
             facts: ['Backup video for the demo', 'Privacy set to “Only me”', 'Comments allowed, Duet & Stitch off'] },
  },
  {
    id: 'Post3-Draft',
    caption: 'Demo post #3 · sent as a draft',
    props: { number: '03', kicker: 'Demo post #3', title: ['SENT AS', 'A DRAFT'], accent: 'violet',
             facts: ['Uploaded to the TikTok inbox', 'Caption and sound edited in the app', 'Posted by the creator'] },
  },
]
