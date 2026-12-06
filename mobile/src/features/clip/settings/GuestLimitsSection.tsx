// Réglages → « Limites des invités » : limites des personnes qui ont Clip sans être admins de CM, enregistrées à la
// sortie de chaque champ et appliquées par l'API dès la requête suivante.
import { useState, type ReactNode } from 'react'
import { GUEST_LIMITS, guestLimitValue } from '../../../core/clip-access.ts'
import type { GuestLimitKey, Settings } from '../../../core/clip.ts'
import { t } from '../../../lib/i18n'
import { Card, Field, H2, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import type { SaveSettings } from './SettingsTab'

type LimitDef = (typeof GUEST_LIMITS)[number]

export function GuestLimitsSection({ s, save, notice }: { s: Settings; save: SaveSettings; notice: ReactNode }) {
  const saveLimit = (key: GuestLimitKey, v: number) => {
    const patch: Partial<Settings> = {}
    patch[key] = v
    return save(patch)
  }
  return (
    <Card style={{ gap: space.md }}>
      <H2>{t('Limites des invités')}</H2>
      <Txt small muted>
        {t('Pour chaque personne à qui l’app Clip est ouverte sans être admin de CM (Administration → Utilisateurs). Les admins n’ont aucune limite.')}
      </Txt>
      {GUEST_LIMITS.map(l => (
        <LimitField key={`${l.key}:${s[l.key]}`} def={l} value={s[l.key]} onSave={v => { saveLimit(l.key, v) }} />
      ))}
      {notice}
    </Card>
  )
}

/** Remonté par sa clé quand la valeur du serveur change : le champ repart alors de cette valeur. */
function LimitField({ def, value, onSave }: { def: LimitDef; value: number; onSave(v: number): void }) {
  const [text, setText] = useState(String(value))
  const [bad, setBad] = useState(false)
  const commit = () => {
    const v = guestLimitValue(def.key, text)
    setBad(v == null)
    if (v != null && v !== value) onSave(v)
  }
  return (
    <Field label={t(def.label)} value={text} onChangeText={setText} onEndEditing={commit} keyboardType="number-pad" returnKeyType="done"
      maxLength={String(def.max).length} hint={t(def.hint)}
      error={bad ? t('Un nombre entier de {min} à {max}.', { min: def.min, max: def.max }) : null} />
  )
}
