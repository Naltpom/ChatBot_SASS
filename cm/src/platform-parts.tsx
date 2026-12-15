// Morceaux d'interface propres à une plateforme, référencés par le registre du site (src/platforms.ts) : logos,
// section « Publication » de la fiche d'un compte, note des messages privés hors délai. Légers (pas de Composer ici :
// ses panneaux sont dans src/composer/, chargés seulement avec les pages qui publient).
// Logos : versions simplifiées (Threads : son « @ », Facebook : le « f » dans un rond, Podcast : un micro, LinkedIn : « in »), dessinées en SVG, lisibles
// de 12 à 32 px ; PlatformLogo.tsx pose la taille, la classe et l'accessibilité (`svg`), et l'identifiant du dégradé
// d'Instagram (`gid`, un par logo).
import type { SVGProps } from 'react'
import { setYoutubeAccount } from './lib/api'
import type { ManagedAccount } from './apps/espace/accounts/api'
import { t } from './lib/i18n'

export type LogoSvg = SVGProps<SVGSVGElement>
export type DrawLogo = (svg: LogoSvg, gid: string) => JSX.Element

export const tiktokLogo: DrawLogo = svg => (
  <svg {...svg}>
    <rect x="1.5" y="1.5" width="21" height="21" rx="6" fill="#111" />
    <path d="M13.4 5.5h2.2c.2 1.6 1.3 2.8 2.9 3v2.2c-1.1 0-2.1-.3-2.9-.9v4.7a4 4 0 1 1-4-4v2.2a1.8 1.8 0 1 0 1.8 1.8z" fill="#25F4EE" transform="translate(-.6 -.5)" />
    <path d="M13.4 5.5h2.2c.2 1.6 1.3 2.8 2.9 3v2.2c-1.1 0-2.1-.3-2.9-.9v4.7a4 4 0 1 1-4-4v2.2a1.8 1.8 0 1 0 1.8 1.8z" fill="#FE2C55" transform="translate(.6 .5)" />
    <path d="M13.4 5.5h2.2c.2 1.6 1.3 2.8 2.9 3v2.2c-1.1 0-2.1-.3-2.9-.9v4.7a4 4 0 1 1-4-4v2.2a1.8 1.8 0 1 0 1.8 1.8z" fill="#fff" />
  </svg>
)

export const youtubeLogo: DrawLogo = svg => (
  <svg {...svg}>
    <rect x="1" y="4.5" width="22" height="15" rx="4.5" fill="#FF0033" />
    <path d="M10 8.6v6.8l5.8-3.4z" fill="#fff" />
  </svg>
)

export const instagramLogo: DrawLogo = (svg, gid) => (
  <svg {...svg}>
    <defs>
      <radialGradient id={gid} cx="30%" cy="107%" r="150%">
        <stop offset="0" stopColor="#FFD776" /><stop offset=".1" stopColor="#FFD776" />
        <stop offset=".5" stopColor="#F3425F" /><stop offset="1" stopColor="#9F31E3" />
      </radialGradient>
    </defs>
    <rect x="1.5" y="1.5" width="21" height="21" rx="6" fill={`url(#${gid})`} />
    <rect x="6" y="6" width="12" height="12" rx="3.6" fill="none" stroke="#fff" strokeWidth="1.8" />
    <circle cx="12" cy="12" r="2.9" fill="none" stroke="#fff" strokeWidth="1.8" />
    <circle cx="15.9" cy="8.1" r="1" fill="#fff" />
  </svg>
)

export const threadsLogo: DrawLogo = svg => (
  <svg {...svg}>
    <rect x="1.5" y="1.5" width="21" height="21" rx="6" fill="#111" />
    <circle cx="12" cy="12" r="2.7" fill="none" stroke="#fff" strokeWidth="1.7" />
    <path d="M14.7 12v1.3a1.9 1.9 0 0 0 3.8 0V12a6.5 6.5 0 1 0-2.6 5.2" fill="none" stroke="#fff" strokeWidth="1.7" strokeLinecap="round" />
  </svg>
)

export const facebookLogo: DrawLogo = svg => (
  <svg {...svg}>
    <circle cx="12" cy="12" r="10.5" fill="#1877F2" />
    <path d="M13.3 22.4v-7.2h2.4l.4-2.8h-2.8v-1.8c0-.8.3-1.4 1.4-1.4h1.5V6.7c-.3 0-1.2-.1-2.2-.1-2.2 0-3.6 1.3-3.6 3.7v2.1H8v2.8h2.4v7.1z" fill="#fff" />
  </svg>
)

export const podcastLogo: DrawLogo = svg => (
  <svg {...svg}>
    <rect x="1.5" y="1.5" width="21" height="21" rx="6" fill="#8940FA" />
    <rect x="9.6" y="5" width="4.8" height="8.6" rx="2.4" fill="#fff" />
    <path d="M7.2 11.4a4.8 4.8 0 0 0 9.6 0M12 16.2V19" fill="none" stroke="#fff" strokeWidth="1.6" strokeLinecap="round" />
  </svg>
)

export const linkedinLogo: DrawLogo = svg => (
  <svg {...svg}>
    <rect x="1.5" y="1.5" width="21" height="21" rx="4" fill="#0A66C2" />
    <circle cx="7.6" cy="7.4" r="1.6" fill="#fff" />
    <path d="M6.2 9.9h2.8V18H6.2zM10.8 9.9h2.7v1.1c.4-.7 1.3-1.3 2.6-1.3 2.6 0 3.1 1.7 3.1 3.9V18h-2.8v-3.8c0-.9 0-2.1-1.3-2.1s-1.5 1-1.5 2V18h-2.8z" fill="#fff" />
  </svg>
)

/** Section « Publication » de la fiche d'un compte (apps/espace/accounts/AccountSheet.tsx) : ce que la fiche lui passe. */
export interface SheetPublicationProps {
  a: ManagedAccount; org: number | null; manage: boolean; working: string | null
  run: (id: string, fn: () => Promise<unknown>, ok: string) => void
}

/** TikTok : publication directe et brouillons possibles sur ce compte. */
export function TikTokSheetPublication({ a }: SheetPublicationProps) {
  return (
    <p className="small" style={{ margin: 0 }}>
      {t('Publication directe : {v}', { v: a.can_direct ? t('oui') : t('non') })} · {t('Brouillons : {v}', { v: a.can_draft ? t('oui') : t('non') })}
    </p>
  )
}

/** YouTube : la chaîne n'accepte que des œuvres du domaine public. */
export function YouTubeSheetPublication({ a, org, manage, working, run }: SheetPublicationProps) {
  return (
    <label className={`check small${manage ? '' : ' disabled'}`}>
      <input type="checkbox" checked={!!a.public_domain_only} disabled={!manage || working === 'pd'}
             onChange={e => { const v = e.target.checked; run('pd', () => setYoutubeAccount(org, a.id, { public_domain_only: v }),
               v ? t('Cette chaîne n’accepte plus que des œuvres du domaine public.') : t('Réglage « domaine public seulement » retiré.')) }} />
      <span>{t('N’accepter que le domaine public')}<br /><span className="muted tiny">{t('Refuse les vidéos marquées « Œuvre protégée » ou « Droits inconnus », pour éviter les réclamations de droits d’auteur.')}</span></span>
    </label>
  )
}

/** Messages privés : la conversation n'accepte plus de réponse (délai de 24 h dépassé). `with` : l'autre personne. */
export interface DmClosedProps { with: string | null }

export function InstagramDmClosed({ with: who }: DmClosedProps) {
  return (
    <p className="small muted" style={{ margin: 0 }}>{t('Instagram n’autorise une réponse que dans les 24 h qui suivent le dernier message de la personne.')}
      {who && <> <a href={`https://ig.me/m/${who}`} target="_blank" rel="noreferrer">{t('Écrire depuis Instagram')}</a></>}</p>
  )
}

export function FacebookDmClosed() {
  return <p className="small muted" style={{ margin: 0 }}>{t('Messenger n’autorise une réponse que dans les 24 h qui suivent le dernier message de la personne. Répondez depuis la boîte de réception de la Page.')}</p>
}
