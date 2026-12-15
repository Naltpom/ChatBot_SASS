// Nouvelle publication, étape 1 : réglages communs d'une vidéo (âge, droits d'auteur, IA), recopiés dans les
// réglages de chaque réseau qui les connaît.
import { StyleSheet, View } from 'react-native'
import { isRisky, RIGHTS_LABEL, RIGHTS_WARNING, type Rights } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { Chip, Field, Msg, Row, Seg, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { Check } from '../../../ui/choices'

const RIGHTS: Rights[] = ['public_domain', 'protected', 'unknown']

export function ComposeAudienceCard({ kids, onKids, rights, onRights, rightsNote, onRightsNote, ai, onAi, busy }: {
  kids: '' | 'yes' | 'no'
  onKids: (v: '' | 'yes' | 'no') => void
  rights: Rights | ''
  onRights: (v: Rights | '') => void
  rightsNote: string
  onRightsNote: (v: string) => void
  ai: boolean
  onAi: (v: boolean) => void
  busy: boolean
}) {
  const { c } = useTheme()
  return (
    <View style={{ backgroundColor: c.surface, borderRadius: radius.lg, padding: space.lg, gap: space.md, borderWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
      <View style={{ gap: 6 }}>
        <Txt small bold>{t('Limite d’âge')}</Txt>
        <Seg<'' | 'yes' | 'no'> label={t('Vidéo conçue pour les enfants')} value={kids} onChange={v => !busy && onKids(v)}
          options={[['no', t('Tout public')], ['yes', t('Pour les enfants')]]} />
        <Txt size={12} muted>{t('« Pour les enfants » : conçue avant tout pour les moins de 13 ans (YouTube le demande à chaque vidéo).')}</Txt>
      </View>
      <View style={{ gap: 6, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingTop: space.md }}>
        <Txt small bold>{t('Droits d’auteur')}</Txt>
        <Txt size={12} muted>{t('La vidéo reprend-elle une œuvre (musique, chorégraphie, extrait) ?')}</Txt>
        <Row wrap>
          {RIGHTS.map(r => (
            <Chip key={r} label={t(RIGHTS_LABEL[r])} selected={rights === r} onPress={busy ? undefined : () => onRights(rights === r ? '' : r)} />
          ))}
        </Row>
        {isRisky(rights || null) ? <Msg kind="warn">{t(RIGHTS_WARNING)}</Msg> : null}
        {rights ? <Field value={rightsNote} onChangeText={onRightsNote} maxLength={300} editable={!busy}
          placeholder={t('Note (ex. reprise — Wicked, Stephen Schwartz)')} accessibilityLabel={t('Note sur les droits')} /> : null}
      </View>
      <View style={{ borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingTop: space.md }}>
        <Check label={t('Contenu généré ou modifié par IA')} checked={ai} disabled={busy} onChange={onAi}
          hint={t('Une personne, un lieu ou un événement réaliste créé ou modifié (IA comprise). Signalé à YouTube et TikTok.')} />
      </View>
    </View>
  )
}
