// Clip Maker → Réglages, « Accès » et « Serveur » : limites des personnes qui ont Clip sans être admins de CM, outils
// et disque du serveur.
import { useState } from 'react'
import { Msg } from '../../../ui/ui'
import { Pill } from '../../../pages/admin/shared'
import { t } from '../../../lib/i18n'
import { TOOL_LABEL } from '../../../core/apps/clip/jobs/clip-jobs.ts'
import { GUEST_LIMITS, guestLimitValue } from '../../../core/apps/clip/jobs/clip-access.ts'
import type { GuestLimitKey, Settings, Status } from '../api'
import { SaveNote, SettingsCard, type Notice, type SectionProps } from './home-parts'

/** Limites enregistrées à la sortie du champ, appliquées dès la requête suivante. */
export function GuestsSection({ s, save, note }: SectionProps) {
  const saveLimit = (key: GuestLimitKey, v: number) => {
    const patch: Partial<Settings> = {}
    patch[key] = v
    return save(patch, key)
  }
  return (
    <SettingsCard id="guests" title={t('Limites des invités')}
                  lead={t('Pour chaque personne à qui l’app Clip est ouverte sans être admin de CM (Administration → Utilisateurs). Les admins n’ont aucune limite.')}>
      <div className="pc-limits">
        {GUEST_LIMITS.map(l => (
          <GuestLimitField key={`${l.key}:${s[l.key]}`} def={l} value={s[l.key]} note={note(l.key)} onSave={v => saveLimit(l.key, v)} />
        ))}
      </div>
    </SettingsCard>
  )
}

function GuestLimitField({ def, value, note, onSave }: { def: (typeof GUEST_LIMITS)[number]; value: number; note?: Notice; onSave: (v: number) => void }) {
  const [text, setText] = useState(String(value))
  const [bad, setBad] = useState(false)
  const commit = () => {
    const v = guestLimitValue(def.key, text)
    setBad(v == null)
    if (v != null && v !== value) onSave(v)
  }
  return (
    <label className="field">{t(def.label)} <span className="field-hint">{t(def.hint)}</span>
      <input className="input" type="number" inputMode="numeric" min={def.min} max={def.max} step={1} value={text} aria-invalid={bad}
             onChange={e => setText(e.target.value)} onBlur={commit} onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur() }} />
      {bad ? <span className="tiny field-err">{t('Un nombre entier de {min} à {max}.', { min: def.min, max: def.max })}</span> : <SaveNote note={note} />}
    </label>
  )
}

export function ServerSection({ status }: { status: Status | null }) {
  return (
    <SettingsCard id="server" title={t('Outils du serveur')}>
      {!status ? <span className="small muted">{t('Chargement…')}</span> : (
        <>
          <div className="row" style={{ gap: 6 }}>
            {Object.entries(status.tools).map(([k, ok]) => <Pill key={k} tone={ok ? 'ok' : 'danger'} dot>{TOOL_LABEL[k] ? t(TOOL_LABEL[k]) : k}</Pill>)}
          </div>
          {status.disk && <span className="small muted">{t('Disque : {free} Go libres sur {total} Go.', { free: status.disk.free_gb, total: status.disk.total_gb })}</span>}
          {!status.ready && <Msg kind="err">{t('Outils manquants : reconstruisez l’image de l’API (requirements.txt).')}</Msg>}
        </>
      )}
    </SettingsCard>
  )
}
