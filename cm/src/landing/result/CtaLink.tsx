import { Link } from 'react-router-dom'

/** Bouton principal : toujours vers l'inscription. */
export default function CtaLink({ label, id }: { label: string; id?: string }) {
  return <Link to="/inscription" id={id} className="lp-cta">{label}<span aria-hidden="true" className="lp-arrow">→</span></Link>
}
