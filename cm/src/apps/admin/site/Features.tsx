// Administration → Fonctionnalités par plateforme (/admin/fonctionnalites, user story 51) : le tableau complet avec le
// code couleur interne de docs/PLATEFORMES.md, par case : notes (durées, limites), détail technique, ticket, et ce
// que voit un client dans chaque vue de la page publique /fonctionnalites. Puis les fonctions hors plateforme et les
// dates de revue (TikTok, Google, Meta). Aucune donnée de l'API : tout vient de core/apps/accueil/landing/features.ts, la même
// source que la page publique (modifier shared/cm-core/apps/accueil/landing/features.ts, puis `node shared/sync.mjs`).
import { Link } from 'react-router-dom'
import { PLATFORM_LABEL } from '../../../lib/api.ts'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import {
  ACCES_META, AFFICHAGE_LABEL, ATTENTE_LABEL, AUDIT_TIKTOK, CASES, ETATS, ETAT_INFO, FONCTIONS, INFO_PLATEFORMES, PLATEFORMES,
  RELEVE, REVUES, TRANSVERSES, VUES, affichage, type Affichage, type Vue, type VueClient,
} from '../../../core/apps/accueil/landing/features.ts'
import { t } from '../../../lib/i18n'
import { AdminHead, Pill, type Tone } from '../shared'

const VUE_COURTE: Record<Vue, string> = { aujourdhui: 'Aujourd’hui', finalisation: 'Finalisation' }
/** Teinte de l'état affiché sur la page publique (mêmes libellés : AFFICHAGE_LABEL). */
const TONE: Record<Affichage, Tone> = {
  disponible: 'ok', en_partie: 'warn', validation: 'primary', developpement: 'purple', pas_prevu: 'muted', impossible: 'muted', inexistant: 'muted',
}
/** Pastille de l'état public d'une vue. */
const Etat = ({ x }: { x: VueClient }) => { const a = affichage(x); return <Pill tone={TONE[a]}>{t(AFFICHAGE_LABEL[a])}</Pill> }

/** Ce que voit un client dans une vue : l'état de la page publique et ce qu'on attend encore. */
function Client({ vue, x }: { vue: Vue; x: VueClient }) {
  const attente = x.attente?.map(a => t(ATTENTE_LABEL[a])).join(' · ')
  return (
    <span className="afx-client">
      <span className="tiny muted">{t(VUE_COURTE[vue])}</span>
      <Etat x={x} />
      {attente && <span className="tiny muted">{attente}</span>}
    </span>
  )
}

export default function AdminFeatures() {
  return (
    <>
      <AdminHead title={t('Fonctionnalités par plateforme')} action={
        <Link to="/fonctionnalites" className="btn btn-sm" target="_blank" rel="noopener">{t('Voir la page publique')}</Link>
      }>
        {t('Ce que cm sait publier, plateforme par plateforme, avec le code couleur interne. Même source que la page publique : shared/cm-core/apps/accueil/landing/features.ts (relevé du {date}, d’après docs/PLATEFORMES.md).', { date: RELEVE.split('-').reverse().join('/') })}
      </AdminHead>

      <div className="row" style={{ gap: 8 }}>
        <Pill tone={ACCES_META === 'avance' ? 'ok' : 'warn'} dot>{ACCES_META === 'avance' ? t('Meta : accès avancé') : t('Meta : accès Standard (clients bloqués)')}</Pill>
        <Pill tone={AUDIT_TIKTOK === 'accepte' ? 'ok' : 'warn'} dot>{AUDIT_TIKTOK === 'accepte' ? t('TikTok : audit accepté') : t('TikTok : audit Direct Post en revue')}</Pill>
        <Pill tone="ok" dot>{t('Google : audit accepté')}</Pill>
      </div>

      <section className="card col" aria-labelledby="afx-code" style={{ gap: 10 }}>
        <h2 id="afx-code" className="adm-side-title">{t('Code couleur')}</h2>
        <ul className="afx-legend">
          {ETATS.map(e => (
            <li key={e}><span aria-hidden="true">{ETAT_INFO[e].emoji}</span><span>{t(ETAT_INFO[e].droits)}{ETAT_INFO[e].cm && <> · {t(ETAT_INFO[e].cm)}</>}</span></li>
          ))}
        </ul>
        <p className="tiny muted" style={{ margin: 0 }}>{t('Sous chaque case : l’état que voit un client sur la page publique, dans la vue « Aujourd’hui » et dans la vue « En cours de finalisation », avec ce qui manque encore.')}</p>
      </section>

      <section className="card card-flush" aria-labelledby="afx-tableau">
        <h2 id="afx-tableau" className="adm-cat-head">{t('Tableau')}</h2>
        <div className="table-wrap">
          <table className="data afx-table">
            <thead>
              <tr><th scope="col">{t('Fonction')}</th>{PLATEFORMES.map(pl => <th key={pl} scope="col"><span className="row-nw" style={{ gap: 6 }}><PlatformLogo platform={pl} size={16} />{PLATFORM_LABEL[pl]}</span></th>)}</tr>
            </thead>
            <tbody>
              {FONCTIONS.map(f => (
                <tr key={f.id}>
                  <th scope="row">{t(f.label)}{!f.publique && <span className="tiny muted afx-block">{t('Pas sur la page publique')}</span>}</th>
                  {PLATEFORMES.map(pl => {
                    const c = CASES[f.id][pl]
                    return (
                      <td key={pl}>
                        <span className="afx-parts">
                          {c.interne.map((x, i) => (
                            <span key={i} title={`${t(ETAT_INFO[x.etat].droits)}${ETAT_INFO[x.etat].cm ? ` · ${t(ETAT_INFO[x.etat].cm)}` : ''}`}>
                              <span aria-hidden="true">{ETAT_INFO[x.etat].emoji}</span>
                              <span className="sr-only">{t(ETAT_INFO[x.etat].droits)}</span>
                              {x.texte && <> {t(x.texte)}</>}
                            </span>
                          ))}
                          {c.ticket && <span className="adm-tag">#{c.ticket}</span>}
                        </span>
                        {c.note && <span className="small afx-block">{t(c.note)}</span>}
                        {c.technique && <span className="tiny muted afx-block">{t(c.technique)}</span>}
                        {VUES.map(vue => <Client key={vue} vue={vue} x={c[vue]} />)}
                      </td>
                    )
                  })}
                </tr>
              ))}
              <tr><th scope="row">{t('Taille vidéo max')}</th>{PLATEFORMES.map(pl => <td key={pl}>{t(INFO_PLATEFORMES[pl].taille)}</td>)}</tr>
              <tr><th scope="row">{t('Limite d’envois')}</th>{PLATEFORMES.map(pl => <td key={pl} className="small">{t(INFO_PLATEFORMES[pl].envois)}</td>)}</tr>
              <tr><th scope="row">{t('Blocage actuel')}</th>{PLATEFORMES.map(pl => <td key={pl} className="small">{t(INFO_PLATEFORMES[pl].blocage)}</td>)}</tr>
              <tr><th scope="row">{t('Résumé public')}</th>{PLATEFORMES.map(pl => (
                <td key={pl}>{VUES.map(vue => (
                  <span key={vue} className="afx-block" style={{ marginBottom: 8 }}><Client vue={vue} x={INFO_PLATEFORMES[pl][vue]} /><span className="tiny afx-block">{t(INFO_PLATEFORMES[pl][vue].resume)}</span></span>
                ))}</td>
              ))}</tr>
            </tbody>
          </table>
        </div>
      </section>

      <section className="card card-flush" aria-labelledby="afx-transverses">
        <h2 id="afx-transverses" className="adm-cat-head">{t('Sur tous les réseaux')}</h2>
        <div className="table-wrap">
          <table className="data">
            <thead><tr><th scope="col">{t('Fonction')}</th><th scope="col">{t('Ticket')}</th><th scope="col">{t('Aujourd’hui')}</th><th scope="col">{t('Finalisation')}</th></tr></thead>
            <tbody>
              {TRANSVERSES.map(x => (
                <tr key={x.id}>
                  <td>{t(x.label)}{x.note && <span className="tiny muted afx-block">{t(x.note)}</span>}</td>
                  <td>{x.ticket ? <span className="adm-tag">#{x.ticket}</span> : '—'}</td>
                  {VUES.map(vue => <td key={vue}><Etat x={x[vue]} />{x[vue].attente && <span className="tiny muted afx-block">{x[vue].attente.map(a => t(ATTENTE_LABEL[a])).join(' · ')}</span>}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card card-flush" aria-labelledby="afx-revues">
        <h2 id="afx-revues" className="adm-cat-head">{t('Dates de revue')}</h2>
        <div className="table-wrap">
          <table className="data">
            <thead><tr><th scope="col">{t('Plateforme')}</th><th scope="col">{t('Élément')}</th><th scope="col">{t('État')}</th><th scope="col">{t('Source')}</th></tr></thead>
            <tbody>
              {REVUES.map((r, i) => (
                <tr key={i}>
                  <td className="strong">{r.plateforme}</td>
                  <td>{t(r.element)}</td>
                  <td className="afx-wrap"><Pill tone={r.ok ? 'ok' : 'warn'} dot>{t(r.etat)}</Pill></td>
                  <td className="small muted">{t(r.source)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  )
}
