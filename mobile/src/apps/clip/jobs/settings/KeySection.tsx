// Réglages → « Clé Anthropic et modèles » : clé (seul son indice est réaffiché), modèle de chaque tâche, montage par
// l'IA, réflexion.
import { useState } from 'react'
import { View } from 'react-native'
import { modelShort } from '../../../../core/apps/clip/jobs/clip-home.ts'
import { t } from '../../../../lib/i18n'
import { Button, Card, Field, Row, Txt } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'
import { Pill, SwitchRow } from '../../../../ui/pill'
import { clipError, testKey } from '../../api'
import { ChoiceChip, ChoiceSeg } from '../parts/Choice'
import { MODEL_TASKS, type ModelKey } from '../parts/home-texts'
import { SaveNote, type Notice } from '../parts/SaveNote'
import type { SectionProps } from './useSettingsData'

const modelPatch = (key: ModelKey, m: string) => { const p: Partial<Record<ModelKey, string>> = {}; p[key] = m; return p }

export function KeySection({ s, save, note }: SectionProps) {
  const [key, setKey] = useState('')
  const [test, setTest] = useState<Notice | null>(null)
  const saveKey = async () => { if (await save({ anthropic_key: key.trim() }, 'key', t('Clé Anthropic enregistrée.'))) setKey('') }
  const check = async () => {
    setTest(null)
    try {
      const r = await testKey()
      setTest(r.ok ? { kind: 'ok', text: t('Clé valide : {name} répond.', { name: r.name || r.model || 'Claude' }) }
        : { kind: 'err', text: r.error || t('Clé refusée.') })
    } catch (e) { setTest({ kind: 'err', text: clipError(e) }) }
  }
  const remove = () => { setTest(null); return save({ anthropic_key: '' }, 'key', t('Clé Anthropic retirée.')) }

  return (
    <>
      <Card style={{ gap: space.md }}>
        <Txt small muted>{t('Claude lit la transcription et choisit les meilleurs moments. La clé est chiffrée sur le serveur et ne ressort jamais.')}</Txt>
        {s.has_key ? (
          <Row gap={8} wrap>
            <Pill tone="ok" dot>{t('Clé enregistrée')}</Pill>
            {s.key_hint ? <Txt small muted selectable>{s.key_hint}</Txt> : null}
          </Row>
        ) : null}
        <Field label={t('Clé Anthropic')} value={key} onChangeText={setKey} secureTextEntry autoComplete="off" autoCapitalize="none"
          autoCorrect={false} textContentType="none" placeholder={s.has_key ? t('Remplacer la clé (sk-ant-…)') : 'sk-ant-…'} />
        <Button kind="primary" title={t('Enregistrer')} disabled={!key.trim()} onPress={saveKey} />
        <SaveNote note={note('key')} />
        {s.has_key ? (
          <Row gap={8} wrap>
            <Button title={t('Tester la clé')} onPress={check} />
            <Button kind="danger" title={t('Retirer')} onPress={remove} />
          </Row>
        ) : null}
        <SaveNote note={test} />
      </Card>

      <Card style={{ gap: space.lg }}>
        {MODEL_TASKS.map(m => (
          <View key={m.key} style={{ gap: 6 }}>
            <Txt small bold>{t(m.label)}</Txt>
            <Txt size={12} muted>{t(m.hint)}</Txt>
            <Row gap={6} wrap>
              {s.models.map(x => (
                <ChoiceChip key={x} label={modelShort(x)} selected={s[m.key] === x}
                  onPress={() => { if (s[m.key] !== x) save(modelPatch(m.key, x), m.key) }} />
              ))}
            </Row>
            <SaveNote note={note(m.key)} />
          </View>
        ))}
        <Txt size={12} muted>{t('Prix en dollars par million de jetons : entrée / sortie.')}</Txt>
      </Card>

      <Card style={{ gap: space.md }}>
        <View>
          <SwitchRow label={t('Montage par l’IA pour chaque moment')} value={s.montage_auto} onChange={montage_auto => save({ montage_auto }, 'montage_auto')}
            hint={s.montage_auto
              ? t('Les moments arrivent déjà montés en calques (modifiables dans le studio). Un appel par moment.')
              : t('Cadrage simple par défaut ; « Monter ce clip avec l’IA » reste dans le studio.')} />
          <SaveNote note={note('montage_auto')} />
        </View>
        <View style={{ gap: 6 }}>
          <Txt small bold>{t('Réflexion (sélection)')}</Txt>
          <ChoiceSeg label={t('Effort de Claude')} value={s.effort} onChange={effort => { if (effort !== s.effort) save({ effort }, 'effort') }}
            options={[['low', t('Rapide')], ['medium', t('Normale')], ['high', t('Poussée')]]} />
          <SaveNote note={note('effort')} />
        </View>
      </Card>
    </>
  )
}
