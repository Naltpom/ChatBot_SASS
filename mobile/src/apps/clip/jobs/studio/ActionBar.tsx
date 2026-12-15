// Actions du clip affiché : fichiers, programmation et « Modifier » pour un clip créé ; validation, montage par l'IA et
// suppression pour un brouillon ; « Tout valider tel quel » ; pastille et ligne d'état de publication du clip (vers le
// Planning de l'app).
import { router } from 'expo-router'
import { useState } from 'react'
import { Pressable, View } from 'react-native'
import type { Clip, DraftClip, Job } from '../../../../core/apps/clip/jobs/clip.ts'
import { payload } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { publicationLine, publicationPill, publicationShown } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { locale, t } from '../../../../lib/i18n'
import { openHref } from '../../../../lib/nav-logic'
import { showDialog } from '../../../../ui/dialog'
import { Button, Icon, Row, Txt } from '../../../../ui/kit'
import { space, useTheme } from '../../../../ui/theme'
import { Pill } from '../../../../ui/pill'
import { ClipFileButtons } from '../parts/ClipFileButtons'
import { clipError, finalize, reopenReview, validateClip } from '../../api'

export interface ActionBarProps {
  job: Job; clip: Clip; readOnly: boolean; locked: boolean; draftCount: number
  /** Tous les clips du studio au moment de l'appel. */
  payloads(): DraftClip[]
  onJob(j: Job): void
  /** Clip validé : `j` est la réponse du serveur. */
  onValidated(j: Job): void
  onReopened(): void
  onRemove(): void
  onAi(): void
  onSchedule(): void
  onError(message: string): void
}

type Busy = '' | 'validate' | 'all' | 'reopen'

export function ActionBar(p: ActionBarProps) {
  const { c } = useTheme()
  const { job, clip, readOnly, locked } = p
  const [busy, setBusy] = useState<Busy>('')

  const act = async (kind: Busy, fn: () => Promise<void>) => {
    setBusy(kind); p.onError('')
    try { await fn() } catch (e) { p.onError(clipError(e)) } finally { setBusy('') }
  }
  const validate = () => act('validate', async () => {
    const j = await validateClip(job.id, clip.id, payload(clip), p.payloads())
    p.onJob(j)
    p.onValidated(j)
  })
  const validateAll = () => showDialog(
    t('Tout valider tel quel'),
    t('Valider et créer les {n} clips restants tels quels ?', { n: p.draftCount }),
    [
      { text: t('Tout créer'), onPress: () => { act('all', async () => p.onJob(await finalize(job.id, p.payloads()))) } },
      { text: t('Annuler'), style: 'cancel' },
    ])
  const reopen = () => act('reopen', async () => { p.onJob(await reopenReview(job.id)); p.onReopened() })
  const remove = () => showDialog(
    t('Supprimer le clip'),
    t('Supprimer le clip « {title} » ?', { title: clip.title || t('Moment') }),
    [{ text: t('Supprimer'), style: 'destructive', onPress: p.onRemove }, { text: t('Garder'), style: 'cancel' }])

  const pill = publicationShown(clip) && clip.publication ? publicationPill(clip.publication) : null
  const line = publicationLine(clip.publication)
  const lineColor = line?.tone === 'danger' ? c.danger : c.primary

  const removeBtn = <Button small kind="danger" icon="trash" onPress={remove} accessibilityLabel={t('Supprimer le clip')} />
  let bar = null
  if (clip.status === 'done') {
    bar = (
      <View style={{ gap: space.sm }}>
        <ClipFileButtons jobId={job.id} clip={clip} />
        <Row wrap>
          <Button small icon="calendar" title={t('Programmer')} onPress={p.onSchedule} />
          {readOnly
            ? <Button small icon="edit" title={t('Modifier')} onPress={reopen} disabled={!!busy} loading={busy === 'reopen'} />
            : removeBtn}
        </Row>
      </View>
    )
  } else if (locked) {
    bar = <Txt small muted>{t('Création en cours : passez au clip suivant, il sera prêt ici.')}</Txt>
  } else if (!readOnly) {
    bar = (
      <Row wrap>
        {removeBtn}
        <Button small icon="star" title={t('Monter avec l’IA')} onPress={p.onAi} />
        <Button small kind="primary" icon="check" flex onPress={validate} disabled={!!busy} loading={busy === 'validate'}
          title={clip.status === 'error' ? t('Réessayer') : t('Valider ce clip')} />
      </Row>
    )
  }

  return (
    <View style={{ gap: space.sm }}>
      {bar}
      {clip.status === 'error' && clip.error ? <Txt small color={c.danger}>{clip.error}</Txt> : null}
      {pill ? <Pill tone={pill.tone} dot>{t(pill.text, pill.vars)}</Pill> : null}
      {line ? (
        <Pressable onPress={() => openHref(router, '/', false)} accessibilityRole="link" style={{ alignSelf: 'flex-start' }}>
          <Row gap={6}>
            <Icon name="calendar" size={15} color={lineColor} />
            <Txt small color={lineColor}>{t(line.text, line.at ? { ...line.vars, date: fmtDate(line.at) } : line.vars)}</Txt>
          </Row>
        </Pressable>
      ) : null}
      {!readOnly && p.draftCount > 1 ? (
        <Button small kind="ghost" title={busy === 'all' ? t('Envoi…') : t('Tout valider tel quel ({n} clips)', { n: p.draftCount })}
          onPress={validateAll} disabled={!!busy} style={{ alignSelf: 'flex-start' }} />
      ) : null}
    </View>
  )
}

const fmtDate = (at: string): string =>
  new Date(at).toLocaleString(locale(), { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
