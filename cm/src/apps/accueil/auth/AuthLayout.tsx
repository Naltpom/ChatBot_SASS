// Mise en page commune connexion / inscription / mot de passe oublié.
// Mobile : le formulaire seul, centré. Ordinateur : formulaire à gauche, panneau de marque à droite
// avec la démo de l'app qui se joue toute seule.
import type { ReactNode } from 'react'
import LangSwitch from '../LangSwitch'
import { Brand } from '../../../ui/ui'
import { Demo } from '../landing'
import { NetworksBanner } from '../landing'
import { t } from '../../../lib/i18n'
import { localPath } from '../public-links'

// Pages de l'app (sous le préfixe) : l'accueil de la vitrine est hors du routeur, d'où des liens <a>.
export default function AuthLayout({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="auth">
      <div className="auth-main">
        <div className="auth-top">
          <Brand href={localPath('/')} />
          <LangSwitch className="small" style={{ marginInlineStart: 'auto' }} />
          <a href={localPath('/')} className="small muted">← {t('Accueil')}</a>
        </div>
        <div className="auth-form">{children}</div>
        <p className="tiny muted" style={{ textAlign: 'center' }}>
          {t('Un seul compte pour chapote.fr, music.chapote.fr et cm.chapote.fr.')}
        </p>
      </div>
      <aside className="auth-aside" aria-hidden="true">
        <NetworksBanner />
        {aside ?? (
          <h2>{t('Planifie une fois.')}<br /><span className="em">{t('Publie partout.')}</span></h2>
        )}
        <div className="dm-frame"><Demo autoOnly /></div>
      </aside>
    </div>
  )
}

export function PasswordStrength({ value }: { value: string }) {
  let score = 0
  if (value.length >= 8) score++
  if (value.length >= 12) score++
  if (/[A-Z]/.test(value) && /[a-z]/.test(value)) score++
  if (/\d/.test(value) && /[^A-Za-z0-9]/.test(value)) score++
  const colors = ['var(--danger)', 'var(--warn)', 'var(--accent)', 'var(--ok)']
  const label = value.length < 8 ? t('Une phrase de passe, c’est encore mieux.') : t(['Faible', 'Correct', 'Bon', 'Excellent'][Math.max(0, score - 1)])
  return (
    <div className="col" style={{ gap: 6 }} aria-live="polite">
      <div className="strength">{[0, 1, 2, 3].map(i => <span key={i} style={i < score ? { background: colors[score - 1] } : undefined} />)}</div>
      <span className="field-hint">{label}</span>
    </div>
  )
}
