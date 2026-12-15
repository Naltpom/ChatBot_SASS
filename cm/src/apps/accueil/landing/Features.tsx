// Page publique /fonctionnalites (user story 51) : ce que Chapote CM sait publier, réseau par réseau, et le comparatif
// daté avec 11 outils de programmation. Mise en page de la maquette Claude Design (Main.dc.html), avec les classes et
// variables du site (styles.css, apps/accueil/landing/landing.css, apps/accueil/landing/features.css).
// PRÉ-RENDUE au build (src/prerender.tsx, scripts/prerender.mjs) dans la vue « Aujourd'hui », affichée par défaut.
// Ne jamais mentir : « Aujourd'hui » = ce qu'une personne de la bêta peut faire maintenant (vue `beta`) ; « En cours de
// finalisation » = ce qui sera ouvert quand les validations en cours seront passées et les développements en cours
// finis, sans date promise. Toutes les données viennent de core/apps/accueil/landing/features.ts (copie de shared/cm-core/, source
// unique partagée avec /admin/fonctionnalites) : aucun état n'est écrit ici.
import { useEffect, useState, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import LangSwitch from '../LangSwitch'
import { BrandMark } from '../../../ui/ui'
import { PLATFORM_LABEL } from '../../../lib/api.ts'
import { useSession } from '../../../lib/session'
import {
  AFFICHAGES, AFFICHAGE_LABEL, CASES, CONCURRENTS, INFO_PLATEFORMES, PLATEFORMES, RELEVE, TRANSVERSES,
  affichage, comparatif, fonctionsPubliques, statutCm, validationsDe, vueSelon, type Affichage, type Case, type VueClient,
  type VuePublique,
} from '../../../core/apps/accueil/landing/features.ts'
import { POST_KINDS_PAGE } from '../../../core/socle/post-kinds-page.ts'
import { sectionPath } from '../guides'
import { getLang, t } from '../../../lib/i18n'
import { localPath } from '../public-links'
import { useAfterHydration } from '../../../hydration'
import './landing.css'
import './features.css'

const dateReleve = () => new Date(`${RELEVE}T12:00:00`).toLocaleDateString(getLang() === 'en' ? 'en-GB' : 'fr-FR', { day: 'numeric', month: 'long', year: 'numeric' })

/** Pastille d'état : point de couleur + libellé (libellés de la maquette, core/apps/accueil/landing/features.ts → AFFICHAGE_LABEL). */
function Pastille({ a, label, grande }: { a: Affichage; label?: string; grande?: boolean }) {
  return <span className={`fx-chip fx-${a}${grande ? ' fx-chip-l' : ''}`}><i aria-hidden="true" />{label ? t(label) : t(AFFICHAGE_LABEL[a])}</span>
}

/** Note d'une case : celle de la vue, sinon la validation attendue (vue « Aujourd'hui »), sinon les limites. */
function noteDe(c: Case, x: VueClient): string | undefined {
  if (x.note) return t(x.note)
  if (x.acces === 'bientot') { const v = validationsDe(x); if (v.length) return v.map(s => t(s)).join(' · ') }
  return c.note ? t(c.note) : undefined
}

export default function Features() {
  const { launchStatus } = useSession()
  const beta = launchStatus ? !launchStatus.available : false
  const [choix, setVue] = useState<VuePublique | null>(null)
  // Vue de l'adresse (#finalisation) lue après la reprise du HTML pré-rendu, qui montre la vue « Aujourd'hui ».
  const deLAdresse = useAfterHydration((): VuePublique => (window.location.hash === '#finalisation' ? 'finalisation' : 'beta'), 'beta')
  const vue = choix ?? deLAdresse
  useEffect(() => {
    // Même titre que le pré-rendu (scripts/prerender.mjs → META).
    document.title = t('Fonctionnalités de Chapote CM : TikTok, YouTube, Instagram, Threads et Facebook')
    window.scrollTo(0, 0)
  }, [])
  const choisir = (v: VuePublique) => {
    setVue(v)
    try { window.history.replaceState(null, '', v === 'finalisation' ? '#finalisation' : window.location.pathname) } catch { /* sans historique */ }
  }
  const fonctions = fonctionsPubliques()
  const lignes = comparatif(vue)
  const date = dateReleve()
  const cta = beta ? t('Rejoindre la bêta privée') : t('Planifier mes vidéos gratuitement')

  return (
    <div className="lp fx">
      <a className="lp-skip" href="#contenu">{t('Aller au contenu')}</a>
      <header className="lp-top">
        <div className="lp-wrap lp-top-row">
          <Link to={localPath('/')} className="lp-brand" aria-label={t('Chapote CM, accueil')}><BrandMark size={32} /><span>Chapote CM</span></Link>
          <nav className="lp-nav fx-nav" aria-label={t('Sections')}>
            <Link to={localPath('/fonctionnalites')} aria-current="page">{t('Fonctionnalités')}</Link>
            <Link to={localPath('/vision')}>{t('Vision')}</Link>
          </nav>
          <Link to={localPath('/connexion')} className="lp-login">{t('Se connecter')}</Link>
          <LangSwitch />
        </div>
      </header>

      <main id="contenu">
        <section className="fx-hero" aria-labelledby="fx-titre">
          <div className="fx-wrap fx-hero-in">
            <div className="fx-hero-text">
              <p className="fx-kicker">{t('Fonctionnalités')}</p>
              <h1 id="fx-titre">{t('Ce que Chapote CM publie, réseau par réseau')}</h1>
              <p className="fx-lead">{t('Une seule programmation pour TikTok, YouTube, Instagram, Threads et Facebook. Rien n’est enjolivé : la vue « Aujourd’hui » montre ce que vous pouvez faire dès maintenant, « En cours de finalisation » ce qui arrive quand les validations des plateformes et nos derniers développements seront terminés.')}</p>
            </div>
            <div className="fx-hero-side">
              <div className="fx-seg" role="group" aria-label={t('Choisir la vue')}>
                <button type="button" aria-pressed={vue === 'beta'} onClick={() => choisir('beta')}>{t('Aujourd’hui')}</button>
                <button type="button" aria-pressed={vue === 'finalisation'} onClick={() => choisir('finalisation')}>{t('En cours de finalisation')}</button>
              </div>
              <p className="fx-view-note" aria-live="polite">{vue === 'beta'
                ? t('Ce que vous pouvez faire dès aujourd’hui avec un compte Chapote CM.')
                : t('Ce qui sera disponible une fois les validations de TikTok et Google obtenues et nos développements en cours terminés. Sans date promise.')}</p>
            </div>
          </div>
        </section>

        <section className="fx-wrap fx-block" aria-label={t('Réseau par réseau')}>
          <ul className="fx-cards">
            {PLATEFORMES.map(pl => {
              const i = vueSelon(INFO_PLATEFORMES[pl], vue, pl)
              return (
                <li key={pl} className="fx-card">
                  <span className="fx-card-name"><i aria-hidden="true" style={{ '--pf': `var(--${pl})` } as CSSProperties} /><strong>{PLATFORM_LABEL[pl]}</strong></span>
                  <Pastille a={affichage(i)} label={i.etiquette} grande />
                  <span className="fx-card-detail">{t(i.resume)}</span>
                </li>
              )
            })}
          </ul>
        </section>

        <section className="fx-wrap fx-block" aria-labelledby="fx-grille-titre">
          <h2 id="fx-grille-titre" className="sr-only">{t('Fonction par fonction')}</h2>
          <ul className="fx-legend" aria-label={t('Légende')}>
            {AFFICHAGES.map(a => <li key={a}><span className={`fx-dot fx-${a}`} aria-hidden="true" />{t(AFFICHAGE_LABEL[a])}</li>)}
          </ul>
          <div className="fx-gridbox" role="region" aria-labelledby="fx-grille-titre" tabIndex={0}>
            <table>
              <caption className="sr-only">{vue === 'beta' ? t('Fonctions par réseau, aujourd’hui') : t('Fonctions par réseau, en cours de finalisation')}</caption>
              <thead>
                <tr><th scope="col" className="fx-col-f">{t('Fonction')}</th>{PLATEFORMES.map(pl => <th key={pl} scope="col">{PLATFORM_LABEL[pl]}</th>)}</tr>
              </thead>
              <tbody>
                {fonctions.map(f => (
                  <tr key={f.id}>
                    <th scope="row">{t(f.label)}{f.aide && <span className="fx-hint">{t(f.aide)}</span>}</th>
                    {PLATEFORMES.map(pl => {
                      const c = CASES[f.id][pl]
                      const x = vueSelon(c, vue, pl)
                      const note = noteDe(c, x)
                      return <td key={pl}><Pastille a={affichage(x)} />{note && <span className="fx-cell-note">{note}</span>}</td>
                    })}
                  </tr>
                ))}
                {TRANSVERSES.map(x => (
                  <tr key={x.id} className="fx-all">
                    <th scope="row">{t(x.label)}<span className="fx-hint">{t('Tous les réseaux')}</span></th>
                    <td colSpan={PLATEFORMES.length}>
                      <Pastille a={affichage(vueSelon(x, vue))} />
                      {x.note && <span className="fx-cell-note">{t(x.note)}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="fx-wrap fx-block fx-compare" aria-labelledby="fx-cmp-titre">
          <h2 id="fx-cmp-titre">{t('Face aux autres outils, sans enjoliver')}</h2>
          <p className="fx-sub">{t('Relevé des pages publiques de 11 outils de programmation ({outils}) le {date}. Une fonction non documentée publiquement compte comme « non prouvée », pas comme absente.', { outils: CONCURRENTS.join(', '), date })}</p>
          <div className="fx-cols">
            <div className="fx-col fx-col-ahead">
              <h3>{t('Ce que Chapote CM fait et que peu d’outils font')}</h3>
              <p className="fx-col-sub">{t('Nombre d’outils sur 11 qui le prouvent sur leurs pages.')}</p>
              {lignes.filter(c => c.sens === 'avance').map(c => (
                <div key={c.id} className="fx-item fx-item-ahead">
                  <span className="fx-count" aria-label={t('{n} outils sur 11', { n: c.outils ?? 0 })}>{c.outils}<small aria-hidden="true">/11</small></span>
                  <div>
                    <strong>{t(c.titre)}</strong>
                    <span className="fx-item-detail">{t(c.preuve)}</span>
                    <Sources c={c} />
                    <Pastille a={affichage(statutCm(c, vue))} />
                  </div>
                </div>
              ))}
              <p className="fx-col-foot"><Link to={sectionPath('alternative', getLang())}>{t('Comparatifs détaillés, outil par outil')} →</Link></p>
            </div>
            <div className="fx-col fx-col-behind">
              <h3>{t('Ce que d’autres font et pas encore Chapote CM')}</h3>
              <p className="fx-col-sub">{t('On vous le dit plutôt que de le cacher.')}</p>
              {lignes.filter(c => c.sens !== 'avance').map(c => (
                <div key={c.id} className="fx-item">
                  <strong>{t(c.titre)}</strong>
                  <span className="fx-item-detail">{t(c.preuve)}</span>
                  <Sources c={c} />
                  <Pastille a={affichage(statutCm(c, vue))} />
                </div>
              ))}
              <p className="fx-col-foot"><Link to={localPath('/vision')}>{t('Les réseaux qui arrivent : notre ordre de priorité')} →</Link></p>
            </div>
          </div>
        </section>

        <section className="fx-wrap fx-block fx-end" aria-labelledby="fx-fin">
          <div className="fx-cta">
            <div>
              <h2 id="fx-fin">{t('Une vidéo, tous vos comptes, un seul planning')}</h2>
              <p>{t('Vos vidéos rangées dans votre Google Drive, vos chiffres au même endroit. Et vos retours décident de ce qui arrive ensuite.')}</p>
            </div>
            <Link to={localPath('/inscription')} className="lp-cta">{cta}</Link>
          </div>
          <p className="fx-sources">{t('Sources : documentation des API de TikTok, YouTube, Instagram, Threads et Facebook ; consoles développeur des plateformes ; pages publiques des outils cités, lues le {date}. Mise à jour : {date}.', { date })}</p>
          <nav className="fx-foot" aria-label={t('Légal')}>
            <LangSwitch />
            <Link to={localPath('/')}>{t('Accueil')}</Link>
            <Link to={localPath('/vision')}>{t('Notre vision')}</Link>
            <Link to={localPath('/connecteur-mcp')}>{t('Connecteur MCP pour assistants IA')}</Link>
            <Link to={localPath(POST_KINDS_PAGE)}>{t('Types de publication et règles par réseau')}</Link>
            <Link to={sectionPath('guide', getLang())}>{t('Guides')}</Link>
            <Link to={localPath('/avis')}>{t('Donner mon avis')}</Link>
            <Link to={localPath('/privacy')}>{t('Confidentialité')}</Link>
            <Link to={localPath('/terms')}>{t('Conditions d’utilisation')}</Link>
            <Link to={localPath('/mentions-legales')}>{t('Mentions légales')}</Link>
          </nav>
        </section>
      </main>
    </div>
  )
}

/** Liens des pages qui prouvent une ligne du comparatif. */
function Sources({ c }: { c: { sources: readonly { nom: string; url: string }[] } }) {
  return (
    <span className="fx-src">{t('Sources :')} {c.sources.map((s, i) => (
      <span key={s.url}>{i > 0 && ' · '}<a href={s.url} target="_blank" rel="noopener noreferrer nofollow">{t(s.nom)}</a></span>
    ))}</span>
  )
}
