// Nouvel épisode : son depuis un fichier du téléphone (son, ou vidéo de la galerie dont cm extrait le son) ou depuis
// une vidéo de la bibliothèque de l'espace ; sortie programmée, immédiate ou en brouillon. Le fichier part par morceaux
// après la création de l'épisode ; un envoi coupé reprend sur le même épisode, là où le serveur en est.
import DateTimePicker, { DateTimePickerAndroid } from '@react-native-community/datetimepicker'
import { File } from 'expo-file-system'
import * as ImagePicker from 'expo-image-picker'
import { useRef, useState } from 'react'
import { Pressable, Platform as RNPlatform, StyleSheet, View } from 'react-native'
import { EPISODE_TYPE_LABEL, EPISODE_TYPES, type EpisodeType, type PodcastShow } from '../../core/podcast.ts'
import { getAssetsPage, type Asset } from '../../lib/api'
import { createEpisode, uploadEpisodeFile, type PodcastEpisode } from './api'
import {
  AUDIO_PICKER_TYPES, chooseFile, episodeBody, episodeFormProblem, numberOrNull, reselectProblem, suggestedEpisodeNumber,
  uploadFailure, type EpisodeFields, type PickedFile, type UploadFailure, type When,
} from './logic.ts'
import { fmtDateTime, fmtDuration, fmtSize } from '../../lib/format'
import { locale, t } from '../../lib/i18n'
import { useLoad, useSession } from '../../lib/session'
import { Button, Chip, Field, Icon, Msg, Row, Seg, Sheet, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'

const HOUR_MS = 3600_000
const ASSETS_SHOWN = 50

type Chosen = { uri: string; name: string; size: number; kind: 'audio' | 'video' }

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

/** Date et heure de sortie : sélecteur compact sur iOS, boîtes de dialogue du système ailleurs. */
function WhenField({ value, onChange }: { value: Date; onChange: (d: Date) => void }) {
  const { c, dark } = useTheme()
  const label = t('Date et heure')
  if (RNPlatform.OS === 'ios') {
    return (
      <DateTimePicker value={value} mode="datetime" display="compact" locale={locale()} minimumDate={new Date()}
        themeVariant={dark ? 'dark' : 'light'} accentColor={c.primary} accessibilityLabel={label}
        onValueChange={(_, d) => { if (d) onChange(d) }} />
    )
  }
  const open = () => DateTimePickerAndroid.open({ value, mode: 'date', minimumDate: new Date(), onValueChange: (_, day) => {
    if (!day) return
    DateTimePickerAndroid.open({ value, mode: 'time', is24Hour: true, onValueChange: (__, time) => {
      const d = new Date(day)
      d.setHours(time.getHours(), time.getMinutes(), 0, 0)
      onChange(d)
    } })
  } })
  const text = fmtDateTime(value.toISOString())
  return (
    <Pressable onPress={open} accessibilityRole="button" accessibilityLabel={`${label} : ${text}`}
      style={({ pressed }) => ({ minHeight: 48, paddingHorizontal: 12, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2,
        borderColor: c.borderStrong, backgroundColor: c.surface, flexDirection: 'row', alignItems: 'center', gap: 8, opacity: pressed ? 0.7 : 1 })}>
      <Icon name="clock" size={16} color={c.muted} />
      <View style={{ flex: 1, minWidth: 0 }}><Txt small numberOfLines={1}>{text}</Txt></View>
      <Icon name="down" size={14} color={c.muted} />
    </Pressable>
  )
}

function FileSource({ file, onPick, disabled }: { file: Chosen | null; onPick: (p: PickedFile) => void; disabled: boolean }) {
  const [err, setErr] = useState('')
  const pickAudio = async () => {
    setErr('')
    try {
      const r = await File.pickFileAsync({ mimeTypes: AUDIO_PICKER_TYPES })
      if (!r || r.canceled) return
      onPick({ uri: r.result.uri, name: r.result.name, size: r.result.size, type: r.result.type })
    } catch { setErr(t('Lecture du fichier impossible.')) }
  }
  const pickVideo = async () => {
    setErr('')
    try {
      await ImagePicker.requestMediaLibraryPermissionsAsync().catch(() => null)
      const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['videos'], allowsEditing: false, quality: 1 })
      if (r.canceled || !r.assets?.length) return
      const a = r.assets[0]
      let size = a.fileSize || 0
      if (!size) { try { size = new File(a.uri).size || 0 } catch { /* taille inconnue : refusée par chooseFile */ } }
      onPick({ uri: a.uri, name: a.fileName, size, type: a.mimeType || 'video/mp4' })
    } catch { setErr(t('Galerie indisponible')) }
  }
  return (
    <View style={{ gap: space.sm }}>
      <Txt small muted>{t('MP3 ou M4A gardés tels quels ; d’une vidéo (MP4, MOV), cm extrait le son en MP3 128 kb/s, volume harmonisé (−16 LUFS).')}</Txt>
      <Row gap={space.sm} wrap>
        <Button small icon="mic" title={t('Fichier son')} onPress={pickAudio} disabled={disabled} />
        <Button small icon="video" title={t('Vidéo de la galerie')} onPress={pickVideo} disabled={disabled} />
      </Row>
      {file ? (
        <Row gap={space.sm}>
          <Icon name={file.kind === 'audio' ? 'mic' : 'video'} size={16} />
          <View style={{ flex: 1, minWidth: 0 }}>
            <Txt small bold numberOfLines={1}>{file.name}</Txt>
            <Txt small muted>{fmtSize(file.size)}</Txt>
          </View>
        </Row>
      ) : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
    </View>
  )
}

function AssetSource({ value, onChange }: { value: number | null; onChange: (id: number) => void }) {
  const { c } = useTheme()
  const { org } = useSession()
  const assets = useLoad(() => getAssetsPage(org, { limit: ASSETS_SHOWN, sort: 'date', order: 'desc' }), [org], 'podcasts.assets')
  const items = (assets.data?.items || []).filter((a: Asset) => !a.removed)
  return (
    <View style={{ gap: space.sm }}>
      <Txt small muted>{t('cm extrait le son de la vidéo (MP3 128 kb/s, −16 LUFS).')}</Txt>
      {assets.error ? <Msg kind="err">{assets.error}</Msg> : null}
      {!assets.data && !assets.error ? <Txt small muted>{t('Chargement…')}</Txt> : null}
      {assets.data && !items.length ? <Txt small muted>{t('Aucune vidéo dans la bibliothèque de cet espace.')}</Txt> : null}
      <View accessibilityRole="radiogroup" style={{ gap: 4 }}>
        {items.map(a => {
          const on = a.id === value
          return (
            <Pressable key={a.id} onPress={() => onChange(a.id)} accessibilityRole="radio" accessibilityState={{ checked: on }}
              style={({ pressed }) => ({ minHeight: 52, paddingHorizontal: 12, paddingVertical: 6, borderRadius: radius.md, gap: space.sm,
                flexDirection: 'row', alignItems: 'center', borderWidth: StyleSheet.hairlineWidth * 2,
                borderColor: on ? c.primary : c.border, backgroundColor: on ? c.surface2 : c.surface, opacity: pressed ? 0.7 : 1 })}>
              <Icon name={on ? 'check' : 'video'} size={18} color={on ? c.primary : c.muted} />
              <View style={{ flex: 1, minWidth: 0 }}>
                <Txt small bold numberOfLines={2}>{a.title || a.name}</Txt>
                <Txt small muted numberOfLines={1}>{a.duration_sec ? fmtDuration(a.duration_sec) : a.size ? fmtSize(a.size) : a.name}</Txt>
              </View>
            </Pressable>
          )
        })}
      </View>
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
  const [source, setSource] = useState<'file' | 'asset'>('file')
  const [file, setFile] = useState<Chosen | null>(null)
  const [assetId, setAssetId] = useState<number | null>(null)
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [number, setNumber] = useState(() => suggestedEpisodeNumber(show))
  const [season, setSeason] = useState('')
  const [type, setType] = useState<EpisodeType>('full')
  const [when, setWhen] = useState<When>('later')
  const [at, setAt] = useState(() => new Date(Date.now() + HOUR_MS))
  const [created, setCreated] = useState<PodcastEpisode | null>(null)
  const [failure, setFailure] = useState<UploadFailure | null>(null)
  const [progress, setProgress] = useState<number | null>(null)
  const [stopping, setStopping] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const cancelled = useRef(false)

  const take = (p: PickedFile) => {
    const r = chooseFile(p)
    if (r.error !== undefined) { setFile(null); setErr(t(r.error)); return }
    setErr('')
    setFile({ uri: p.uri, name: r.source.file_name, size: r.source.size, kind: r.kind })
  }

  /** Envoie le fichier ; au bout, la feuille se ferme, ou l'échec dit s'il faut reprendre ou choisir le fichier à nouveau. */
  const upload = async (ep: PodcastEpisode, f: Chosen) => {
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
    const fields: EpisodeFields = { title, description, episode_number: numberOrNull(number), season_number: numberOrNull(season), episode_type: type }
    const problem = episodeFormProblem(fields, source, !!file, assetId)
    if (problem) { setErr(t(problem)); return }
    setBusy(true); setErr('')
    try {
      const body = { ...episodeBody(fields, when, at),
        source: source === 'file' && file ? { kind: 'upload' as const, file_name: file.name, size: file.size } : { kind: 'asset' as const, id: assetId! } }
      const ep = await createEpisode(show.id, body)
      if (source === 'file' && file) {
        setCreated(ep)
        await upload(ep, file)
      } else onDone(added())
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
    setFile(f)
    run(f)
  }

  const close = () => { cancelled.current = true; onClose(!!created) }
  const stop = () => { cancelled.current = true; setStopping(true) }
  const action = !created ? { title: busy ? t('Enregistrement…') : t('Ajouter l’épisode'), onPress: save }
    : failure?.kind === 'resume' && file ? { title: t('Reprendre l’envoi'), icon: 'refresh' as const, onPress: () => run(file) }
    : null
  const footer = <EpisodeFooter progress={progress} err={err} busy={busy} stopping={stopping} onStop={stop} onClose={close} action={action} />

  if (created) {
    return (
      <Sheet visible title={t('Nouvel épisode')} onClose={close} footer={footer}>
        <CreatedView episode={created} file={file} reselect={failure?.kind === 'reselect' && progress === null} busy={busy} onPick={retake} />
      </Sheet>
    )
  }
  return (
    <Sheet visible title={t('Nouvel épisode')} onClose={close} footer={footer}>
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Son de l’épisode')}</Txt>
        <Row gap={6} wrap>
          <Chip label={t('Fichier')} icon="upload" selected={source === 'file'} onPress={() => setSource('file')} />
          <Chip label={t('Vidéo de la bibliothèque')} icon="folder" selected={source === 'asset'} onPress={() => setSource('asset')} />
        </Row>
        {source === 'file'
          ? <FileSource file={file} onPick={take} disabled={busy} />
          : <AssetSource value={assetId} onChange={setAssetId} />}
      </View>
      <Field label={t('Titre')} value={title} maxLength={255} onChangeText={setTitle} />
      <Field label={t('Description')} multiline value={description} maxLength={4000} onChangeText={setDescription} />
      <Row gap={space.sm} style={{ alignItems: 'flex-start' }}>
        <Field style={{ flex: 1 }} label={t('N° d’épisode')} value={number} keyboardType="number-pad" maxLength={6} onChangeText={setNumber} />
        <Field style={{ flex: 1 }} label={t('Saison')} value={season} keyboardType="number-pad" maxLength={6} onChangeText={setSeason} />
      </Row>
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Type')}</Txt>
        <Row gap={6} wrap>
          {EPISODE_TYPES.map(x => <Chip key={x} label={t(EPISODE_TYPE_LABEL[x])} selected={type === x} onPress={() => setType(x)} />)}
        </Row>
      </View>
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Publication')}</Txt>
        <Seg label={t('Publication')} value={when} onChange={setWhen}
          options={[['later', t('Programmer')], ['now', t('Tout de suite')], ['draft', t('Brouillon')]]} />
        {when === 'later' ? <WhenField value={at} onChange={setAt} /> : null}
        <Txt small muted>{when === 'draft' ? t('Le brouillon reste hors du flux.')
          : when === 'now' ? t('L’épisode entre dans le flux dès que le son est prêt ; les plateformes le relèvent ensuite (de quelques minutes à quelques heures).')
          : t('L’épisode entre dans le flux à cette heure ; les plateformes le relèvent ensuite (de quelques minutes à quelques heures).')}</Txt>
      </View>
    </Sheet>
  )
}
