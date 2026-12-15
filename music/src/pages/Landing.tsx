import { useEffect, useState, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import { getCatalog, type Piece } from '../api'
import { useLandingText } from '../landing-text'
import { Paper } from '../components/ui'

const INSTAGRAM = 'https://www.instagram.com/ghosthands.music/'
const LIMB_COLORS = ['#22D3EE', '#FBBF24', '#A78BFA', '#FB7185']
/** [couloir, retard en fractions du cycle] : un motif rock (charley, caisse claire, grosse caisse) sur deux temps. */
const NOTES: [number, number][] = [
  [1, 0], [1, 0.125], [1, 0.25], [1, 0.375], [1, 0.5], [1, 0.625], [1, 0.75], [1, 0.875],
  [3, 0], [3, 0.375], [3, 0.5], [0, 0.25], [0, 0.75], [2, 0.125], [2, 0.625],
]

function Highway() {
  return (
    <div className="hw-phone" aria-hidden="true">
      <div className="hw-screen">
        {LIMB_COLORS.map((c, i) => <span key={c} className="hw-lane" style={{ '--x': i, '--c': c } as CSSProperties} />)}
        {NOTES.map(([lane, at], i) => (
          <span key={i} className="hw-note" style={{ '--x': lane, '--c': LIMB_COLORS[lane], '--at': at } as CSSProperties} />
        ))}
        <span className="hw-hit" />
      </div>
    </div>
  )
}

export default function LandingPage() {
  const L = useLandingText()
  const [sheets, setSheets] = useState<Piece[]>([])
  useEffect(() => {
    getCatalog({ limit: 3, sort: 'popular' }).then(d => setSheets(d.pieces)).catch(() => {})
  }, [])

  return (
    <main className="land">
      <section className="land-hero wrap">
        <div className="land-hero-text">
          <p className="eyebrow">{L.landEyebrow}</p>
          <h1>{L.landH1a} <span>{L.landH1b}</span></h1>
          <p className="land-lead">{L.landLead}</p>
          <div className="land-ctas">
            <Link className="btn" to="/beta">{L.landJoin}</Link>
            <Link className="link-more" to="/shop">{L.landShop}</Link>
          </div>
          <ul className="proofs">{L.landProof.map(p => <li key={p}>{p}</li>)}</ul>
        </div>
        <Highway />
      </section>

      <section className="land-band wrap">
        <h2>{L.landAppH}</h2>
        <ul className="land-features">
          {L.landFeatures.map(([h, p], i) => (
            <li key={h} style={{ '--c': LIMB_COLORS[i] } as CSSProperties}><h3>{h}</h3><p>{p}</p></li>
          ))}
        </ul>
      </section>

      <section className="land-sheets wrap">
        <div>
          <h2>{L.landSheetsH}</h2>
          <p>{L.landSheetsP}</p>
          <Link className="btn ghost" to="/shop">{L.landSheetsCta}</Link>
        </div>
        <div className="fan" aria-hidden="true">
          {sheets.map((p, i) => (
            <div key={p.slug} className={`fan-sheet f${i}`}><Paper src={p.sheets[0].preview} title={p.title} /></div>
          ))}
        </div>
      </section>

      <section className="land-reels wrap">
        <h2>{L.landReelsH}</h2>
        <p>{L.landReelsP}</p>
        <a className="link-more" href={INSTAGRAM} target="_blank" rel="noreferrer">{L.landReelsCta}</a>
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
