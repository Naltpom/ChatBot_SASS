// Sous l'âge minimum de Chapote CM (même règle que l'app) : le compte est créé et s'ouvre à l'anniversaire. Affiché
// par /bienvenue juste après l'étape d'identité, et par la coquille du site à la place de toute page tant que le
// compte est fermé (l'API cm répond alors 403 `age_blocked`).
import type { Identity } from '../api/parcours'
import { locale, t } from '../i18n'
import { Brand, Icon } from './ui'

export function TooYoung({ id, onSignOut }: { id: Identity; onSignOut: () => void }) {
  const until = id.blocked_until ? new Date(`${id.blocked_until}T12:00:00`) : null
  return (
    <div className="col" style={{ gap: 16 }}>
      <h1>{t('Inscription réussie')}</h1>
      <p className="muted">{until
        ? t('Chapote CM est réservé aux personnes de {age} ans et plus. Votre compte est créé et s’ouvrira le {date}.', { age: id.min_age, date: until.toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' }) })
        : t('Chapote CM est réservé aux personnes de {age} ans et plus. Votre compte est créé et s’ouvrira à cet âge.', { age: id.min_age })}</p>
      <p className="small muted">{t('Une erreur sur votre date de naissance ?')} <a href="mailto:contact@chapote.fr">{t('Écrivez-nous : nous la corrigerons.')}</a></p>
      <button type="button" className="btn btn-block" onClick={onSignOut}><Icon name="logout" size={16} />{t('Se déconnecter')}</button>
    </div>
  )
}

/** Écran entier (coquille du site) : même cadre que /bienvenue. */
export function TooYoungScreen({ id, onSignOut }: { id: Identity; onSignOut: () => void }) {
  return (
    <div className="auth">
      <div className="auth-main">
        <div className="auth-top"><Brand /></div>
        <div className="auth-form"><TooYoung id={id} onSignOut={onSignOut} /></div>
      </div>
    </div>
  )
}
