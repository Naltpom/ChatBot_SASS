// Saisie propre au sondage, au texte long et au fil de posts Threads (choix, texte long, suites), contrôlée : la
// Nouvelle publication et la modification d'une cible du planning la partagent. La question, le texte affiché ou le
// premier post restent dans le champ de texte de l'écran.
import { Pressable, View } from 'react-native'
import { locale, t } from '../../../lib/i18n'
import { Button, Field, Icon, Row, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { threadsLength } from './compose'
import {
  addChoice, addSuite, canAddChoice, canAddSuite, canRemoveChoice, canRemoveSuite, moveSuite, removeChoice, removeSuite, setChoice,
  setLongText, setSuite, THREADS_POLL_CHOICE_COUNTER, threadsPollChoiceLength, type ThreadsKindLimits, type ThreadsKindState, type ThreadsTextKind,
} from './threads-kind'

const count = (s: string, max: number) =>
  t('{n} / {max} caractères.', { n: threadsLength(s).toLocaleString(locale()), max: max.toLocaleString(locale()) })
// Choix de sondage : Threads les compte en octets UTF-8.
const countBytes = (s: string, max: number) =>
  t(THREADS_POLL_CHOICE_COUNTER, { n: threadsPollChoiceLength(s).toLocaleString(locale()), max: max.toLocaleString(locale()) })

function IconAction({ icon, label, onPress, disabled, flip }: { icon: 'close' | 'down'; label: string; onPress: () => void; disabled: boolean; flip?: boolean }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ disabled }}
      style={{ width: 44, height: 44, alignItems: 'center', justifyContent: 'center', opacity: disabled ? 0.35 : 1 }}>
      <View style={flip ? { transform: [{ rotate: '180deg' }] } : undefined}><Icon name={icon} size={18} color={c.muted} /></View>
    </Pressable>
  )
}

export function ThreadsKindFields({ kind, value, onChange, limits, busy, shared = true }: {
  kind: ThreadsTextKind; value: ThreadsKindState; onChange: (v: ThreadsKindState) => void; limits: ThreadsKindLimits; busy: boolean
  /** Rappeler que la saisie part sur chaque compte Threads choisi (Nouvelle publication). */
  shared?: boolean
}) {
  return (
    <View style={{ gap: space.md }}>
      {kind === 'poll' ? (
        <>
          {value.choices.map((v, i) => (
            <Row key={i} gap={space.xs} style={{ alignItems: 'flex-start' }}>
              <Field label={t('Choix {n}', { n: i + 1 })} value={v} editable={!busy} onChangeText={x => onChange(setChoice(value, i, x))}
                hint={countBytes(v, limits.pollChoice)} style={{ flex: 1 }} />
              {canRemoveChoice(value, limits) ? (
                <View style={{ paddingTop: 26 }}>
                  <IconAction icon="close" label={t('Retirer le choix {n}', { n: i + 1 })} disabled={busy} onPress={() => onChange(removeChoice(value, i, limits))} />
                </View>
              ) : null}
            </Row>
          ))}
          {canAddChoice(value, limits)
            ? <Button small icon="plus" title={t('Ajouter un choix')} disabled={busy} onPress={() => onChange(addChoice(value, limits))} style={{ alignSelf: 'flex-start' }} />
            : <Txt size={12} muted>{t('Pas plus de {max} choix.', { max: limits.pollChoicesMax })}</Txt>}
        </>
      ) : null}
      {kind === 'long_text' ? (
        <Field label={t('Texte long')} value={value.longText} editable={!busy} multiline onChangeText={x => onChange(setLongText(value, x))}
          placeholder={t('Le texte long (jusqu’à {max} caractères)', { max: limits.longText.toLocaleString(locale()) })} hint={count(value.longText, limits.longText)} />
      ) : null}
      {kind === 'thread' ? (
        <>
          {value.suites.map((v, i) => (
            <View key={i} style={{ gap: 4 }}>
              <Field label={t('Suite {n}', { n: i + 1 })} value={v} editable={!busy} multiline onChangeText={x => onChange(setSuite(value, i, x))}
                placeholder={t('Le texte de cette suite')} hint={count(v, limits.text)} />
              <Row gap={0} style={{ justifyContent: 'flex-end' }}>
                <IconAction icon="down" flip label={t('Monter la suite {n}', { n: i + 1 })} disabled={busy || i === 0} onPress={() => onChange(moveSuite(value, i, -1))} />
                <IconAction icon="down" label={t('Descendre la suite {n}', { n: i + 1 })} disabled={busy || i === value.suites.length - 1} onPress={() => onChange(moveSuite(value, i, 1))} />
                <IconAction icon="close" label={t('Retirer la suite {n}', { n: i + 1 })} disabled={busy || !canRemoveSuite(value)} onPress={() => onChange(removeSuite(value, i))} />
              </Row>
            </View>
          ))}
          {canAddSuite(value, limits)
            ? <Button small icon="plus" title={t('Ajouter une suite')} disabled={busy} onPress={() => onChange(addSuite(value, limits))} style={{ alignSelf: 'flex-start' }} />
            : <Txt size={12} muted>{t('Pas plus de {max} suites.', { max: limits.thread })}</Txt>}
        </>
      ) : null}
      {shared ? <Txt size={12} muted>{t('Même saisie pour tous les comptes Threads choisis.')}</Txt> : null}
    </View>
  )
}
