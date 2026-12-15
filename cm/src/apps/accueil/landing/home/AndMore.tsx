import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Glyph } from '../../../../ui/Glyph'
import { PlatformLogo } from '../../../../ui/PlatformLogo'
import { KIND_GLYPHS, POST_KIND_ORDER, kindLabel } from '../../../../core/apps/content/composer/post-kinds.ts'
import { t } from '../../../../lib/i18n'
import { localPath } from '../../public-links'
import './and-more.css'

/** Plateformes d'écoute qui relèvent le flux d'une émission (noms propres, jamais traduits). */
const ECOUTE = ['Spotify', 'Apple Podcasts', 'Deezer']

function Carte({ titre, visuel, lien, children }: { titre: string; visuel: ReactNode; lien?: { to: string; texte: string }; children: ReactNode }) {
  return (
    <li className="tr-ea-carte">
      {visuel}
      <h3>{titre}</h3>
      <p>{children}</p>
      {lien && <Link to={localPath(lien.to)} className="tr-lien">{lien.texte}&nbsp;→</Link>}
    </li>
  )
}

function Types() {
  return (
    <ul className="tr-ea-types" aria-label={t('Types de publication')}>
      {POST_KIND_ORDER.map(k => <li key={k}><Glyph d={KIND_GLYPHS[k]} size={16} />{t(kindLabel(k))}</li>)}
    </ul>
  )
}

function Conversation() {
  return (
    <div className="tr-ea-visuel tr-ea-chat" aria-hidden="true">
      <span className="tr-ea-bulle tr-ea-moi">{t('Comment ont marché mes vidéos cette semaine ?')}</span>
      <span className="tr-ea-bulle">{t('Ta vidéo de mardi est en tête, surtout sur YouTube.')}</span>
    </div>
  )
}

function Podcast() {
  return (
    <div className="tr-ea-visuel tr-ea-podcast" aria-hidden="true">
      <span className="tr-ea-episode">
        <PlatformLogo platform="podcast" size={28} />
        <span><b>{t('Nouvel épisode')}</b><small>{t('Ajouté au flux RSS')}</small></span>
      </span>
      <span className="tr-ea-ecoute">{ECOUTE.map(e => <span key={e}>{e}</span>)}</span>
    </div>
  )
}

export default function AndMore() {
  return (
    <section className="tr-sec tr-ea" aria-labelledby="tr-ea-titre">
      <div className="tr-wrap tr-ea-in">
        <h2 id="tr-ea-titre">{t('Tout part du même planning.')}</h2>
        <ul className="tr-ea-grille">
          <Carte titre={t('Ton podcast')} visuel={<Podcast />}>
            {t('Chapote CM héberge le flux RSS de ton émission : une vidéo ou un son programmé devient un épisode. Inscris le flux une fois chez Spotify, Apple Podcasts ou Deezer, ils relèvent ensuite chaque épisode tout seuls.')}
          </Carte>
          <Carte titre={t('{n} types de publication', { n: POST_KIND_ORDER.length })} visuel={<Types />}
                 lien={{ to: '/types-de-publication', texte: t('Voir les types de publication') }}>
            {t('Vidéo, image, carrousel, story, sondage, fil de posts… Chaque réseau reçoit ceux qu’il accepte, et un type qu’aucun de tes comptes ne reçoit est grisé.')}
          </Carte>
          <Carte titre={t('Ton assistant IA')} visuel={<Conversation />}
                 lien={{ to: '/connecteur-mcp', texte: t('Découvrir le connecteur') }}>
            {t('Demande à Claude, ChatGPT ou Mistral comment ont marché tes vidéos : il lit ton planning et tes statistiques, avec tes droits. Inclus pour les comptes de la bêta.')}
          </Carte>
        </ul>
      </div>
    </section>
  )
}
