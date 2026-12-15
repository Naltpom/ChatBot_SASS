// Cible YouTube dans la fiche de publication : format (Short ou vidéo), avancement de l'envoi, lien vers YouTube Studio,
// sous-titres (listés avec leur état et retirables : l'ajout d'un fichier se fait sur le site), état des playlists et du
// premier commentaire, miniature d'une vidéo longue, remplacement de la vidéo avant la sortie, « Dépublier » après, et saisie du format, des
// textes, de la visibilité et des réglages, figés selon l'envoi et la sortie.
import { useState } from 'react'
import { Pressable, View } from 'react-native'
import { deleteCaptions, patchTarget, uploadPostVideo, type Target } from '../../../lib/api'
import { fmtDateTime } from '../../../lib/format'
import { locale, t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { uploadCover } from '../../../lib/upload'
import { isRotationCancelled } from '../../../core/socle/storage.ts'
import {
  YT_CATEGORIES, YT_DESCRIPTION_MAX_BYTES, YT_NOTIFY_FROZEN_HINT, YT_TITLE_MAX, YT_UPLOAD_STEP_TEXT, chosenFormat, formatChoices, fromApi,
  defaults, onlineEditable, toApi, visibilityChoices, youtubeProblems, type YouTubeFormatChoice, type YouTubeItemStatus, type YouTubeOpts, type YouTubeVisibility,
} from '../../../core/socle/youtube.ts'
import { Button, Field, Icon, Msg, Row, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { askRotation } from '../../espace/settings'
import { pickCoverFile, pickVideoFile } from './compose-pickers'
import { openLink } from '../../../ui/open-link'
import { YouTubeFormatField } from './Panels'
import { Check } from '../../../ui/choices'
import { DateParts } from './DateParts'
import { Choice } from './ui'
import { YouTubeStudioFields } from './YouTubeStudioFields'
import { ApplyOthers, useApplyOthers } from './ApplyOthers'
import {
  UNPUBLISH_PATCH, studioFieldsShown, timeProblem, youtubeEditProblems, youtubeEditStart, youtubeTargetPatch, youtubeTargetView, type YouTubeTargetView,
} from '../../../core/apps/content/composer/youtube-target.ts'

type Ask = { title: string; message: string; ok: string; destructive?: boolean }
type Act = (fn: () => Promise<unknown>, ask?: Ask) => Promise<void>

export function YouTubeTargetEdit({ item, targets, duration, video, canEdit, editing, onEdit, onSaved, busy, act }: {
  item: Target; targets: Target[]; duration: number | null | undefined; video: boolean; canEdit: boolean
  /** Saisie ouverte (tenue par la carte, qui retient la fiche tant qu'elle l'est). */
  editing: boolean; onEdit: (v: boolean) => void
  /** Saisie enregistrée : lignes du report sur les autres plateformes. */
  onSaved: (applied: string[]) => void
  busy: boolean; act: Act
}) {
  const { config } = useSession()
  const view = youtubeTargetView(item, { targets, duration, config, canEdit, video })
  const choice = formatChoices(duration, config)
  if (editing) {
    return <EditForm item={item} view={view} choice={choice} targets={targets}
      onDone={onSaved} onCancel={() => onEdit(false)} />
  }
  return (
    <View style={{ gap: space.md }}>
      {video ? <Txt small muted>{t('Format : {format}', { format: chosenFormat(fromApi(item.options || {}).format, choice) === 'long' ? t('Vidéo') : t('Short') })}</Txt> : null}
      <UploadStep view={view} />
      {view.studio ? <StudioLink url={view.studio} /> : null}
      <Captions item={item} view={view} busy={busy} act={act} canAdd={canEdit && !!config?.features?.youtube_captions} />
      <PlaylistsState view={view} />
      <Actions item={item} view={view} busy={busy} act={act} onEdit={() => onEdit(true)} />
    </View>
  )
}

function UploadStep({ view }: { view: YouTubeTargetView }) {
  const { c } = useTheme()
  if (!view.step) return null
  return (
    <View accessibilityLiveRegion="polite">
      <Row gap={6}>
        <Icon name={view.step === 'published' ? 'check' : 'clock'} size={16} color={view.step === 'published' ? c.ok : c.muted} />
        <Txt small style={{ flex: 1 }}>{t(YT_UPLOAD_STEP_TEXT[view.step], { date: fmtDateTime(view.releaseAt) })}</Txt>
      </Row>
    </View>
  )
}

function StudioLink({ url }: { url: string }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={() => openLink(url)} accessibilityRole="link"
      style={{ minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 6, alignSelf: 'flex-start' }}>
      <Txt bold color={c.accent}>{t('Ouvrir dans YouTube Studio')}</Txt><Icon name="external" size={16} color={c.accent} />
    </Pressable>
  )
}

/** État d'une piste, d'une playlist ou du premier commentaire, avec le message de YouTube ou de cm. */
function ItemState({ status }: { status: YouTubeItemStatus }) {
  const { c } = useTheme()
  const color = { ok: c.ok, muted: c.muted, warn: c.warn, danger: c.danger }[status.tone]
  return <Txt size={12} color={color}>{status.detail ? `${t(status.label)} · ${t(status.detail)}` : t(status.label)}</Txt>
}

function PlaylistsState({ view }: { view: YouTubeTargetView }) {
  return (
    <>
      {view.playlists.length ? (
        <View style={{ gap: space.sm }}>
          <Txt small bold>{t('Playlists')}</Txt>
          {view.playlists.map(p => (
            <View key={p.key}>
              <Txt small numberOfLines={1}>{p.name}</Txt>
              <ItemState status={p.status} />
            </View>
          ))}
        </View>
      ) : null}
      {view.firstComment ? (
        <View>
          <Txt small bold>{t('Premier commentaire')}</Txt>
          <ItemState status={view.firstComment} />
        </View>
      ) : null}
    </>
  )
}

function Captions({ item, view, busy, act, canAdd }: { item: Target; view: YouTubeTargetView; busy: boolean; act: Act; canAdd: boolean }) {
  if (!view.captions.length) return canAdd ? <Txt size={12} muted>{t('Ajout de sous-titres depuis cm.chapote.fr (fichier .srt ou .vtt).')}</Txt> : null
  return (
    <View style={{ gap: space.sm }}>
      <Txt small bold>{t('Sous-titres')}</Txt>
      {view.captions.map(cap => (
        <Row key={cap.language} gap={space.sm} style={{ alignItems: 'center' }}>
          <View style={{ flex: 1 }}>
            <Txt small>{cap.name ? t('{language} · {name}', { language: cap.language, name: cap.name }) : cap.language}</Txt>
            <ItemState status={cap.status} />
          </View>
          {view.actions.removeCaptions ? (
            <Button small kind="ghost" title={t('Retirer')} disabled={busy} accessibilityLabel={t('Retirer les sous-titres {language}', { language: cap.language })}
              onPress={() => act(() => deleteCaptions(item.id, cap.language), {
                title: t('Retirer ces sous-titres ?'), message: t('Les sous-titres {language} sont supprimés de la vidéo YouTube.', { language: cap.language }),
                ok: t('Retirer'), destructive: true,
              })} />
          ) : null}
        </Row>
      ))}
      {canAdd ? <Txt size={12} muted>{t('Ajout de sous-titres depuis cm.chapote.fr (fichier .srt ou .vtt).')}</Txt> : null}
    </View>
  )
}

function Actions({ item, view, busy, act, onEdit }: { item: Target; view: YouTubeTargetView; busy: boolean; act: Act; onEdit: () => void }) {
  const [progress, setProgress] = useState<number | null>(null)
  const a = view.actions
  const thumbnail = async () => {
    const cover = await pickCoverFile()
    if (cover) await act(() => uploadCover(item.post_id, cover.uri, cover.mime))
  }
  const replace = async () => {
    const file = await pickVideoFile()
    if (!file) return
    await act(async () => {
      try { await uploadPostVideo(item.post_id, file, { replace: true, ask: askRotation, onProgress: p => setProgress(Math.round(p * 100)) }) }
      catch (e) { if (!isRotationCancelled(e)) throw e }
      finally { setProgress(null) }
    }, { title: t('Remplacer la vidéo ?'), message: t('« {name} » remplace la vidéo de la publication sur toutes ses plateformes. Textes et réglages sont gardés.', { name: file.name }), ok: t('Remplacer') })
  }
  if (!a.thumbnail && !a.replaceVideo && !a.unpublish && !(a.edit && view.released)) return null
  return (
    <View style={{ gap: space.sm }}>
      <Row gap={8} wrap>
        {a.edit && view.released ? <Button small icon="edit" title={t('Modifier')} disabled={busy} onPress={onEdit} /> : null}
        {a.thumbnail ? <Button small icon="upload" title={t('Changer la miniature')} disabled={busy} onPress={thumbnail} /> : null}
        {a.replaceVideo ? <Button small icon="video" title={t('Remplacer la vidéo')} disabled={busy} onPress={replace} /> : null}
      </Row>
      {a.thumbnail ? <Txt size={12} muted>{t('Image 16:9 (1280 × 720 conseillé), JPEG ou PNG. Même image que la couverture Instagram de la publication.')}</Txt> : null}
      {progress != null ? (
        <View accessibilityLiveRegion="polite"><Txt small muted>{t('Envoi de la vidéo : {n} %', { n: progress.toLocaleString(locale()) })}</Txt></View>
      ) : null}
      {a.unpublish ? (
        <View style={{ alignItems: 'flex-end' }}>
          <Button small kind="danger" title={t('Dépublier')} disabled={busy}
            onPress={() => act(() => patchTarget(item.id, UNPUBLISH_PATCH), {
              title: t('Dépublier la vidéo ?'), message: t('Elle passe en privée sur YouTube : seule la chaîne la voit. Changez sa visibilité pour la republier.'),
              ok: t('Dépublier'), destructive: true,
            })} />
        </View>
      ) : null}
    </View>
  )
}

function EditForm({ item, view, choice, targets, onDone, onCancel }: {
  item: Target; view: YouTubeTargetView; choice: YouTubeFormatChoice; targets: readonly Target[]
  onDone: (applied: string[]) => void; onCancel: () => void
}) {
  const { config } = useSession()
  const [from] = useState(() => new Date(item.scheduled_at))
  const [start] = useState(() => youtubeEditStart(item, o => fromApi(o, defaults())))
  const [o, setO] = useState(start)
  const [when, setWhen] = useState(from)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (p: Partial<YouTubeOpts>) => setO(x => ({ ...x, ...p }))
  const problems = youtubeEditProblems(o, when, config, youtubeProblems)
  const apply = useApplyOthers(item.id, targets)
  const save = async () => {
    const late = view.released ? null : timeProblem(from, when, Date.now())
    if (late) { setErr(t(late)); return }
    const body = youtubeTargetPatch(start, o, { released: view.released, uploaded: view.uploaded, from, when }, toApi)
    if (!body) { onCancel(); return }
    setBusy(true); setErr('')
    try { onDone(await apply.save(body)) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <View style={{ gap: space.md }}>
      {view.released ? null : <DateParts label={t('Nouvelle heure')} value={when} onChange={setWhen} />}
      <MainFields o={o} set={set} busy={busy} released={view.released} uploaded={view.uploaded} choice={choice} />
      <YouTubeStudioFields o={o} busy={busy} set={set} {...studioFieldsShown(config, view.released)} />
      <ApplyOthers state={apply} busy={busy} />
      {problems.length ? <Msg kind="err">{problems.map(p => t(p)).join(' ')}</Msg> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Row gap={8}>
        <Button small title={t('Annuler')} onPress={onCancel} />
        <Button small kind="primary" title={t('Enregistrer')} loading={busy} disabled={problems.length > 0} onPress={save} />
      </Row>
    </View>
  )
}

function MainFields({ o, set, busy, released, uploaded, choice }: {
  o: YouTubeOpts; set: (p: Partial<YouTubeOpts>) => void; busy: boolean; released: boolean; uploaded: boolean; choice: YouTubeFormatChoice
}) {
  const notifyFrozen = !onlineEditable('notify_subscribers', released, uploaded)
  const formatFrozen = !onlineEditable('format', released, uploaded)
  return (
    <>
      <YouTubeFormatField format={o.format} choice={choice} disabled={busy || formatFrozen} hint={formatFrozen ? YT_NOTIFY_FROZEN_HINT : undefined}
        onChange={format => set({ format })} />
      <Field label={t('Titre YouTube')} value={o.title} maxLength={YT_TITLE_MAX} editable={!busy} onChangeText={v => set({ title: v })}
        hint={`${o.title.length} / ${YT_TITLE_MAX}`} />
      <Field label={t('Description YouTube')} value={o.description} editable={!busy} multiline onChangeText={v => set({ description: v })}
        maxLength={YT_DESCRIPTION_MAX_BYTES} hint={t('Vide : texte commun de la publication.')} />
      <Field label={t('Mots-clés')} value={o.tags} editable={!busy} onChangeText={v => set({ tags: v })} hint={t('Séparés par des virgules.')} autoCapitalize="none" />
      <Choice label={t('Visibilité')} value={o.visibility} disabled={busy} onChange={v => set({ visibility: v })}
        options={visibilityChoices(released).map(([v, l]) => [v, t(l)] as [YouTubeVisibility, string])} />
      {o.visibility === 'scheduled' ? <Txt size={12} muted>{t('Publique à l’heure prévue, privée sur YouTube jusque-là.')}</Txt> : null}
      <Choice label={t('Catégorie')} value={o.category} disabled={busy} onChange={v => set({ category: v })} options={YT_CATEGORIES.map(([v, l]) => [v, t(l)] as [string, string])} />
      <Choice label={t('Conçue pour les enfants ? (obligatoire)')} value={o.kids} disabled={busy} onChange={v => set({ kids: v })} options={[['yes', t('Oui')], ['no', t('Non')]]} />
      <Check label={t('Contenu modifié ou synthétique réaliste')} hint={t('Une personne, un lieu ou un événement réaliste créé ou modifié (IA comprise).')}
        checked={o.synthetic} disabled={busy} onChange={v => set({ synthetic: v })} />
      <Check label={t('Prévenir les abonnés')} checked={o.notify} disabled={busy || notifyFrozen} onChange={v => set({ notify: v })}
        hint={notifyFrozen ? t(YT_NOTIFY_FROZEN_HINT) : undefined} />
    </>
  )
}
