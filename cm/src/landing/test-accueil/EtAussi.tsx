import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Glyph } from '../../components/Glyph'
import { PlatformLogo } from '../../components/PlatformLogo'
import { Icon } from '../../components/ui'
import { KIND_GLYPHS, POST_KIND_ORDER, kindLabel } from '../../core/post-kinds.ts'
import { t } from '../../i18n'
import './et-aussi.css'

/** Plateformes d'écoute qui relèvent le flux d'une émission (noms propres, jamais traduits). */
const ECOUTE = ['Spotify', 'Apple Podcasts', 'Deezer']

function Carte({ titre, visuel, lien, children }: { titre: string; visuel: ReactNode; lien?: { to: string; texte: string }; children: ReactNode }) {
  return (
    <li className="ta-ea-carte">
      {visuel}
      <h3>{titre}</h3>
      <p>{children}</p>
      {lien && <Link to={lien.to} className="ta-ea-lien">{lien.texte}&nbsp;→</Link>}
    </li>
  )
}

function Types() {
  return (
    <ul className="ta-ea-types" aria-label={t('Types de publication')}>
      {POST_KIND_ORDER.map(k => <li key={k}><Glyph d={KIND_GLYPHS[k]} size={16} />{t(kindLabel(k))}</li>)}
    </ul>
  )
}

function Conversation() {
  return (
    <div className="ta-ea-visuel ta-ea-chat" aria-hidden="true">
      <span className="ta-ea-bulle ta-ea-moi">{t('Comment ont marché mes vidéos cette semaine ?')}</span>
      <span className="ta-ea-bulle">{t('Ta vidéo de mardi est en tête, surtout sur YouTube.')}</span>
    </div>
  )
}

function Brouillon() {
  return (
    <div className="ta-ea-visuel ta-ea-brouillon" aria-hidden="true">
      <span className="ta-ea-vignette" />
      <span className="ta-ea-brouillon-txt">
        <small>{t('Proposés depuis le Drive')}</small>
        <b>{t('Les coulisses du tournage')}</b>
        <span className="ta-ea-actions">
          <span className="ta-ea-btn ta-ea-btn-plein"><Icon name="check" size={14} />{t('Vérifier et programmer')}</span>
          <span className="ta-ea-btn">{t('Écarter')}</span>
        </span>
      </span>
    </div>
  )
}

function Podcast() {
  return (
    <div className="ta-ea-visuel ta-ea-podcast" aria-hidden="true">
      <span className="ta-ea-episode">
        <PlatformLogo platform="podcast" size={28} />
        <span><b>{t('Nouvel épisode')}</b><small>{t('Ajouté au flux RSS')}</small></span>
      </span>
      <span className="ta-ea-ecoute">{ECOUTE.map(e => <span key={e}>{e}</span>)}</span>
    </div>
  )
}

export default function EtAussi() {
  return (
    <section className="ta-sec ta-ea" aria-labelledby="ta-ea-titre">
      <div className="ta-wrap ta-ea-in">
        <h2 id="ta-ea-titre"><span>{t('Et aussi,')}</span> <span className="ta-ea-em">{t('dans la même app.')}</span></h2>
        <ul className="ta-ea-grille">
          <Carte titre={t('Pas seulement des vidéos.')} visuel={<Types />}
                 lien={{ to: '/types-de-publication', texte: t('Voir les types de publication') }}>
            {t('{n} types de publication, et chaque réseau reçoit ceux qu’il accepte.', { n: POST_KIND_ORDER.length })}
          </Carte>
          <Carte titre={t('Ton assistant IA, branché sur ton compte.')} visuel={<Conversation />}
                 lien={{ to: '/connecteur-mcp', texte: t('Découvrir le connecteur MCP') }}>
            {t('Avec le connecteur MCP, Claude, ChatGPT ou Mistral lit ton planning et tes statistiques, et agit comme dans l’app, avec tes droits. L’accès s’ouvre compte par compte.')}
          </Carte>
          <Carte titre={t('Rien ne part sans toi.')} visuel={<Brouillon />}>
            {t('Un brouillon attend que tu le programmes. Active les brouillons automatiques sur un dossier Drive : chaque nouvelle vidéo arrive en brouillon, remplie d’après le rangement du dossier, et ne part qu’une fois validée.')}
          </Carte>
          <Carte titre={t('Ton podcast, dans le même planning.')} visuel={<Podcast />}>
            {t('Chapote CM héberge le flux RSS de ton émission : une vidéo ou un son programmé devient un épisode. Inscris le flux une fois chez Spotify, Apple Podcasts ou Deezer, ils relèvent ensuite chaque épisode tout seuls.')}
          </Carte>
        </ul>
      </div>
    </section>
  )
}
