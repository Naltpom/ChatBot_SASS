// Carte d'une plateforme dans la fiche de publication : état, ce qui diffère du commun, lien, chiffres,
// actions (changer l'heure ou le texte, modifier un brouillon, publier maintenant, annuler, réessayer) et « publier soi-même » (textes à
// copier + « Publié » avec le lien) : brouillon TikTok, publication ratée, ou prévue. Une émission de podcast ne se
// publie pas à la main (cm sert lui-même son flux) : ni « publier soi-même », ni textes à copier ; une cible ratée se
// relance. Fichier retiré du stockage : « Publier maintenant » et « Relancer » grisés, avec leur motif. YouTube :
// avancement de l'envoi, YouTube Studio, sous-titres et saisie complète (YouTubeTargetEdit) quand le serveur l'annonce.
import * as Clipboard from 'expo-clipboard'
import * as Haptics from 'expo-haptics'
import { useState } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import {
  cancelTarget, fixLink, markPublished, publishNow, publishedByHand, resendDraft, retryTarget, tiktokVideo, PLATFORM_LABEL, type CalendarItem, type Target,
} from '../../../lib/api'
import { fmtDateTime, num } from '../../../lib/format'
import { locale, t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { confirmationOf, planningActions, shownMetrics, type PlanningSubject } from '../../../core/socle/planning-actions.ts'
import type { MediaRemovedState } from '../../../core/socle/post-preview.ts'
import { Button, Field, Icon, Msg, PlatformLogo, Row, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { STATE_LABEL, stateOf, type TargetItem } from './calendar'
import { PAUSED_LABEL, pausedRights } from '../../../core/socle/networks.ts'
import { apiUrl, useAuthHeaders } from './media'
import { openLink } from '../../../ui/open-link'
import { Image } from 'expo-image'
import { diffsOf, editableText, editMultiline, editOpen, linkOk, LINK_EXAMPLE, manualTexts, targetEditMode, targetTextPatch, threadsKindEditOf } from './sheet'
import { threadsLength } from './compose'
import { ThreadsKindFields } from './ThreadsKindFields'
import { THREADS_CAPTION, threadsKindFromOptions, threadsKindLimits, threadsKindPatch, threadsKindProblemTexts } from './threads-kind'
import { DateParts } from './DateParts'
import { useEditOpen } from './editing'
import { isOAuth } from '../../../lib/platforms'
import { showDialog } from '../../../ui/dialog'
import { YouTubeTargetEdit } from './YouTubeTargetEdit'
import { ApplyOthers, useApplyOthers } from './ApplyOthers'
import { downloadFile, galleryAccess, storeFile } from './save'

/** Demande une confirmation (bouton `ok` / « Non », ou `cancel` s'il est donné, déjà traduit). */
export const confirm = (title: string, message: string, ok: string, destructive = false, cancel?: string) =>
  new Promise<boolean>(resolve => showDialog(title, message, [
    { text: cancel ?? t('Non'), style: 'cancel', onPress: () => resolve(false) },
    { text: ok, style: destructive ? 'destructive' : 'default', onPress: () => resolve(true) },
  ], { cancelable: true, onDismiss: () => resolve(false) }))

type Act = (fn: () => Promise<unknown>, ask?: { title: string; message: string; ok: string; destructive?: boolean }) => Promise<void>

/** Confirmation de « Publier maintenant » pour une seule cible : la même phrase par nature que le menu du planning
 *  (« L’image part tout de suite sur Threads. Impossible de l’annuler ensuite. »). */
function publishNowAsk(item: TargetItem, kind: string | null | undefined) {
  const subject: PlanningSubject = { postId: item.post_id, kind: kind ?? 'video', targets: [item] }
  const a = planningActions(subject, { canEdit: true }).find(x => x.id === 'publishNow')
  const c = a ? confirmationOf(a, subject, t) : null
  return c ? { title: c.title, message: c.message, ok: c.confirmLabel } : { title: t('Publier maintenant ?'), message: '', ok: t('Publier') }
}

export function PlatformCard({ item, common, open, onToggle, onChanged, canEdit, targets = [], trial, kind, removed, duration }: {
  item: CalendarItem; common: string; open: boolean; onToggle: () => void; onChanged: () => void; canEdit: boolean; targets?: Target[]
  /** Reel d'essai Instagram : numéro de la version parmi celles du post. */
  trial?: { n: number; total: number }
  /** Nature de la publication (Post.kind ; absente : vidéo) : phrases de confirmation et de « publier soi-même ». */
  kind?: string | null
  /** Fichier de la publication retiré du stockage (mediaRemovedState). */
  removed?: MediaRemovedState | null
  /** Durée de la vidéo (s) : miniature choisie pour une vidéo YouTube longue. */
  duration?: number | null
}) {
  const { c } = useTheme()
  const { config } = useSession()
  const headers = useAuthHeaders()
  const st = stateOf(item)
  const inbox = item.kind === 'target' && item.status === 'INBOX'
  // À publier à la main (publication programmée coupée pour la plateforme, Administration → Diffusion) : la fiche
  // s'ouvre sur « Publier moi-même » (textes à copier, « Publié dans l'app »), comme un brouillon TikTok.
  const byHand = item.kind === 'target' && item.status === 'MANUAL'
  const draft = item.kind === 'target' && item.status === 'DRAFT'
  const paused = item.kind === 'target' ? pausedRights(item, item.post_kind) : null
  const handPublishable = isOAuth(item.platform)
  const [editing, setEditing] = useState(false)
  const [applied, setApplied] = useState<string[]>([])
  const startEdit = (on: boolean) => { if (on) setApplied([]); setEditing(on) }
  const saved = (lines: string[]) => { setApplied(lines); setEditing(false); onChanged() }
  const [manual, setManual] = useState(false)
  const [linkEdit, setLinkEdit] = useState(false)
  useEditOpen(editOpen(open, editing, linkEdit))
  // Cible publiée derrière la carte (vidéo relevée : retrouvée dans la publication) : son lien se corrige.
  const published = item.kind === 'target' ? (item.status === 'PUBLISHED' ? item : null)
    : targets.find(x => x.status === 'PUBLISHED' && x.platform === item.platform && x.account_id === item.account_id && x.external_id === item.external_id) || null
  // Cible YouTube de la carte, ou celle d'une vidéo relevée retrouvée dans la publication.
  const youtube = item.platform !== 'youtube' ? null : item.kind === 'target' ? item : published
  const youtubeEdit = !!youtube && config?.features?.youtube_edit === true && (youtube.status === 'SCHEDULED' || youtube.status === 'PUBLISHED')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const act: Act = async (fn, ask) => {
    if (ask && !(await confirm(ask.title, ask.message, ask.ok, ask.destructive))) return
    setErr(''); setBusy(true)
    try { await fn(); Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {}); onChanged() }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const diffs = diffsOf(item, common)
  const when = item.kind === 'target' ? (item.published_at || item.scheduled_at) : item.at
  const stateColor = inbox || byHand ? c.warn : st === 'failed' ? c.danger : st === 'done' ? c.ok : c.muted
  const name = PLATFORM_LABEL[item.platform]
  const sub = t(inbox ? '{account} · brouillon envoyé {date}' : byHand ? '{account} · à publier depuis {date}' : draft ? '{account} · brouillon'
    : st === 'planned' ? '{account} · prévue {date}' : '{account} · publiée {date}',
    { account: item.account_name || name, date: fmtDateTime(when) })
  const url = item.url
  const stateText = inbox ? t('À publier dans l’app') : byHand ? t('À publier à la main') : draft ? t('Brouillon')
    : paused ? t(PAUSED_LABEL) : t(STATE_LABEL[st])
  return (
    <View style={{ backgroundColor: c.surface, borderRadius: radius.lg, borderWidth: st === 'failed' ? 1.5 : StyleSheet.hairlineWidth * 2,
      borderColor: st === 'failed' ? c.danger : c.border, overflow: 'hidden' }}>
      <Pressable onPress={onToggle} accessibilityRole="button" accessibilityState={{ expanded: open }}
        accessibilityLabel={`${name}${trial ? `, ${t('Reel d’essai · version {n}/{total}', trial)}` : ''}, ${sub}, ${stateText}`}
        style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md, minHeight: 60, opacity: pressed ? 0.7 : 1 })}>
        {trial && item.kind === 'target' ? (
          <View style={{ width: 36, height: 52, borderRadius: 8, overflow: 'hidden', backgroundColor: c.surface2 }}>
            {headers ? <Image source={{ uri: apiUrl(`/api/cm/posts/${item.post_id}/thumbnail`, null), headers }} style={{ flex: 1 }} contentFit="cover" accessible={false} /> : null}
            <View style={{ position: 'absolute', right: 2, bottom: 2 }}><PlatformLogo platform={item.platform} size={14} /></View>
          </View>
        ) : <PlatformLogo platform={item.platform} size={26} />}
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt bold>{name}</Txt>
          {trial ? <Txt small bold color={c.accent}>{t('Reel d’essai · version {n}/{total}', trial)}</Txt> : null}
          <Txt small muted numberOfLines={1}>{sub}</Txt>
        </View>
        <Txt small bold color={stateColor} style={{ maxWidth: 110, textAlign: 'right' }}>{stateText}</Txt>
        <View style={{ transform: [{ rotate: open ? '180deg' : '0deg' }] }}><Icon name="down" size={18} color={c.muted} /></View>
      </Pressable>
      {item.kind === 'target' && item.status === 'FAILED' && item.error_message
        ? <Txt small color={c.danger} style={{ paddingHorizontal: space.md, paddingBottom: space.md }}>{item.error_message}</Txt> : null}
      {paused
        ? <Txt small color={c.warn} style={{ paddingHorizontal: space.md, paddingBottom: space.md }}>
            {t(paused.text, { network: paused.network, nature: paused.nature ? t(paused.nature) : '' })}
          </Txt> : null}
      {open ? (
        <View style={{ paddingHorizontal: space.md, paddingBottom: space.md, gap: space.md }}>
          {item.kind === 'target' && item.notice ? <Msg>{item.notice}</Msg> : null}
          {url ? (
            <Pressable onPress={() => openLink(url)} accessibilityRole="link" accessibilityLabel={t('Voir sur {name}', { name })}
              style={{ minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 6, alignSelf: 'flex-start' }}>
              <Txt bold color={c.accent}>{t('Voir sur {name}', { name })}</Txt><Icon name="external" size={16} color={c.accent} />
            </Pressable>
          ) : null}
          {published && canEdit ? (linkEdit
            ? <LinkEdit target={published} busy={busy} act={act} onDone={() => setLinkEdit(false)} video={!kind || kind === 'video'} />
            : <Pressable onPress={() => setLinkEdit(true)} disabled={busy} accessibilityRole="button"
                style={{ minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 6, alignSelf: 'flex-start' }}>
                <Icon name="edit" size={16} color={c.accent} /><Txt bold color={c.accent}>{published.url ? t('Modifier le lien') : t('Ajouter le lien')}</Txt>
              </Pressable>) : null}
          {diffs.length ? (
            <View style={{ gap: space.sm }}>
              {diffs.map(([k, v]) => (
                <View key={k} style={{ gap: 2 }}>
                  <Txt small muted>{t(k)}</Txt>
                  <Txt small numberOfLines={4} selectable>{t(v)}</Txt>
                </View>
              ))}
            </View>
          ) : item.kind === 'target' && !inbox ? <Txt small muted>{t('Rien de propre à {name} : texte commun.', { name })}</Txt> : null}
          {item.kind === 'target' && item.platform === 'tiktok' && item.options?.mode !== 'draft' && item.options?.cover_image
            ? <TikTokCoverDownload postId={item.post_id} title={name} /> : null}
          {item.kind === 'video' ? (
            // Chiffres que l'API relève pour cette plateforme (Facebook : ni partages ni enregistrements) ; vues et
            // j'aime pas encore connus : « — » ; commentaires, partages, enregistrements pas encore relevés : masqués.
            <Row gap={14} wrap>
              {shownMetrics(item.platform, item, config?.stats_metrics?.[item.platform]).map(m => (
                <Txt key={m.metric} small><Txt small bold>{num(m.value)}</Txt> {t(m.label)}</Txt>
              ))}
            </Row>
          ) : null}
          {err ? <Msg kind="err">{err}</Msg> : null}
          {applied.length > 0 ? <Msg kind="ok">{applied.join('\n')}</Msg> : null}
          {youtube ? <YouTubeTargetEdit item={youtube} targets={targets} duration={duration} video={!kind || kind === 'video'} canEdit={canEdit}
            editing={editing && youtubeEdit} onEdit={startEdit} onSaved={saved} busy={busy} act={act} /> : null}
          {item.kind === 'target' && editing && !youtubeEdit
            ? <EditInline item={item} kind={kind} targets={targets} onDone={saved} onCancel={() => setEditing(false)} />
            : null}
          {item.kind === 'target' && !editing && handPublishable && (inbox || byHand || item.status === 'FAILED' || (item.status === 'SCHEDULED' && manual))
            ? <ManualBox item={item as TargetItem} common={common} busy={busy} act={act} canEdit={canEdit} video={!kind || kind === 'video'}
                onClose={item.status === 'SCHEDULED' ? () => setManual(false) : undefined} /> : null}
          {item.kind === 'target' && canEdit && !editing && !inbox ? (
            <Row gap={8} wrap>
              {item.status === 'SCHEDULED' ? <Button small icon="clock" title={t('Changer l’heure ou le texte')} disabled={busy} onPress={() => startEdit(true)} /> : null}
              {targetEditMode(item) === 'draft' && (editableText(item) || threadsKindEditOf(item, kind))
                ? <Button small icon="edit" title={t('Modifier')} disabled={busy} onPress={() => startEdit(true)} /> : null}
              {item.status === 'SCHEDULED' ? (
                <Button small icon="bolt" title={t('Publier maintenant')} disabled={busy || !!removed}
                  onPress={() => act(() => publishNow(item.id), publishNowAsk(item, kind))} />
              ) : null}
              {item.status === 'SCHEDULED' && !manual && handPublishable ? <Button small icon="copy" title={t('Publier moi-même')} disabled={busy} onPress={() => setManual(true)} /> : null}
              {item.can_retry ? <Button small kind="primary" icon="refresh" title={t('Relancer')} disabled={busy || !!removed} onPress={() => act(() => retryTarget(item.id))} /> : null}
            </Row>
          ) : null}
          {item.kind === 'target' && canEdit && !editing && !inbox && removed && (item.status === 'SCHEDULED' || item.can_retry)
            ? <Txt small muted>{t(item.status === 'SCHEDULED' ? removed.blocked.publishNow : removed.blocked.retry)}</Txt> : null}
          {item.kind === 'target' && canEdit && !editing && byHand && item.can_cancel ? (
            <View style={{ alignItems: 'flex-end', marginTop: space.sm }}>
              <Button small kind="danger" title={t('Retirer du planning')} disabled={busy}
                onPress={() => act(() => cancelTarget(item.id), { title: t('Retirer du planning ?'), message: t('Elle ne sera plus proposée à publier sur {name}.', { name }), ok: t('Retirer'), destructive: true })} />
            </View>
          ) : null}
          {item.kind === 'target' && canEdit && !editing && !inbox && item.can_edit ? (
            // Action destructive à l'écart des actions principales (loi de Fitts) : plus petite, seule, en rouge.
            <View style={{ alignItems: 'flex-end', marginTop: space.sm }}>
              <Button small kind="danger" title={t('Annuler cette publication')} disabled={busy}
                onPress={() => act(() => cancelTarget(item.id), { title: t('Annuler la publication ?'), message: t('Elle ne partira pas sur {name}.', { name }), ok: t('Annuler la publication'), destructive: true })} />
            </View>
          ) : null}
        </View>
      ) : null}
    </View>
  )
}

/** Publier soi-même : textes à copier, « Publié » (lien facultatif). Brouillon TikTok : aussi « Renvoyer le brouillon ».
 *  Pour une publication ratée (ouverte d'office) ou prévue (repliée derrière « Publier moi-même »). */
function ManualBox({ item, common, busy, act, canEdit, onClose, video = true }: { item: TargetItem; common: string; busy: boolean; act: Act; canEdit: boolean; onClose?: () => void
  /** Publication vidéo (sinon image, texte, carrousel : textes neutres). */
  video?: boolean }) {
  const { c } = useTheme()
  const inbox = item.status === 'INBOX'
  const name = PLATFORM_LABEL[item.platform]
  const texts = manualTexts(item, common)
  const [copied, setCopied] = useState<string | null>(null)
  const [asking, setAsking] = useState(false)
  useEditOpen(asking)
  const [link, setLink] = useState('')
  const copy = async (k: string, v: string) => {
    try { await Clipboard.setStringAsync(v); Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {}); setCopied(k); setTimeout(() => setCopied(null), 2000) }
    catch { /* presse-papiers indisponible */ }
  }
  const ok = linkOk(item.platform, link)
  const done = (url?: string) => inbox ? markPublished(item.id, url) : publishedByHand(item.id, url)
  return (
    <View style={{ gap: space.md }}>
      {item.status === 'MANUAL' && video
        ? <Txt small>{t('C’est l’heure : téléchargez la vidéo et la miniature (bouton Télécharger sous l’aperçu), copiez le texte, publiez dans {name}, puis revenez ici.', { name })}</Txt>
        : inbox
        ? <Txt small>{t('La vidéo est dans vos brouillons TikTok,')} <Txt small bold>{t('sans légende')}</Txt>{t(' : ouvrez l’app, collez la légende, publiez, puis revenez ici.')}</Txt>
        : <Txt small>{video ? t('Copiez le texte, publiez la vidéo vous-même dans {name}, puis revenez ici.', { name })
            : t('Copiez le texte, publiez vous-même dans {name}, puis revenez ici.', { name })}</Txt>}
      {texts.map(([k, v]) => (
        <View key={k} style={{ gap: 6 }}>
          <Txt small muted>{t(k)}</Txt>
          <View style={{ backgroundColor: c.bg, borderRadius: radius.sm, padding: space.md }}><Txt small selectable>{v}</Txt></View>
          <Button small icon={copied === k ? 'check' : 'copy'} title={copied === k ? t('Copié') : t('Copier')} onPress={() => copy(k, v)}
            accessibilityLabel={t('Copier : {what}', { what: t(k) })} style={{ alignSelf: 'flex-start' }} />
        </View>
      ))}
      {!canEdit ? null : asking ? (
        <View style={{ gap: space.sm }}>
          <Field label={video ? t('Lien de la vidéo {name} (facultatif)', { name }) : t('Lien de la publication {name} (facultatif)', { name })} value={link} onChangeText={setLink} keyboardType="url" autoCapitalize="none" autoCorrect={false}
            placeholder={LINK_EXAMPLE[item.platform] ?? 'https://…'} error={ok ? null : t('Collez un lien {name} (ou laissez vide).', { name })} />
          <Row gap={8}>
            <Button small kind="primary" icon="check" title={t('Marquer publiée')} disabled={busy || !ok} onPress={() => act(() => done(link.trim() || undefined))} />
            <Button small kind="ghost" title={t('Annuler')} onPress={() => setAsking(false)} />
          </Row>
        </View>
      ) : (
        <View style={{ gap: space.sm }}>
          <Row gap={8} wrap>
            <Button small kind="primary" icon="check" title={t('Publié dans l’app')} disabled={busy} onPress={() => setAsking(true)} />
            {inbox ? <Button small icon="refresh" title={t('Renvoyer le brouillon')} disabled={busy}
              onPress={() => act(() => resendDraft(item.id), { title: t('Renvoyer le brouillon ?'), message: t('À faire seulement si le brouillon a été supprimé dans TikTok.'), ok: t('Renvoyer') })} /> : null}
            {onClose ? <Button small kind="ghost" title={t('Fermer')} onPress={onClose} /> : null}
          </Row>
          <Txt size={12} muted>{inbox
            ? t('« Publié dans l’app » : collez le lien de la vidéo si vous l’avez. « Renvoyer » : si le brouillon a été supprimé dans TikTok.')
            : item.status === 'SCHEDULED'
              ? t('« Publié dans l’app » : collez le lien si vous l’avez. La publication prévue est alors retirée, rien ne partira en double.')
              : video ? t('« Publié dans l’app » : collez le lien de la vidéo si vous l’avez.')
                : t('« Publié dans l’app » : collez le lien de la publication si vous l’avez.')}</Txt>
        </View>
      )}
    </View>
  )
}

/** Lien d'une publication publiée, corrigé ou retiré (vide). */
function LinkEdit({ target, busy, act, onDone, video = true }: { target: Target; busy: boolean; act: Act; onDone: () => void; video?: boolean }) {
  const name = PLATFORM_LABEL[target.platform]
  const [link, setLink] = useState(target.url || '')
  const ok = linkOk(target.platform, link)
  const save = () => act(async () => { await fixLink(target.id, link.trim()); onDone() })   // erreur : le champ reste ouvert
  return (
    <View style={{ gap: space.sm }}>
      <Field label={video ? t('Lien de la vidéo {name} (vide pour le retirer)', { name }) : t('Lien de la publication {name} (vide pour le retirer)', { name })} value={link} onChangeText={setLink} keyboardType="url" autoCapitalize="none" autoCorrect={false}
        placeholder={LINK_EXAMPLE[target.platform] ?? 'https://…'} error={ok ? null : t('Collez un lien {name} (ou laissez vide).', { name })} autoFocus />
      <Row gap={8}>
        <Button small kind="primary" icon="check" title={t('Enregistrer le lien')} disabled={busy || !ok}
          onPress={save} />
        <Button small kind="ghost" title={t('Annuler')} onPress={onDone} />
      </Row>
    </View>
  )
}

// Hors du composant : react-hooks/purity refuse Date.now() dans son corps.
const isPast = (d: Date) => d.getTime() < Date.now() - 60000

function EditInline({ item, kind, targets, onDone, onCancel }: {
  item: TargetItem; kind?: string | null; targets: readonly Target[]; onDone: (applied: string[]) => void; onCancel: () => void
}) {
  const { config } = useSession()
  const draft = targetEditMode(item) === 'draft'
  const [when, setWhen] = useState(() => new Date(item.scheduled_at))
  const edit = editableText(item)
  const [text, setText] = useState<string>(edit ? String(item.options?.[edit.key] ?? '') : '')
  // Sondage, texte long ou fil Threads : choix, texte long ou suites modifiables avec le texte, mêmes limites qu'à la création.
  const tkind = threadsKindEditOf(item, kind)
  const limits = threadsKindLimits(config)
  const [threads, setThreads] = useState(() => threadsKindFromOptions(item.options, limits))
  const problems = tkind ? threadsKindProblemTexts(tkind, text, threads, limits, num) : []
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const apply = useApplyOthers(item.id, targets)
  const save = async () => {
    if (!draft && isPast(when)) { setErr(t("L'heure choisie est déjà passée.")); return }
    if (problems.length) return
    const at = draft ? null : when
    const body = tkind ? threadsKindPatch(tkind, at, text, threads) : targetTextPatch(at, edit, text)
    setBusy(true); setErr('')
    try { onDone(await apply.save(body)) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <View style={{ gap: space.md }}>
      {draft ? null : <DateParts label={t('Nouvelle heure')} value={when} onChange={setWhen} />}
      {edit ? (
        <Field label={t(tkind ? THREADS_CAPTION[tkind].label : edit.label)} value={text} onChangeText={setText} maxLength={edit.max} multiline={editMultiline(item.platform)}
          hint={tkind ? t('{n} / {max} caractères.', { n: threadsLength(text).toLocaleString(locale()), max: limits.text.toLocaleString(locale()) })
            : `${text.length.toLocaleString(locale())} / ${edit.max.toLocaleString(locale())}`} />
      ) : null}
      {tkind ? <ThreadsKindFields kind={tkind} value={threads} onChange={setThreads} limits={limits} busy={busy} shared={false} /> : null}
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

/** Préparation de la vidéo fusionnée : redemandée toutes les 3 s, 15 minutes au plus. */
const TIKTOK_POLL_MS = 3000
const TIKTOK_POLL_MAX = 300

async function tiktokVideoUrl(postId: number): Promise<string> {
  for (let i = 0; i < TIKTOK_POLL_MAX; i++) {
    const r = await tiktokVideo(postId)
    if (r.ready && r.url) return r.url
    await new Promise(resolve => { setTimeout(resolve, TIKTOK_POLL_MS) })
  }
  throw new Error('timeout')
}

/** Vidéo telle qu'elle partira sur TikTok, l'image importée en dernière image (préparée par le serveur à la demande),
 *  rangée dans la galerie. */
function TikTokCoverDownload({ postId, title }: { postId: number; title: string }) {
  const [state, setState] = useState<'idle' | 'busy' | 'done' | 'failed'>('idle')
  const start = async () => {
    setState('busy')
    try {
      if (!(await galleryAccess())) throw new Error('gallery')
      const url = await tiktokVideoUrl(postId)
      await storeFile(await downloadFile(url, `cm-${postId}-tiktok.mp4`), 'gallery', 'video/mp4', title)
      setState('done')
    } catch {
      setState('failed')
    }
  }
  return (
    <View style={{ gap: 4 }}>
      <Button small icon="download" title={state === 'busy' ? t('Préparation de la vidéo…') : t('Télécharger avec la couverture')}
        disabled={state === 'busy'} onPress={start} style={{ alignSelf: 'flex-start' }} />
      <Txt size={12} muted>{state === 'failed' ? t('Téléchargement impossible : réessayez.') : state === 'done' ? t('Vidéo enregistrée dans la galerie.')
        : t('La vidéo telle qu’elle partira sur TikTok, l’image ajoutée à la fin. Sa préparation peut prendre une minute.')}</Txt>
    </View>
  )
}
