// Brouillons (comme cm/src/pages/Drafts.tsx) :
// - « Mes brouillons » : publications mises en brouillon (« Enregistrer en brouillon » dans Nouvelle publication,
//   « Mettre en brouillon » dans le planning) ; rien ne part : « Programmer » (date et heure) ou « Supprimer ».
// - « Proposés depuis le Drive » : publications préparées depuis les dossiers Drive. « Vérifier et programmer » ouvre
//   le composeur pré-rempli ; « Écarter » : la vidéo ne sera plus proposée.
// En bas : la préparation automatique de chaque dossier (cm/src/components/RecipeSheet.tsx).
import { useRouter } from 'expo-router'
import { useState } from 'react'
import { Platform, RefreshControl, View } from 'react-native'
import { archiveProposals, deletePost, dismissProposal, downloadLink, getDrafts, getProposalCount, getProposalsPage, getSources, scheduleDraft, type Post, type Proposal, type Source } from '../../lib/api'
import { fmtDateTime, fmtDuration } from '../../lib/format'
import { t } from '../../lib/i18n'
import { useLoad, useRole, useSession } from '../../lib/session'
import { Button, Card, Empty, Icon, Label, Msg, PlatformLogo, PlatformTag, Row, Sheet, Skeleton, Txt } from '../../ui/kit'
import { List } from '../../ui/list'
import { DateParts } from '../../features/planning/DateParts'
import { apiUrl, PostMedia } from '../../features/planning/media'
import { canShare, saveToGallery, shareFile } from '../../features/planning/save'
import { isVideoPost } from '../../features/planning/sheet'
import { useCounters } from '../../lib/counters'
import { useNow } from '../../lib/hooks'
import { space, useTheme } from '../../ui/theme'
import { useAuthHeaders, usePaged } from '../../features/library/hooks'
import { archivedNote, proposalWhen, recipeSavedNote } from '../../features/library/logic'
import { RecipeSheet } from '../../features/library/RecipeSheet'
import { AuthImage } from '../../features/library/ui'
import { showDialog } from '../../ui/dialog'
import { track } from '../../lib/analytics'

/** Heure prévue d'un brouillon (la plus proche de ses cibles), ou null. */
function draftWhen(p: Post): Date | null {
  const ts = p.targets.filter(x => x.status === 'DRAFT').map(x => new Date(x.scheduled_at).getTime()).filter(n => !Number.isNaN(n))
  return ts.length ? new Date(Math.min(...ts)) : null
}
/** Prochaine heure pleine (au moins 10 min d'avance). */
function nextSlot(): Date {
  const d = new Date(Date.now() + 10 * 60e3)
  d.setMinutes(0, 0, 0); d.setHours(d.getHours() + 1)
  return d
}

/** Un brouillon à moi : miniature, titre, comptes en logos, heure prévue ; vidéo : lecture plein écran depuis la
 *  vignette et téléchargement ; Programmer / Supprimer. */
function DraftCard({ p, now, canEdit, headers, onSchedule, onDelete }:
  { p: Post; now: number; canEdit: boolean; headers: Record<string, string> | null; onSchedule: () => void; onDelete: () => void }) {
  const { c } = useTheme()
  const router = useRouter()
  const when = draftWhen(p)
  const past = !!when && when.getTime() < now
  const title = p.title || t('Sans titre')
  const live = p.targets.filter(x => x.status === 'DRAFT')
  const isVideo = isVideoPost(p)
  const ready = p.status === 'READY'
  const downloadVideo = async () => {
    let url: string
    try { url = (await downloadLink(p.id, 'video')).url } catch (e) { showDialog(t('Téléchargement impossible'), (e as Error).message); return }
    try {
      const saved = await saveToGallery(url)
      if (Platform.OS === 'web') return
      const share = (await canShare())
        ? [{ text: t('Partager'), onPress: () => { shareFile(saved.uri, 'video/mp4', title).catch(() => {}) } }] : []
      showDialog(
        saved.gallery ? t('Vidéo enregistrée dans la Galerie') : t('Accès à la Galerie refusé'),
        saved.gallery ? undefined : t('Autorisez l’accès dans les réglages du téléphone, ou partagez le fichier.'),
        [...share, { text: t('OK') }])
    } catch (e) {
      showDialog(t('Téléchargement impossible'), (e as Error).message)
    }
  }
  return (
    <Card onPress={() => router.push({ pathname: '/post/[id]', params: { id: String(p.id) } })} accessibilityLabel={`${title}. ${t('Ouvrir')}`}>
      <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
        {/* Pressable imbriqué dans la carte : toucher la vignette lit la vidéo sans ouvrir la fiche. */}
        {isVideo
          ? <PostMedia stream={ready ? apiUrl(`/api/cm/posts/${p.id}/video`, null) : null} thumb={null}
              poster={apiUrl(`/api/cm/posts/${p.id}/thumbnail`, null)} width={56} fullscreen />
          : <AuthImage path={p.kind === 'text' ? null : `/api/cm/posts/${p.id}/thumbnail`} headers={headers} style={{ width: 56, height: 100, borderRadius: 10 }} />}
        <View style={{ flex: 1, gap: 6, minWidth: 0 }}>
          <Txt bold size={16} numberOfLines={2}>{title}</Txt>
          <Row gap={6} wrap>
            {live.map(x => <PlatformLogo key={x.id} platform={x.platform} size={18} />)}
          </Row>
          <Row gap={4}>
            <Icon name="clock" size={14} color={past || !when ? c.warn : c.muted} />
            <Txt small color={past || !when ? c.warn : c.muted}>
              {when ? (past ? t('Prévue le {date} (passée)', { date: fmtDateTime(when.toISOString()) }) : t('Prévue le {date}', { date: fmtDateTime(when.toISOString()) })) : t('Heure à choisir')}
            </Txt>
          </Row>
        </View>
      </Row>
      {isVideo ? (
        <Button small icon="download" title={t('Télécharger la vidéo')} disabled={!ready} onPress={downloadVideo} style={{ alignSelf: 'flex-start' }} />
      ) : null}
      {canEdit ? (
        <Row gap={space.sm}>
          <Button kind="primary" small icon="calendar" title={t('Programmer')} flex onPress={onSchedule} />
          <Button kind="ghost" small icon="trash" title={t('Supprimer')} onPress={onDelete} accessibilityLabel={t('Supprimer {title}', { title })} />
        </Row>
      ) : null}
    </Card>
  )
}

/** Programmer un brouillon : date et heure (par défaut celle prévue si elle est à venir, sinon la prochaine heure). */
function ScheduleSheet({ p, onClose, onDone }: { p: Post; onClose: () => void; onDone: (msg: string) => void }) {
  const [at, setAt] = useState<Date>(() => { const w = draftWhen(p); return w && w.getTime() > Date.now() + 60e3 ? w : nextSlot() })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async (now: boolean) => {
    if (!now && at.getTime() <= Date.now()) { setErr(t('Choisissez une heure à venir.')); return }
    setBusy(true); setErr('')
    try {
      await scheduleDraft(p.id, now ? { now: true } : { scheduled_at: at.toISOString() })
      track('video_programmee', { plateformes: [...new Set(p.targets.map(x => x.platform))], nb: p.targets.length, nature: p.kind || 'video', maintenant: now, brouillon: true })
      onDone(now ? t('Envoi lancé.') : t('Programmée le {date}.', { date: fmtDateTime(at.toISOString()) }))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Sheet visible title={t('Programmer')} onClose={onClose}
      footer={(
        <Row gap={space.sm}>
          <Button kind="ghost" title={t('Publier maintenant')} disabled={busy} onPress={() => go(true)} />
          <Button kind="primary" title={t('Programmer')} flex loading={busy} onPress={() => go(false)} />
        </Row>
      )}>
      <View style={{ gap: space.md }}>
        <Txt bold numberOfLines={2}>{p.title || t('Sans titre')}</Txt>
        <DateParts value={at} onChange={setAt} label={t('Date et heure')} />
        {err ? <Msg kind="err">{err}</Msg> : null}
      </View>
    </Sheet>
  )
}

function ProposalCard({ p, canEdit, headers, onDismiss }: { p: Proposal; canEdit: boolean; headers: Record<string, string> | null; onDismiss: () => void }) {
  const { c } = useTheme()
  const router = useRouter()
  const a = p.asset
  const when = proposalWhen(p, fmtDateTime)
  const title = p.title || a?.title || t('Sans titre')
  return (
    <Card>
      <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
        <AuthImage path={a?.thumbnail} headers={headers} style={{ width: 72, height: 128, borderRadius: 12 }} />
        <View style={{ flex: 1, gap: 6 }}>
          <Txt bold size={16} numberOfLines={2} accessibilityRole="header">{title}</Txt>
          <Row gap={4} wrap>
            <Icon name="clock" size={14} color={when.warn ? c.warn : c.muted} />
            <Txt small color={when.warn ? c.warn : c.muted}>{t(when.text)}{a?.duration_sec ? ` · ${fmtDuration(a.duration_sec)}` : ''}</Txt>
          </Row>
          <View style={{ gap: 4 }}>
            {p.accounts.slice(0, 4).map(x => <PlatformTag key={x.key} platform={x.platform} label={x.name} />)}
            {p.accounts.length > 4 ? <Txt small muted>+{p.accounts.length - 4}</Txt> : null}
            {!p.accounts.length ? <Txt small color={c.warn}>{t('Aucun compte : à choisir')}</Txt> : null}
          </View>
          {p.caption ? <Txt small muted numberOfLines={2}>{p.caption}</Txt> : null}
          {a?.folder ? <Txt small faint numberOfLines={1}>{a.source_name} / {a.folder}</Txt> : null}
        </View>
      </Row>
      {canEdit ? (
        <Row gap={space.sm}>
          <Button kind="primary" small icon="check" title={t('Vérifier et planifier')} flex
            onPress={() => router.push({ pathname: '/new', params: { proposal: String(p.id), ...((p as { org_id?: number | null }).org_id != null ? { org: String((p as { org_id?: number | null }).org_id) } : {}) } })} />
          <Button kind="ghost" small title={t('Écarter')} onPress={onDismiss} accessibilityLabel={t('Écarter {title}', { title })} />
        </Row>
      ) : null}
    </Card>
  )
}

/** Dossiers et leur préparation automatique (recette : analyse, exemples, enregistrement). */
function AutoDrafts({ sources, onChanged }: { sources: Source[]; onChanged: (s: Source, note: string) => void }) {
  const { c } = useTheme()
  const [editing, setEditing] = useState<Source | null>(null)
  if (!sources.length) return null
  return (
    <View style={{ gap: space.sm, marginTop: space.lg }}>
      <Label>{t('Préparation automatique')}</Label>
      <Card style={{ gap: 0, paddingVertical: space.sm }}>
        {sources.map((s, i) => (
          <Row key={s.id} gap={space.md} style={{ minHeight: 56, borderTopWidth: i ? 1 : 0, borderColor: c.border, paddingVertical: space.sm }}>
            <View style={{ flex: 1 }}>
              <Txt bold numberOfLines={1}>{s.name || t('Dossier Drive')}</Txt>
              <Row gap={6}>
                {s.auto_drafts ? <Icon name="bolt" size={14} color={c.primary} /> : null}
                <Txt small color={s.auto_drafts ? c.primary : c.muted}>{s.auto_drafts ? t('Activée') : t('Désactivée')} · {s.videos > 1 ? t('{n} vidéos', { n: s.videos }) : t('{n} vidéo', { n: s.videos })}</Txt>
              </Row>
            </View>
            <Button small title={s.auto_drafts ? t('Réglages') : t('Activer…')} onPress={() => setEditing(s)}
              accessibilityLabel={s.auto_drafts ? t('Réglages : préparation automatique de {name}', { name: s.name || t('ce dossier') }) : t('Activer : préparation automatique de {name}', { name: s.name || t('ce dossier') })} />
          </Row>
        ))}
      </Card>
      {editing ? (
        <RecipeSheet s={editing} visible onClose={() => setEditing(null)}
          onSaved={(n, proposed) => { const s = { ...editing, ...n }; setEditing(null); onChanged(s, recipeSavedNote(!!n.auto_drafts, proposed)) }} />
      ) : null}
    </View>
  )
}

export default function Drafts() {
  const { c } = useTheme()
  const router = useRouter()
  const { org, scope } = useSession()
  const { canEdit, canAdmin } = useRole()
  const headers = useAuthHeaders()
  const now = useNow(30_000)
  const pages = usePaged<Proposal>(cursor => getProposalsPage(scope, cursor), [JSON.stringify(scope)])
  const count = useLoad(s => getProposalCount(s), [], 'drafts.count')
  const sources = useLoad(() => (canAdmin ? getSources(org) : Promise.resolve([] as Source[])), [org, canAdmin], 'drafts.sources')
  const [err, setErr] = useState('')
  const [note, setNote] = useState('')
  const items = pages.items || []
  const open = count.data?.open ?? 0
  // Mes brouillons (GET /drafts ; serveur plus ancien : aucun).
  const mine = useLoad(s => getDrafts(s).then(r => r.items).catch(() => [] as Post[]), [], 'drafts.mine')
  const counters = useCounters()
  const [scheduling, setScheduling] = useState<Post | null>(null)
  const removeDraft = (p: Post) => {
    showDialog(t('Supprimer ce brouillon ?'), t('Il ne partira sur aucun compte. Rien n’est encore publié.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Supprimer'), style: 'destructive', onPress: async () => {
        setErr('')
        try {
          await deletePost(p.id, p.targets.filter(x => x.status === 'DRAFT').map(x => x.id))
          mine.setData(l => (l || []).filter(x => x.id !== p.id)); setNote(t('Brouillon supprimé.')); counters.refresh()
        } catch (e) { setErr((e as Error).message) }
      } },
    ])
  }

  const refresh = () => { pages.refresh(); count.reload(); sources.reload(); mine.reload() }
  const archiveAll = () => {
    const n = open || items.length
    showDialog(n > 1 ? t('Ranger les {n} brouillons en archive ?', { n }) : t('Ranger le brouillon en archive ?'), t('Rien n’est publié ; les vidéos restent dans la bibliothèque et ne seront plus proposées.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Ranger'), style: 'destructive', onPress: async () => {
        setErr('')
        try { const r = await archiveProposals(scope); setNote(archivedNote(r.archived)); pages.reload(); count.reload() }
        catch (e) { setErr((e as Error).message) }
      } },
    ])
  }
  const dismiss = async (p: Proposal) => {
    setErr('')
    try {
      await dismissProposal((p as { org_id?: number | null }).org_id ?? org, p.id)
      pages.setItems(cur => (cur || []).filter(x => x.id !== p.id))
      count.setData(d => (d ? { open: Math.max(0, d.open - 1) } : d))
    } catch (e) { setErr((e as Error).message) }
  }

  const header = (
    <View style={{ gap: space.md, paddingBottom: space.md }}>
      {note ? <Msg kind="ok">{t(note)}</Msg> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {mine.data && mine.data.length ? (
        <View style={{ gap: space.md }}>
          <Label>{mine.data.length > 1 ? t('Mes brouillons · {n}', { n: mine.data.length }) : t('Mes brouillons')}</Label>
          {mine.data.map(p => <DraftCard key={p.id} p={p} now={now} canEdit={canEdit} headers={headers} onSchedule={() => setScheduling(p)} onDelete={() => removeDraft(p)} />)}
        </View>
      ) : !mine.data ? <Skeleton h={120} /> : null}
      {items.length ? <Label>{t('Proposés depuis le Drive')}</Label> : null}
      {canEdit && open > 0 ? <Button small title={t('Tout ranger en archive ({n})', { n: open })} style={{ alignSelf: 'flex-start' }} onPress={archiveAll} /> : null}
      {pages.error ? <Msg kind="err">{pages.error}</Msg> : null}
      {items.length ? <Txt small muted>{items.length > 1 ? t('{n} brouillons', { n: items.length }) : t('{n} brouillon', { n: items.length })}{pages.next ? ` ${t('(et plus)')}` : ''}</Txt> : null}
    </View>
  )

  // FlashList ignore le gap du conteneur : l'espace entre l'en-tête, les cartes, l'état vide et le pied est une marge.
  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <List
        data={items}
        keyExtractor={p => String(p.id)}
        contentContainerStyle={{ padding: space.lg, paddingBottom: 48, width: '100%', maxWidth: 820, alignSelf: 'center' }}
        contentInsetAdjustmentBehavior="automatic"
        ListHeaderComponent={header}
        ListEmptyComponentStyle={{ paddingTop: space.md }}
        ListFooterComponentStyle={{ paddingTop: space.md }}
        ListEmptyComponent={pages.items ? (mine.data && mine.data.length ? undefined : (
          <Empty title={t('Aucun brouillon')} icon="clock"
            action={canEdit ? <Button kind="primary" icon="plus" title={t('Nouvelle publication')} onPress={() => router.push('/new')} /> : undefined}>
            {t('« Enregistrer en brouillon » dans Nouvelle publication, ou « Mettre en brouillon » dans le planning : la publication attend ici, à programmer plus tard ou à supprimer. Les brouillons préparés depuis vos dossiers Drive arrivent ici aussi.')}
          </Empty>
        )) : <View style={{ gap: space.md }}><Skeleton h={150} n={3} /></View>}
        renderItem={({ item }) => <View style={{ paddingTop: space.md }}><ProposalCard p={item} canEdit={canEdit} headers={headers} onDismiss={() => dismiss(item)} /></View>}
        ListFooterComponent={(
          <View style={{ gap: space.md }}>
            {pages.loadingMore ? <Skeleton h={80} /> : null}
            {canAdmin && sources.data ? (
              <AutoDrafts sources={sources.data} onChanged={(s, t) => {
                sources.setData((sources.data || []).map(x => (x.id === s.id ? s : x))); setNote(t); pages.reload(); count.reload()
              }} />
            ) : null}
          </View>
        )}
        onEndReached={() => pages.more()}
        onEndReachedThreshold={0.5}
        refreshControl={<RefreshControl refreshing={pages.refreshing} onRefresh={refresh} tintColor={c.muted} />}
      />
      {scheduling ? <ScheduleSheet p={scheduling} onClose={() => setScheduling(null)}
        onDone={msg => { setScheduling(null); setNote(msg); mine.setData(l => (l || []).filter(x => x.id !== scheduling.id)); counters.refresh() }} /> : null}
    </View>
  )
}
