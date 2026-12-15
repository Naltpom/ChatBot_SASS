// Montage du clip par l'IA, avec une consigne facultative ; la composition reçue remplace la mise en page en cours.
import { useState } from 'react'
import { IDEAS } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { t } from '../../../../lib/i18n'
import { useChanged } from '../../../../lib/hooks'
import { Button, Chip, Field, Msg, Row, Sheet, Txt } from '../../../../ui/kit'
import type { AiSheetProps } from '../contracts'

const INSTRUCTIONS_MAX = 800

export function AiSheet({ visible, onClose, onSubmit, busy, note }: AiSheetProps) {
  const [text, setText] = useState('')
  const visibleChanged = useChanged(visible)
  if (visibleChanged && visible) setText('')
  return (
    <Sheet visible={visible} title={t('Monter ce clip avec l’IA')} onClose={onClose}
      footer={<Button kind="primary" icon="star" loading={busy} onPress={() => onSubmit(text.trim())}
        title={busy ? t('Claude regarde le moment…') : t('Monter le clip')} />}>
      <Txt small muted>{t('Claude regarde 5 images du moment, repère visages et éléments, et place les calques. Le montage actuel est remplacé ; vous pourrez tout retoucher.')}</Txt>
      <Field label={t('Consigne (facultatif)')} multiline maxLength={INSTRUCTIONS_MAX} value={text} editable={!busy}
        placeholder={t('Ex. : mets la moto en incrustation quand elle passe')} onChangeText={setText} />
      <Row wrap>
        {IDEAS.map(idea => <Chip key={idea} label={t(idea)} selected={text === t(idea)} onPress={busy ? undefined : () => setText(t(idea))} />)}
      </Row>
      {note ? <Msg kind="err">{note}</Msg> : null}
      <Txt size={12} muted>{t('Appel payant à Claude (clé Anthropic des réglages) : son coût s’affiche avec le montage reçu et compte dans les dépenses IA.')}</Txt>
    </Sheet>
  )
}
