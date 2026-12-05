// Nouvel épisode : son depuis un fichier du téléphone (son, ou vidéo de la galerie dont cm extrait le son) ou depuis
// une vidéo de la bibliothèque de l'espace ; sortie programmée, immédiate ou en brouillon. Le fichier part par morceaux
// après la création de l'épisode ; un envoi coupé reprend sur le même épisode, là où le serveur en est.
import { useRef, useState } from 'react'
import { View } from 'react-native'
import type { PodcastShow } from '../../core/podcast.ts'
import { createEpisode, uploadEpisodeFile, type PodcastEpisode } from './api'
import { EpisodeForm, FileSource, type Chosen, type EpisodeDraft } from './EpisodeForm'
import {
  afterCreate, chooseFile, episodeBody, episodeFormProblem, numberOrNull, reselectProblem, suggestedEpisodeNumber, uploadFailure,
  type EpisodeFields, type PickedFile, type UploadFailure,
} from './logic.ts'
import { fmtSize } from '../../lib/format'
import { t } from '../../lib/i18n'
import { showDialog } from '../../ui/dialog'
import { Button, Msg, Row, Sheet, Txt } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'

const HOUR_MS = 3600_000

function ProgressBar({ share }: { share: number }) {
  const { c } = useTheme()
  const n = Math.round(share * 100)
  return (
    <View style={{ gap: 4 }} accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: n }}>
      <View style={{ height: 8, borderRadius: 4, backgroundColor: c.surface2, overflow: 'hidden' }}>
        <View style={{ width: `${n}%`, height: 8, backgroundColor: c.primary }} />
      </View>
      <Txt small muted>{t('Envoi… {n} %', { n })}</Txt>
    </View>
  )
}

const added = () => t('Épisode ajouté : le son est en préparation, il entre dans le flux à son heure dès qu’il est prêt.')

function EpisodeFooter({ progress, err, busy, stopping, onStop, onClose, action }: {
  progress: number | null; err: string; busy: boolean; stopping: boolean; onStop: () => void; onClose: () => void
  action: { title: string; icon?: 'refresh'; onPress: () => void } | null
}) {
  const sending = progress !== null
  return (
    <View style={{ gap: space.sm }}>
      {sending ? <ProgressBar share={progress} /> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Row gap={space.sm}>
        {sending
          ? <Button flex kind="ghost" title={stopping ? t('Arrêt après ce morceau…') : t('Arrêter l’envoi')} onPress={onStop} disabled={stopping} />
          : <Button flex kind="ghost" title={t('Annuler')} onPress={onClose} disabled={busy} />}
        {action ? <Button flex kind="primary" icon={action.icon} title={action.title} loading={busy} onPress={action.onPress} /> : null}
      </Row>
    </View>
  )
}

/** Épisode créé dont le fichier n'est pas encore arrivé ; un fichier devenu illisible se choisit à nouveau ici. */
function CreatedView({ episode, file, reselect, busy, onPick }: {
  episode: PodcastEpisode; file: Chosen | null; reselect: boolean; busy: boolean; onPick: (p: PickedFile) => void
}) {
  return (
    <>
      <Txt bold numberOfLines={3}>{episode.title}</Txt>
      {file ? <Txt small muted numberOfLines={1}>{`${file.name} · ${fmtSize(file.size)}`}</Txt> : null}
      <Txt small muted>{t('L’épisode est créé ; il attend la fin de l’envoi du fichier pour entrer dans le flux.')}</Txt>
      {reselect ? <FileSource file={null} onPick={onPick} disabled={busy} /> : null}
    </>
  )
}

export function EpisodeSheet({ show, onClose, onDone }:
  { show: PodcastShow; onClose: (changed: boolean) => void; onDone: (msg: string) => void }) {
  const [draft, setDraft] = useState<EpisodeDraft>(() => ({
    source: 'file', file: null, assetId: null, title: '', description: '', number: suggestedEpisodeNumber(show), season: '',
    type: 'full', when: 'later', at: new Date(Date.now() + HOUR_MS),
  }))
  const set = (patch: Partial<EpisodeDraft>) => setDraft(d => ({ ...d, ...patch }))
  const { source, file, assetId } = draft
  const [created, setCreated] = useState<PodcastEpisode | null>(null)
  const [failure, setFailure] = useState<UploadFailure | null>(null)
  const [progress, setProgress] = useState<number | null>(null)
  const [stopping, setStopping] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [sheetKey, setSheetKey] = useState(0)
  const cancelled = useRef(false)
  // Fermée pendant la création, la feuille ne doit plus rien envoyer quand l'épisode revient.
  const closed = useRef(false)

  const take = (p: PickedFile) => {
    const r = chooseFile(p)
    if (r.error !== undefined) { set({ file: null }); setErr(t(r.error)); return }
    setErr('')
    set({ file: { uri: p.uri, name: r.source.file_name, size: r.source.size, kind: r.kind } })
  }

  /** Envoie le fichier ; au bout, la feuille se ferme, ou l'échec dit s'il faut reprendre ou choisir le fichier à nouveau. */
  const upload = async (ep: PodcastEpisode, f: Chosen) => {
    if (closed.current) return
    cancelled.current = false
    setStopping(false); setFailure(null); setErr('')
    setProgress(0)
    try {
      await uploadEpisodeFile(ep, f.uri, setProgress, () => cancelled.current)
      onDone(added())
    } catch (e) {
      const r = uploadFailure(e)
      if (r.kind === 'finished') { onClose(true); return }
      setFailure(r)
      setErr(r.kind === 'failed' ? r.message : t(r.text, r.kind === 'resume' ? r.vars : undefined))
    } finally { setProgress(null) }
  }

  const save = async () => {
    const fields: EpisodeFields = { title: draft.title, description: draft.description, episode_number: numberOrNull(draft.number),
      season_number: numberOrNull(draft.season), episode_type: draft.type }
    const problem = episodeFormProblem(fields, source, !!file, assetId, draft)
    if (problem) { setErr(t(problem)); return }
    setBusy(true); setErr('')
    try {
      const body = { ...episodeBody(fields, draft.when, draft.at),
        source: source === 'file' && file ? { kind: 'upload' as const, file_name: file.name, size: file.size } : { kind: 'asset' as const, id: assetId! } }
      const ep = await createEpisode(show.id, body)
      const next = afterCreate(source === 'file' && !!file, closed.current)
      if (next === 'reload') { onClose(true); return }
      if (next === 'added' || !file) { onDone(added()); return }
      setCreated(ep)
      await upload(ep, file)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  const run = async (f: Chosen) => {
    if (!created) return
    setBusy(true)
    try { await upload(created, f) } finally { setBusy(false) }
  }

  const retake = (p: PickedFile) => {
    if (!created || !file) return
    const r = chooseFile(p)
    if (r.error !== undefined) { setErr(t(r.error)); return }
    const expected = created.upload?.size ?? file.size
    const problem = reselectProblem(r.source.size, expected)
    if (problem) { setErr(t(problem, { size: fmtSize(expected) })); return }
    const f: Chosen = { uri: p.uri, name: r.source.file_name, size: r.source.size, kind: r.kind }
    set({ file: f })
    run(f)
  }

  const quit = () => { closed.current = true; cancelled.current = true; onClose(!!created) }
  // Un glissé vers le bas a déjà sorti la feuille de l'écran : la remonter (`sheetKey`) si l'envoi continue.
  const close = () => {
    if (progress === null) { quit(); return }
    showDialog(t('L’envoi s’arrête ; l’épisode attendra son fichier.'), undefined, [
      { text: t('Continuer l’envoi'), style: 'cancel', onPress: () => setSheetKey(k => k + 1) },
      { text: t('Fermer'), style: 'destructive', onPress: quit },
    ])
  }
  const stop = () => { cancelled.current = true; setStopping(true) }
  const action = !created ? { title: busy ? t('Enregistrement…') : t('Ajouter l’épisode'), onPress: save }
    : failure?.kind === 'resume' && file ? { title: t('Reprendre l’envoi'), icon: 'refresh' as const, onPress: () => run(file) }
    : null
  const footer = <EpisodeFooter progress={progress} err={err} busy={busy} stopping={stopping} onStop={stop} onClose={close} action={action} />

  if (created) {
    return (
      <Sheet key={sheetKey} visible title={t('Nouvel épisode')} onClose={close} footer={footer}>
        <CreatedView episode={created} file={file} reselect={failure?.kind === 'reselect' && progress === null} busy={busy} onPick={retake} />
      </Sheet>
    )
  }
  return (
    <Sheet key={sheetKey} visible title={t('Nouvel épisode')} onClose={close} footer={footer}>
      <EpisodeForm draft={draft} set={set} onPick={take} busy={busy} />
    </Sheet>
  )
}
