import { useEffect, useState, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import { getCatalog, type Piece } from '../api'
import { useI18n } from '../i18n'
import { useLandingText } from '../landing-text'
import { Paper } from '../components/ui'

const SOCIALS = [
  ['Instagram', 'https://www.instagram.com/ghosthands.music/'],
  ['TikTok', 'https://www.tiktok.com/@ghosthands.music'],
  ['YouTube', 'https://www.youtube.com/@ghosthandsmusic'],
]
const LANES = ['#7DD3FC', '#A78BFA', '#F472B6', '#FBBF24']
const LIMBS = ['#22D3EE', '#FBBF24', '#A78BFA', '#FB7185']
const MODES = ['#6EE7B7', '#7DD3FC', '#A78BFA', '#F472B6', '#FBBF24']
/** [couloir, retard en fractions du cycle, longueur de la traîne] */
const GHOSTS: [number, number, number][] = [
  [0, 0, 1], [2, 0.12, 1.4], [1, 0.3, 1], [3, 0.42, 1.2], [0, 0.55, 0.8], [2, 0.66, 1], [1, 0.8, 1.3], [3, 0.9, 0.9],
]

const v = (vars: Record<string, string | number>) => vars as CSSProperties

/** [couloir, position de 0 à 1] des notes de la pochette d'une publication */
const COVERS: [number, number][][] = [
  [[1, 0.1], [3, 0.2], [0, 0.35], [1, 0.5], [2, 0.6], [1, 0.8], [3, 0.9]],
  [[0, 0.15], [2, 0.3], [1, 0.45], [0, 0.6], [3, 0.75], [2, 0.9]],
  [[2, 0.1], [1, 0.25], [3, 0.4], [2, 0.55], [0, 0.7], [1, 0.85]],
  [[3, 0.1], [0, 0.3], [3, 0.45], [1, 0.6], [2, 0.8]],
  [[1, 0.05], [1, 0.25], [0, 0.4], [2, 0.5], [1, 0.7], [3, 0.85]],
]
const POSTS: [string, string, number][] = [['Midnight Groove', '@lea.drums', 128], ['Für Elise, remix', '@tom_keys', 96], ['Seven Nation Army', '@nina.gtr', 74], ['Clair de lune', '@sam.violin', 51], ['Funky Monday', '@leo.beats', 33]]

/** Le téléphone passe de la communauté à l'entraînement puis au jeu, au rythme des trois verbes du titre. */
function AppPhone() {
  const L = useLandingText()
  return (
    <div className="gp" aria-hidden="true">
      <div className="gp-screen">
        <div className="gp-view v0">
          <div className="gp-head"><div><b>{L.phoneCommunity}</b></div></div>
          <div className="gp-tabs">{L.phoneTabs.map((t, i) => <span key={t} className={i === 0 ? 'on' : ''}>{t}</span>)}</div>
          {POSTS.map(([title, handle, likes], i) => (
            <div key={title} className="gp-post">
              <span className="gp-cover">
                {COVERS[i].map(([x, y], k) => <span key={k} style={v({ '--x': x, '--y': y, '--c': LIMBS[x] })} />)}
              </span>
              <span className="gp-post-text">
                {i === 0 && <em>{L.phoneDaily}</em>}
                <b>{title}</b><small>{handle}</small>
              </span>
              <span className="gp-likes">♥ {likes}</span>
            </div>
          ))}
        </div>
        <div className="gp-view v1">
          <div className="gp-head"><div><b>{L.gameSong}</b><small>{L.phoneLearn}</small></div></div>
          <div className="gp-board">
            {LIMBS.map((c, i) => <span key={c} className="gp-lane" style={v({ '--x': i, '--c': c })} />)}
            {GHOSTS.map(([x, at], i) => <span key={i} className="gp-note" style={v({ '--x': x, '--c': LIMBS[x], '--at': at })} />)}
            <span className="gp-line" />
          </div>
          <div className="gp-tabs">{[L.partAll, L.partHands, L.partFeet].map((t, i) => <span key={t} className={i === 1 ? 'on' : ''}>{t}</span>)}</div>
        </div>
        <div className="gp-view v2">
          <div className="gp-head">
            <div><b>{L.gameSong}</b><small>{L.gameMode}</small></div>
            <div className="gp-score"><small>{L.gameScore}</small><b>5,320</b></div>
          </div>
          <p className="gp-challenge">{L.phoneChallenge} · 4,980</p>
          <div className="gp-board">
            {LANES.map((c, i) => <span key={c} className="gp-lane" style={v({ '--x': i, '--c': c })} />)}
            {GHOSTS.map(([x, at, tail], i) => (
              <span key={i} className="gp-ghost" style={v({ '--x': x, '--c': LANES[x], '--at': at, '--tail': tail })}><i /></span>
            ))}
            <p className="gp-hit"><b>{L.gamePerfect}</b><small>{L.gameCombo}</small></p>
            {LANES.map((c, i) => <span key={c} className={`gp-ring${i === 1 ? ' on' : ''}`} style={v({ '--x': i, '--c': c })} />)}
          </div>
        </div>
      </div>
    </div>
  )
}

function InstrumentArt({ i }: { i: number }) {
  if (i === 0) return <div className="ia ia-drums">{LIMBS.map((c, k) => <span key={c} style={v({ '--c': c, '--k': k })} />)}</div>
  if (i === 1) return <div className="ia ia-piano">{[0, 1, 2, 3, 4, 5, 6].map(k => <span key={k} className={k === 2 ? 'l' : k === 5 ? 'r' : ''} />)}</div>
  const strings = i === 2 ? ['#F472B6', '#A78BFA', '#38BDF8', '#34D399', '#FBBF24', '#FB923C'] : ['#F472B6', '#38BDF8', '#34D399', '#FB923C']
  return <div className={`ia ia-strings${i === 3 ? ' bow' : ''}`}>{strings.map((c, k) => <span key={c} style={v({ '--c': c, '--k': k })} />)}</div>
}

function PracticePanel() {
  const L = useLandingText()
  return (
    <div className="pp" aria-hidden="true">
      <div className="pp-row"><span>{L.tempoLabel}</span><b>70 %</b></div>
      <div className="pp-bar"><span /></div>
      <div className="pp-seg">
        {[L.partAll, L.partHands, L.partFeet].map((p, i) => <span key={p} className={i === 1 ? 'on' : ''}>{p}</span>)}
      </div>
      <div className="pp-limbs">{LIMBS.map(c => <span key={c} style={v({ '--c': c })} />)}</div>
      <div className="pp-row pp-wait"><span>{L.partWait}</span><i /></div>
    </div>
  )
}

export default function LandingPage() {
  const L = useLandingText()
  const { lang } = useI18n()
  const [sheets, setSheets] = useState<Piece[]>([])
  const [peek, setPeek] = useState(false)
  useEffect(() => {
    getCatalog({ limit: 3, sort: 'popular' }).then(d => setSheets(d.pieces)).catch(() => {})
  }, [])
  const eur = new Intl.NumberFormat(lang, { style: 'currency', currency: 'EUR' })

  return (
    <main className="land">
      <section className={`land-hero${peek ? ' peek' : ''}`} onClick={() => setPeek(p => !p)}>
        <div className="land-hero-art"><AppPhone /></div>
        <div className="land-hero-text wrap">
          <h1>{L.landVerbs.map((w, i) => <span key={w} className={`verb w${i}`}>{w} </span>)}</h1>
          <p className="land-lead">{L.landLead}</p>
          <Link className="btn" to="/beta" onClick={e => e.stopPropagation()}>{L.landJoin}</Link>
        </div>
        <button type="button" className="land-peek" aria-pressed={peek} onClick={e => { e.stopPropagation(); setPeek(p => !p) }}>
          {peek ? L.heroBack : L.heroPeek}
        </button>
      </section>

      <section className="land-sec wrap">
        <h2>{L.landMakeH}</h2>
        <p className="land-p">{L.landMakeP}</p>
        <dl className="land-grid">
          {L.landMake.map(([h, p]) => <div key={h}><dt>{h}</dt><dd>{p}</dd></div>)}
        </dl>
      </section>

      <section className="land-sec wrap">
        <h2>{L.landInstH}</h2>
        <ul className="land-inst">
          {L.landInst.map(([h, p], i) => (
            <li key={h}><InstrumentArt i={i} /><h3>{h}</h3><p>{p}</p></li>
          ))}
        </ul>
      </section>

      <section className="land-sec land-split wrap">
        <div>
          <h2>{L.landPracH}</h2>
          <dl className="land-list">
            {L.landPrac.map(([h, p]) => <div key={h}><dt>{h}</dt><dd>{p}</dd></div>)}
          </dl>
        </div>
        <PracticePanel />
      </section>

      <section className="land-sec land-game">
        <div className="wrap">
          <h2>{L.landGameH}</h2>
          <p className="land-p">{L.landGameP}</p>
          <ul className="land-modes">
            {L.landModes.map(([h, p, tag], i) => (
              <li key={h} style={v({ '--c': MODES[i] })}>
                <h3>{h}</h3><p>{p}</p>
                <span className={`tag ${tag}`}>{tag === 'free' ? L.tagFree : L.tagPlayer}</span>
              </li>
            ))}
          </ul>
          <p className="land-p">{L.landGameMore}</p>
        </div>
      </section>

      <section className="land-sec wrap">
        <h2>{L.landProgH}</h2>
        <dl className="land-grid three">
          {L.landProg.map(([h, p]) => <div key={h}><dt>{h}</dt><dd>{p}</dd></div>)}
        </dl>
      </section>

      <section className="land-sec wrap">
        <h2>{L.landPlansH}</h2>
        <p className="land-p">{L.landPlansP}</p>
        <ul className="land-plans">
          {L.plans.map(([name, month, year, perks], i) => (
            <li key={name} className={i === 2 ? 'pro' : ''}>
              <h3>{name}</h3>
              <p className="price">
                {month === null ? eur.format(0) : <>{eur.format(month)} <small>{L.perMonth}</small></>}
              </p>
              {year !== null && <p className="year">{L.perYear(eur.format(year))}</p>}
              <ul>{perks.map(k => <li key={k}>{k}</li>)}</ul>
            </li>
          ))}
        </ul>
      </section>

      <section className="land-sec land-split wrap">
        <div className="land-sheets-text">
          <h2>{L.landSheetsH}</h2>
          <p className="land-p">{L.landSheetsP}</p>
          <Link className="btn ghost" to="/shop">{L.landSheetsCta}</Link>
        </div>
        <div className="fan" aria-hidden="true">
          {sheets.map((p, i) => (
            <div key={p.slug} className={`fan-sheet f${i}`}><Paper src={p.sheets[0].thumb} title={p.title} /></div>
          ))}
        </div>
      </section>

      <section className="land-sec land-follow wrap">
        <h2>{L.landFollowH}</h2>
        <p className="land-p">{L.landFollowP}</p>
        <div className="land-socials">
          {SOCIALS.map(([n, u]) => <a key={n} className="btn ghost" href={u} target="_blank" rel="noreferrer">{n}</a>)}
        </div>
      </section>

      <section className="land-close">
        <div className="wrap">
          <h2>{L.landCloseH}</h2>
          <p>{L.landCloseP}</p>
          <Link className="btn" to="/beta">{L.landJoin}</Link>
        </div>
      </section>
    </main>
  )
}
