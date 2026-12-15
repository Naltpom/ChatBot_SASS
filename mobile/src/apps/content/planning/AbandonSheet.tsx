// Question facultative posée quand on quitte la Nouvelle publication sans publier.
import type { AbandonReason } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { Button, Field, Sheet, Txt } from '../../../ui/kit'

const REASONS: [AbandonReason, string][] = [
  ['no_video', 'Ma vidéo n’était pas prête'], ['when', 'Je ne savais pas quand publier'], ['accounts', 'Un souci avec mes comptes'], ['too_complex', 'C’était trop compliqué'],
]

export function AbandonSheet({ visible, otherText, onOtherText, onAnswer }: {
  visible: boolean
  otherText: string
  onOtherText: (v: string) => void
  /** Raison choisie, ou null : « Passer » ou fermeture. */
  onAnswer: (reason: AbandonReason | null) => void
}) {
  return (
    <Sheet visible={visible} title={t('Une question rapide')} onClose={() => onAnswer(null)}>
      <Txt muted>{t('Qu’est-ce qui vous a arrêté ? Facultatif, ça nous aide à simplifier l’app.')}</Txt>
      {REASONS.map(([k, l]) => (
        <Button key={k} title={t(l)} onPress={() => onAnswer(k)} />
      ))}
      <Field label={t('Autre raison')} value={otherText} onChangeText={onOtherText} maxLength={500} placeholder={t('En quelques mots')} />
      {otherText.trim() ? <Button kind="primary" title={t('Envoyer')} onPress={() => onAnswer('other')} /> : null}
      <Button kind="ghost" title={t('Passer')} onPress={() => onAnswer(null)} />
    </Sheet>
  )
}
