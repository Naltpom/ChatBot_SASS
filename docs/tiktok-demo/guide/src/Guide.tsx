// Vidéo guide « à reproduire » de la démo TikTok (chapote.fr) : 1920x1080, 30 i/s.
// Partie A : audit Direct Post (app de production, compte TikTok PRIVÉ). Partie B : autorisations Display API
// (profil, statistiques, vidéos) avec l'app Sandbox. Les écrans de chapote.fr sont les clips filmés par
// ../record.mjs (faux compte, API simulée) ; les écrans TikTok sont dessinés (maquettes).
import React from 'react'
import {
  AbsoluteFill, Easing, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig,
} from 'remotion'
import '@fontsource/bricolage-grotesque/400.css'
import '@fontsource/bricolage-grotesque/600.css'
import '@fontsource/bricolage-grotesque/800.css'
import clips from '../public/clips.json'
import marksComposer from '../public/2-composer.marks.json'
import marksAccounts from '../public/1-accounts.marks.json'
import marksHistory from '../public/3-history.marks.json'
import marksSandbox from '../public/4-sandbox-stats.marks.json'

export const FPS = 30
const s = (sec: number) => Math.round(sec * FPS)

const C = {
  bg: '#0b0f19', panel: '#121829', line: '#243049', text: '#f4f6fb', mut: '#9aa4bd',
  pink: '#fe2c55', cyan: '#25f4ee', go: '#2bd47d', warn: '#ffb020',
}
const FONT = '"Bricolage Grotesque", system-ui, sans-serif'

type Mark = { label: string; t: number }
type Step = { fr: string; en: string; tip?: string }

// ---------------------------------------------------------------------------------------------------------
// Briques
// ---------------------------------------------------------------------------------------------------------

const Fade: React.FC<{ children: React.ReactNode; dur: number }> = ({ children, dur }) => {
  const f = useCurrentFrame()
  const o = interpolate(f, [0, 8, dur - 8, dur], [0, 1, 1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
  return <AbsoluteFill style={{ opacity: o }}>{children}</AbsoluteFill>
}

const Badge: React.FC<{ children: React.ReactNode; color?: string }> = ({ children, color = C.pink }) => (
  <span style={{ display: 'inline-block', background: color, color: '#0b0f19', fontWeight: 800, borderRadius: 999,
                 padding: '6px 18px', fontSize: 26, letterSpacing: 0.5 }}>{children}</span>
)

const PartBar: React.FC<{ part: string; label: string }> = ({ part, label }) => (
  <div style={{ position: 'absolute', top: 34, left: 56, display: 'flex', gap: 16, alignItems: 'center' }}>
    <Badge>{part}</Badge>
    <span style={{ color: C.mut, fontSize: 26, fontWeight: 600 }}>{label}</span>
  </div>
)

const Card: React.FC<{ part?: string; partLabel?: string; kicker?: string; title: string; lines?: React.ReactNode[];
                       aside?: React.ReactNode; dur: number; warn?: string }> = (
  { part, partLabel, kicker, title, lines = [], aside, dur, warn }) => {
  const f = useCurrentFrame()
  const { fps } = useVideoConfig()
  return (
    <Fade dur={dur}>
      <AbsoluteFill style={{ background: C.bg, fontFamily: FONT, color: C.text }}>
        {part && <PartBar part={part} label={partLabel || ''} />}
        <div style={{ position: 'absolute', left: 120, top: 150, width: aside ? 1000 : 1680 }}>
          {kicker && <div style={{ color: C.cyan, fontSize: 30, fontWeight: 600, marginBottom: 14 }}>{kicker}</div>}
          <div style={{ fontSize: 64, fontWeight: 800, lineHeight: 1.08, marginBottom: 40 }}>{title}</div>
          {lines.map((l, i) => {
            const sp = spring({ frame: f - 10 - i * 7, fps, config: { damping: 200 } })
            return (
              <div key={i} style={{ display: 'flex', gap: 20, alignItems: 'flex-start', fontSize: 34, lineHeight: 1.35,
                                    marginBottom: 22, opacity: sp, transform: `translateX(${(1 - sp) * 30}px)` }}>
                <span style={{ color: C.pink, fontWeight: 800, minWidth: 40 }}>{i + 1}.</span>
                <span>{l}</span>
              </div>
            )
          })}
          {warn && (
            <div style={{ marginTop: 26, border: `2px solid ${C.warn}`, borderRadius: 18, padding: '18px 26px', fontSize: 30,
                          color: C.warn, fontWeight: 600 }}>⚠ {warn}</div>
          )}
        </div>
        {aside && <div style={{ position: 'absolute', right: 120, top: 120, bottom: 80, width: 560,
                                display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{aside}</div>}
      </AbsoluteFill>
    </Fade>
  )
}

const Code: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <span style={{ fontFamily: 'ui-monospace, Menlo, monospace', background: '#1b2338', borderRadius: 8, padding: '2px 10px',
                 fontSize: '0.85em', color: C.cyan }}>{children}</span>
)

// Maquette de téléphone TikTok (écrans dessinés, pas des captures de TikTok).
const Phone: React.FC<{ children: React.ReactNode; tap?: { x: number; y: number; at: number } }> = ({ children, tap }) => {
  const f = useCurrentFrame()
  const k = tap ? interpolate(f, [tap.at, tap.at + 14], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }) : 0
  return (
    <div style={{ width: 400, height: 820, borderRadius: 56, background: '#000', border: '10px solid #2a3147', position: 'relative',
                  overflow: 'hidden', boxShadow: '0 40px 120px rgba(0,0,0,.6)', fontFamily: FONT, color: '#fff' }}>
      <div style={{ position: 'absolute', top: 12, left: '50%', transform: 'translateX(-50%)', width: 110, height: 28,
                    background: '#111', borderRadius: 20, zIndex: 5 }} />
      {children}
      {tap && k > 0 && k < 1 && (
        <div style={{ position: 'absolute', left: tap.x - 30, top: tap.y - 30, width: 60, height: 60, borderRadius: '50%',
                      background: 'rgba(254,44,85,.45)', transform: `scale(${0.6 + k})`, opacity: 1 - k, zIndex: 9 }} />
      )}
    </div>
  )
}

const Row: React.FC<{ label: string; right?: React.ReactNode; hl?: boolean }> = ({ label, right, hl }) => (
  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '18px 22px',
                borderBottom: '1px solid #1f1f1f', background: hl ? 'rgba(254,44,85,.16)' : undefined, fontSize: 21 }}>
    <span>{label}</span>{right}
  </div>
)

const Switch: React.FC<{ on: boolean }> = ({ on }) => (
  <span style={{ width: 56, height: 32, borderRadius: 16, background: on ? C.go : '#444', position: 'relative', display: 'inline-block' }}>
    <span style={{ position: 'absolute', top: 3, left: on ? 27 : 3, width: 26, height: 26, borderRadius: '50%', background: '#fff' }} />
  </span>
)

const PhonePrivate: React.FC = () => {
  const f = useCurrentFrame()
  const on = f > s(3.2)
  return (
    <Phone tap={{ x: 340, y: 262, at: s(3) }}>
      <div style={{ padding: '60px 0 0' }}>
        <div style={{ textAlign: 'center', fontWeight: 800, fontSize: 22, marginBottom: 18 }}>Privacy</div>
        <div style={{ color: '#888', fontSize: 16, padding: '0 22px 8px' }}>Discoverability</div>
        <Row label="Private account" right={<Switch on={on} />} hl />
        <Row label="Suggest your account to others" right={<span style={{ color: '#888' }}>›</span>} />
        <Row label="Sync contacts" right={<span style={{ color: '#888' }}>›</span>} />
        <div style={{ color: '#888', fontSize: 16, padding: '22px 22px 8px' }}>Interactions</div>
        <Row label="Comments" right={<span style={{ color: '#888' }}>Everyone ›</span>} />
        <Row label="Duet" right={<span style={{ color: '#888' }}>Only me ›</span>} />
        <Row label="Stitch" right={<span style={{ color: '#888' }}>Only me ›</span>} />
      </div>
    </Phone>
  )
}

const BrowserAuth: React.FC<{ scopes: string[] }> = ({ scopes }) => (
  <div style={{ width: 560, borderRadius: 22, background: '#fff', color: '#161823', overflow: 'hidden',
                boxShadow: '0 40px 120px rgba(0,0,0,.6)', fontFamily: FONT }}>
    <div style={{ background: '#eef0f4', padding: '12px 18px', fontSize: 16, color: '#555' }}>🔒 www.tiktok.com/v2/auth/authorize</div>
    <div style={{ padding: '26px 32px' }}>
      <div style={{ fontSize: 26, fontWeight: 800, marginBottom: 6 }}>Chapote is requesting access</div>
      <div style={{ fontSize: 17, color: '#555', marginBottom: 18 }}>to your TikTok account <b>@your.private.account</b></div>
      {scopes.map(sc => (
        <div key={sc} style={{ display: 'flex', gap: 12, alignItems: 'center', fontSize: 18, padding: '8px 0', borderTop: '1px solid #eee' }}>
          <span style={{ color: C.go, fontWeight: 800 }}>✓</span><code>{sc}</code>
        </div>
      ))}
      <div style={{ marginTop: 22, background: C.pink, color: '#fff', textAlign: 'center', borderRadius: 8, padding: 14,
                    fontWeight: 800, fontSize: 20 }}>Authorize</div>
    </div>
  </div>
)

const PhoneProfile: React.FC = () => {
  const f = useCurrentFrame()
  const playing = f > s(5)
  const tabLock = f > s(2.2)
  if (playing) {
    const t = Math.min(12, Math.floor((f - s(5)) / FPS))
    return (
      <Phone>
        <AbsoluteFill style={{ background: '#101828', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center' }}>
          <div style={{ position: 'absolute', top: 0, left: 0, height: 8, width: `${(t / 12) * 100}%`, background: C.pink }} />
          <div style={{ fontSize: 30, fontWeight: 600 }}>My cooking video</div>
          <div style={{ fontSize: 56, color: C.cyan, fontWeight: 800 }}>{t}s</div>
          <div style={{ position: 'absolute', bottom: 70, left: 22, right: 22, fontSize: 18 }}>
            <div style={{ fontWeight: 800 }}>@your.private.account</div>
            <div>My cooking video #demo</div>
            <div style={{ marginTop: 8, color: '#bbb' }}>🔒 Only me</div>
          </div>
        </AbsoluteFill>
      </Phone>
    )
  }
  return (
    <Phone tap={tabLock ? { x: 70, y: 610, at: s(4.2) } : { x: 300, y: 470, at: s(1.8) }}>
      <div style={{ paddingTop: 64, textAlign: 'center' }}>
        <div style={{ width: 92, height: 92, borderRadius: '50%', background: C.pink, margin: '0 auto', display: 'flex',
                      alignItems: 'center', justifyContent: 'center', fontSize: 44, fontWeight: 800 }}>C</div>
        <div style={{ fontWeight: 800, fontSize: 22, marginTop: 12 }}>@your.private.account 🔒</div>
        <div style={{ display: 'flex', justifyContent: 'center', gap: 34, margin: '18px 0', fontSize: 16, color: '#bbb' }}>
          <span><b style={{ color: '#fff' }}>41</b> Following</span><span><b style={{ color: '#fff' }}>128</b> Followers</span>
        </div>
        <div style={{ display: 'flex', borderBottom: '1px solid #222', marginTop: 70 }}>
          {['▦', '🔒', '♡'].map((ic, i) => (
            <div key={ic} style={{ flex: 1, padding: 14, fontSize: 24, borderBottom: (tabLock ? i === 1 : i === 0) ? '3px solid #fff' : undefined }}>{ic}</div>
          ))}
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 2, marginTop: 2 }}>
          {tabLock
            ? <div style={{ height: 170, background: '#101828', position: 'relative', display: 'flex', alignItems: 'center',
                            justifyContent: 'center', fontSize: 14, outline: `3px solid ${C.pink}` }}>
                My cooking<br />video
                <span style={{ position: 'absolute', bottom: 6, left: 8, fontSize: 13 }}>🔒 ▷ 0</span>
              </div>
            : [0, 1, 2].map(i => <div key={i} style={{ height: 170, background: '#1a1a1a' }} />)}
        </div>
      </div>
    </Phone>
  )
}

// Clip de chapote.fr encadré + panneau d'instructions synchronisé sur les repères de record.mjs.
const ScreenStep: React.FC<{ part: string; partLabel: string; src: string; dur: number; marks: Mark[];
                             steps: Record<string, Step>; title: string }> = ({ part, partLabel, src, dur, marks, steps, title }) => {
  const f = useCurrentFrame()
  const t = f / FPS
  const known = marks.filter(m => steps[m.label])
  const idx = Math.max(0, known.reduce((acc, m, i) => (t >= m.t - 0.15 ? i : acc), 0))
  const cur = known[idx]
  const step = cur ? steps[cur.label] : undefined
  const since = cur ? f - s(cur.t) : 0
  const pop = interpolate(since, [0, 10], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) })
  return (
    <Fade dur={dur}>
      <AbsoluteFill style={{ background: C.bg, fontFamily: FONT, color: C.text }}>
        <PartBar part={part} label={partLabel} />
        <div style={{ position: 'absolute', left: 48, top: 104, width: 1344, height: 876, borderRadius: 18, overflow: 'hidden',
                      border: `2px solid ${C.line}`, boxShadow: '0 30px 90px rgba(0,0,0,.5)', background: '#fff' }}>
          <div style={{ height: 36, background: '#e9ecf2', display: 'flex', alignItems: 'center', gap: 8, padding: '0 14px' }}>
            {['#ff5f57', '#febc2e', '#28c840'].map(c => <span key={c} style={{ width: 12, height: 12, borderRadius: 6, background: c }} />)}
            <span style={{ marginLeft: 14, fontSize: 15, color: '#555', background: '#fff', borderRadius: 6, padding: '3px 14px' }}>
              🔒 chapote.fr/app/tiktok
            </span>
          </div>
          <OffthreadVideo src={staticFile(src)} style={{ width: 1344, height: 840, display: 'block' }} muted />
        </div>
        <div style={{ position: 'absolute', left: 1428, top: 104, width: 452, height: 876, display: 'flex', flexDirection: 'column' }}>
          <div style={{ color: C.cyan, fontSize: 26, fontWeight: 600, marginBottom: 10 }}>{title}</div>
          <div style={{ color: C.mut, fontSize: 22, marginBottom: 18 }}>
            Geste {idx + 1} sur {known.length}
          </div>
          {step && (
            <div style={{ opacity: pop, transform: `translateY(${(1 - pop) * 18}px)` }}>
              <div style={{ fontSize: 38, fontWeight: 800, lineHeight: 1.18, marginBottom: 26 }}>{step.fr}</div>
              <div style={{ background: C.panel, border: `1px solid ${C.line}`, borderRadius: 16, padding: '16px 20px' }}>
                <div style={{ color: C.mut, fontSize: 18, marginBottom: 6, fontWeight: 600 }}>Ce que TikTok vérifie</div>
                <div style={{ fontSize: 24, color: C.cyan, lineHeight: 1.3 }}>{step.en}</div>
              </div>
              {step.tip && <div style={{ marginTop: 18, color: C.warn, fontSize: 22, lineHeight: 1.35 }}>💡 {step.tip}</div>}
            </div>
          )}
          <div style={{ marginTop: 'auto', height: 8, background: C.line, borderRadius: 4, overflow: 'hidden' }}>
            <div style={{ height: 8, width: `${Math.min(100, (t / (dur / FPS)) * 100)}%`, background: C.pink }} />
          </div>
        </div>
      </AbsoluteFill>
    </Fade>
  )
}

// ---------------------------------------------------------------------------------------------------------
// Textes
// ---------------------------------------------------------------------------------------------------------

const A = 'PARTIE A'
const AL = 'Audit Direct Post · app de production · compte TikTok privé'
const B = 'PARTIE B'
const BL = 'Autorisations profil / stats / vidéos · app Sandbox'

const STEPS_ACCOUNTS: Record<string, Step> = {
  accounts: { fr: 'Le compte privé est connecté (bouton FR / EN réglé sur EN)', en: 'Login Kit · account connected through TikTok authorization' },
  'post-a-video': { fr: 'Clique « Post a video »', en: 'Opens the posting page' },
  'composer-open': { fr: 'La page de publication s’ouvre', en: 'creator_info queried each time the page opens' },
}
const STEPS_COMPOSER: Record<string, Step> = {
  nickname: { fr: 'Passe la souris sur le pseudo du compte', en: '1a · Creator nickname from creator_info shown on the page' },
  video: { fr: 'Choisis ta vidéo : l’aperçu et la durée s’affichent', en: '5a · Content preview · 1c · max_video_post_duration_sec', tip: 'Vidéo originale, courte, sans logo ni filigrane.' },
  title: { fr: 'Tape un titre', en: '2a · Editable title · 5b · no preset text or watermark' },
  privacy: { fr: 'Ouvre la liste : rien n’est choisi. Choisis « Only me »', en: '2b · Options from privacy_level_options, no default value', tip: 'Laisse la liste ouverte 2 s à l’écran.' },
  interactions: { fr: 'Survole Duet et Stitch (grisés), coche « Allow Comment »', en: '2c · Unchecked by default, greyed out when disabled for the creator' },
  'disclosure-on': { fr: 'Active « Disclose video content » sans rien cocher, survole « Post »', en: '3a · Toggle off by default · Post disabled · hover message', tip: 'Garde la souris sur Post 2 s : l’infobulle doit se voir.' },
  'your-brand': { fr: 'Coche « Your brand »', en: "3a · Label 'Promotional content'" },
  branded: { fr: 'Coche « Branded content » : « Only me » se grise', en: "3b · Branded content cannot be private · 4 · 'Paid partnership' + Branded Content Policy", tip: 'Ouvre la liste pour montrer « Only me » grisé.' },
  'disclosure-off': { fr: 'Désactive la divulgation et choisis de nouveau « Only me »', en: 'Unaudited client: posts must be SELF_ONLY' },
  consent: { fr: 'Montre la phrase juste au-dessus de « Post »', en: "2 · \"By posting, you agree to TikTok's Music Usage Confirmation\"" },
  post: { fr: 'Clique « Post » : envoi, puis traitement', en: '5c · Sent only after an explicit click · 5d · processing notice' },
  posted: { fr: 'Attends « Posted », puis clique « View on my TikTok profile »', en: '5e · Status polled until PUBLISH_COMPLETE' },
}
const STEPS_HISTORY: Record<string, Step> = {
  history: { fr: 'Reviens sur la page TikTok : la publication est « Posted »', en: 'Post history with the final status' },
}
const STEPS_SANDBOX: Record<string, Step> = {
  'sandbox-button': { fr: 'Clique « Connect a Sandbox account » et autorise les 6 permissions', en: 'Login Kit · user.info.profile · user.info.stats · video.list' },
  profile: { fr: 'Montre le profil : pseudo, bio, lien', en: 'user.info.profile · username, bio, profile link' },
  stats: { fr: 'Montre les chiffres du compte', en: 'user.info.stats · followers, following, likes, videos' },
  videos: { fr: 'Montre la liste des vidéos et clique sur un titre', en: 'video.list · recent videos with views, likes, comments, shares' },
}

// ---------------------------------------------------------------------------------------------------------
// Montage
// ---------------------------------------------------------------------------------------------------------

type Seg = { dur: number; el: (dur: number) => React.ReactNode }
const clip = (name: keyof typeof clips) => s((clips as Record<string, number>)[name]) - 6

const SEGMENTS: Seg[] = [
  { dur: s(6), el: d => <Card dur={d} kicker="Vidéo guide · à reproduire telle quelle" title="Démo TikTok de chapote.fr"
      lines={[<>Partie A : <b>audit Direct Post</b> (le refus du 1er décembre)</>,
              <>Partie B : <b>profil, stats et vidéos</b> (nouvelles autorisations, Sandbox)</>,
              <>Deux vidéos séparées, une par demande, filmées <b>en une seule prise</b></>]} /> },
  { dur: s(12), el: d => <Card dur={d} part={A} partLabel={AL} kicker="Avant de lancer l’enregistrement" title="Préparer le tournage"
      lines={[<>Ordinateur + <b>OBS</b> (ou Xbox Game Bar), écran entier en <b>1080p</b></>,
              <>Chrome sur <Code>chapote.fr/app/tiktok</Code>, bouton <b>FR / EN</b> sur <b>EN</b></>,
              <>Téléphone avec l’app TikTok, filmé ou en recopie d’écran (<b>scrcpy</b>, Phone Link)</>,
              <>Une vidéo test <b>originale</b> en MP4, 10 à 30 s</>,
              <>Le compte TikTok de test n’est <b>pas encore</b> connecté à Chapote</>]}
      warn="Pas de coupure au montage : le relecteur doit voir le même compte du début à la fin." /> },
  { dur: s(9), el: d => <Card dur={d} part={A} partLabel={AL} kicker="Étape 1 · dans l’app TikTok" title="Passer le compte en privé"
      lines={[<>Profil → ☰ → <b>Settings and privacy</b> → <b>Privacy</b></>,
              <>Active <b>Private account</b> et montre-le à l’écran</>,
              <>Tant que l’audit n’est pas validé, TikTok refuse toute publication sur un compte public</>]}
      aside={<PhonePrivate />} /> },
  { dur: s(10), el: d => <Card dur={d} part={A} partLabel={AL} kicker="Étape 2 · sur chapote.fr" title="Connecter le compte"
      lines={[<>Clique <b>Continue with TikTok</b></>,
              <>Sur la page TikTok, montre les permissions demandées, puis <b>Authorize</b></>,
              <>Retour sur Chapote : le compte apparaît, <b>Connected</b></>]}
      aside={<BrowserAuth scopes={['user.info.basic', 'video.upload', 'video.publish']} />} /> },
  { dur: clip('1-accounts'), el: d => <ScreenStep dur={d} part={A} partLabel={AL} src="1-accounts.webm" marks={marksAccounts as Mark[]} steps={STEPS_ACCOUNTS} title="Étape 3 · Comptes" /> },
  { dur: clip('2-composer'), el: d => <ScreenStep dur={d} part={A} partLabel={AL} src="2-composer.webm" marks={marksComposer as Mark[]} steps={STEPS_COMPOSER} title="Étape 4 · Page de publication" /> },
  { dur: clip('3-history'), el: d => <ScreenStep dur={d} part={A} partLabel={AL} src="3-history.webm" marks={marksHistory as Mark[]} steps={STEPS_HISTORY} title="Étape 5 · Historique" /> },
  { dur: s(12), el: d => <Card dur={d} part={A} partLabel={AL} kicker="Étape 6 · LE plan qui manquait" title="Montrer la vidéo publiée sur TikTok"
      lines={[<>Ouvre l’app TikTok (ou tiktok.com) sur <b>le même compte</b></>,
              <>Profil → onglet 🔒 <b>vidéos privées</b></>,
              <>Ouvre la vidéo et laisse-la jouer <b>5 secondes</b> : même titre, « Only me »</>]}
      warn="C’est le motif du refus : « does not show a successful publication result on TikTok »."
      aside={<PhoneProfile />} /> },
  { dur: s(12), el: d => <Card dur={d} part={A} partLabel={AL} kicker="Étape 7 · portail TikTok for Developers" title="Renvoyer la demande d’audit"
      lines={[<>Content Posting API → Direct Post → <b>Reapply</b></>,
              <>Joins la vidéo (MP4, 1080p) ; si elle est trop lourde, réexporte-la en H.264</>,
              <>Dans le texte : « Private TikTok account (unaudited client). The demo shows every Required UX point, then the published private post on the TikTok profile. »</>]} /> },
  { dur: s(5), el: d => <Card dur={d} kicker={BL} title="Partie B · Profil, statistiques, vidéos"
      lines={[<>Une deuxième vidéo, pour la demande des nouvelles autorisations</>,
              <>À faire <b>après</b> la partie A</>]} /> },
  { dur: s(13), el: d => <Card dur={d} part={B} partLabel={BL} kicker="Avant de filmer" title="Préparer le Sandbox"
      lines={[<>Portail TikTok → ton app → <b>Sandbox</b> : ajoute ton compte de test en <b>target user</b></>,
              <>Dans le Sandbox, ajoute <Code>user.info.profile</Code>, <Code>user.info.stats</Code>, <Code>video.list</Code></>,
              <>Sur le serveur : <Code>TIKTOK_SANDBOX_CLIENT_KEY</Code> et <Code>TIKTOK_SANDBOX_CLIENT_SECRET</Code>, puis redéploie</>,
              <>Dans l’app de production : ajoute les 3 permissions, puis joins cette vidéo à la demande</>]}
      warn="Ne mets PAS ces permissions dans TIKTOK_EXTRA_SCOPES avant leur validation : les connexions échoueraient." /> },
  { dur: clip('4-sandbox-stats'), el: d => <ScreenStep dur={d} part={B} partLabel={BL} src="4-sandbox-stats.webm" marks={marksSandbox as Mark[]} steps={STEPS_SANDBOX} title="Profil, stats, vidéos" /> },
  { dur: s(7), el: d => <Card dur={d} kicker="Récap" title="Ce que la vidéo doit montrer"
      lines={[<>Chaque point « Required UX », un par un, souris dessus</>,
              <>La publication jusqu’à <b>Posted</b> dans Chapote</>,
              <>La vidéo <b>dans le profil TikTok</b>, en lecture</>]} /> },
]

export const guideDuration = SEGMENTS.reduce((a, g) => a + g.dur, 0)

export const Guide: React.FC = () => {
  let at = 0
  return (
    <AbsoluteFill style={{ background: C.bg }}>
      {SEGMENTS.map((g, i) => {
        const from = at
        at += g.dur
        return <Sequence key={i} from={from} durationInFrames={g.dur}>{g.el(g.dur)}</Sequence>
      })}
    </AbsoluteFill>
  )
}
