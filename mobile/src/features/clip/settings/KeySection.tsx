// Réglages de Claude : clé Anthropic (seul son indice est réaffiché), modèles par usage, montage automatique, réflexion.
import { useState, type ReactNode } from 'react'
import { View } from 'react-native'
import { modelOption, type Settings } from '../../../core/clip.ts'
import { t } from '../../../lib/i18n'
import { Button, Card, Chip, Field, H2, Msg, Row, Seg, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { Pill, SwitchRow } from '../../admin/ui'
import { clipError, testKey } from '../api'
import type { SaveSettings } from './SettingsTab'

type ModelField = 'model' | 'model_suggest' | 'model_montage' | 'model_review'
const modelPatch = (field: ModelField, m: string): Partial<Settings> => { const p: Partial<Settings> = {}; p[field] = m; return p }

const modelFields = (): [ModelField, string, string][] => [
  ['model', t('Modèle : sélection des meilleurs moments'), t('Lit toute la transcription : la qualité compte, Opus par défaut.')],
  ['model_suggest', t('Modèle : idées de consignes et textes par plateforme'), t('Petites tâches (titre, description, légendes) : Haiku suffit et coûte ~40 fois moins.')],
  ['model_montage', t('Modèle : montage par calques'), t('Regarde 5 images de chaque moment et place les calques (tête, jeu, objet suivi) : Sonnet par défaut.')],
  ['model_review', t('Modèle : réglages choisis par l’IA, relecture et miniature'), t('Regarde des images de la vidéo et des clips rendus (« Clips + montage ») : Sonnet par défaut.')],
]

export function KeySection({ s, save, notice }: { s: Settings; save: SaveSettings; notice: ReactNode }) {
  const [key, setKey] = useState('')
  const [test, setTest] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)

  const saveKey = async () => { if (await save({ anthropic_key: key.trim() }, t('Clé Anthropic enregistrée.'))) setKey('') }
  const check = async () => {
    setTest(null)
    try {
      const r = await testKey()
      setTest(r.ok ? { kind: 'ok', text: t('Clé valide : {name} répond.', { name: r.name || r.model || 'Claude' }) }
        : { kind: 'err', text: r.error || t('Clé refusée.') })
    } catch (e) { setTest({ kind: 'err', text: clipError(e) }) }
  }
  const remove = () => { setTest(null); return save({ anthropic_key: '' }, t('Clé Anthropic retirée.')) }

  return (
    <Card style={{ gap: space.md }}>
      <H2>{t('Clé Anthropic')}</H2>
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
      {s.has_key ? (
        <Row gap={8} wrap>
          <Button small title={t('Tester la clé')} onPress={check} />
          <Button small kind="danger" title={t('Retirer')} onPress={remove} />
        </Row>
      ) : null}
      {test ? <Msg kind={test.kind}>{test.text}</Msg> : null}

      {modelFields().map(([field, label, hint]) => (
        <View key={field} style={{ gap: 6 }}>
          <Txt small bold>{label}</Txt>
          <Txt size={12} muted>{hint}</Txt>
          <Row gap={6} wrap>
            {s.models.map(m => (
              <Chip key={m} label={t(modelOption(m))} selected={s[field] === m} onPress={() => { if (s[field] !== m) save(modelPatch(field, m)) }} />
            ))}
          </Row>
        </View>
      ))}

      <SwitchRow label={t('Montage par l’IA pour chaque moment')} value={s.montage_auto} onChange={montage_auto => save({ montage_auto })}
        hint={s.montage_auto
          ? t('Les moments arrivent déjà montés en calques (modifiables dans le studio). Un appel par moment.')
          : t('Cadrage simple par défaut ; « Monter ce clip avec l’IA » reste dans le studio.')} />
      <View style={{ gap: 6 }}>
        <Txt small bold>{t('Réflexion (sélection)')}</Txt>
        <Seg label={t('Effort de Claude')} value={s.effort} onChange={effort => { if (effort !== s.effort) save({ effort }) }}
          options={[['low', t('Rapide')], ['medium', t('Normale')], ['high', t('Poussée')]]} />
      </View>
      {notice}
    </Card>
  )
}
