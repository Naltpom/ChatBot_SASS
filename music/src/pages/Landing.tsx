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

function GamePhone() {
  const L = useLandingText()
  return (
    <div className="gp" aria-hidden="true">
      <div className="gp-screen">
        <div className="gp-head">
          <div><b>{L.gameSong}</b><small>{L.gameMode}</small></div>
          <div className="gp-score"><small>{L.gameScore}</small><b>5,320</b></div>
        </div>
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
  useEffect(() => {
    getCatalog({ limit: 3, sort: 'popular' }).then(d => setSheets(d.pieces)).catch(() => {})
  }, [])
  const eur = new Intl.NumberFormat(lang, { style: 'currency', currency: 'EUR' })

  return (
    <main className="land">
      <section className="land-hero wrap">
        <div className="land-hero-text">
          <p className="land-badge">{L.landBadge}</p>
          <h1>{L.landH1}</h1>
          <p className="land-lead">{L.landLead}</p>
          <div className="land-ctas">
            <Link className="btn" to="/beta">{L.landJoin}</Link>
            <a className="btn ghost" href={SOCIALS[0][1]} target="_blank" rel="noreferrer">{L.landWatch}</a>
          </div>
          <p className="land-note">{L.landNote}</p>
        </div>
        <GamePhone />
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
        <h2>{L.landMakeH}</h2>
        <p className="land-p">{L.landMakeP}</p>
        <dl className="land-grid">
          {L.landMake.map(([h, p]) => <div key={h}><dt>{h}</dt><dd>{p}</dd></div>)}
        </dl>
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
