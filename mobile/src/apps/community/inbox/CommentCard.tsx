// Un commentaire (onglet Commentaires, fiche vidéo) : avatar, « @pseudo · date heure », lien « Voir » vers le
// commentaire chez sa plateforme (son app si elle est installée), texte ;
// une action visible (Répondre, ou Réponse privée en mode mot-clé), le reste dans « … ».
// La réponse s'écrit sous le commentaire ; envoyée, elle s'affiche en bulle « Vous ».
import * as Clipboard from 'expo-clipboard'
import * as Haptics from 'expo-haptics'
import { useRecyclingState } from '@shopify/flash-list'
import { useLayoutEffect, useRef, useState } from 'react'
import { Pressable, View } from 'react-native'
import { commentAction, PLATFORM_LABEL, type Comment } from '../../../lib/api'
import { commentUrl } from '../../../lib/platforms'
import { AGENT_BY_ASSISTANT } from '../../../core/socle/references.ts'
import { fmtDateTime } from '../../../lib/format'
import { useSession } from '../../../lib/session'
import { Avatar, Button, Field, Icon, IconButton, Msg, Row, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { errText, openApp } from '../../../lib/list-hooks'
import { agentBadge, commentActions, personalize, STATUS_DONE, type CommentActionId } from './logic'
import { ActionMenu, Thumb, type MenuItem } from '../../../ui/lists'
import { showDialog } from '../../../ui/dialog'
import { t } from '../../../lib/i18n'
import { track } from '../../../lib/analytics'

type Draft = { mode: 'reply' | 'private' | null; text: string; busy: boolean; err: string }
export type CommentDraftStore = { get: (id: number) => Draft; set: (id: number, d: Draft) => void }
const NO_DRAFT: Draft = { mode: null, text: '', busy: false, err: '' }
const newDraftStore = (): CommentDraftStore => {
  const m = new Map<number, Draft>()
  return { get: id => m.get(id) ?? NO_DRAFT, set: (id, d) => { m.set(id, d) } }
}

/** Réponses en cours des cartes d'une liste, par commentaire, gardées par la liste : elle recycle ses cartes, une
 *  réponse commencée survit ainsi à la sortie de sa carte de l'écran sans passer sur un autre commentaire. */
export function useCommentDrafts() {
  return useState(newDraftStore)[0]
}

export function CommentCard({ c, onChanged, canEdit, template, drafts }:
  { c: Comment; onChanged: (c: Comment | null) => void; canEdit: boolean; template?: string; drafts: CommentDraftStore }) {
  const { c: col } = useTheme()
  const { orgOf } = useSession()
  const org = orgOf(c.platform, c.account_id)
  // Carte recyclée par la liste : elle reprend la réponse en cours du commentaire qu'elle affiche, et une action qui se
  // termine après un changement de commentaire n'écrit que dans la réponse du sien.
  const [draft, setDraft] = useRecyclingState(() => drafts.get(c.id), [c.id])
  const { mode, text, busy, err } = draft
  const [menu, setMenu] = useRecyclingState(false, [c.id])
  const [copied, setCopied] = useRecyclingState(false, [c.id])
  // Le champ prend le focus quand on ouvre la réponse, pas quand la carte revient à l'écran.
  const [opened, setOpened] = useRecyclingState(false, [c.id])
  const shownId = useRef(c.id)
  useLayoutEffect(() => { shownId.current = c.id })
  const edit = (id: number, patch: Partial<Draft> | ((d: Draft) => Partial<Draft>)) => {
    const prev = drafts.get(id)
    const next = { ...prev, ...(typeof patch === 'function' ? patch(prev) : patch) }
    drafts.set(id, next)
    if (shownId.current === id) setDraft(next)
  }
  const keyword = template !== undefined
  // Message rendu par le serveur (références de la publication comprises). `message: null` (serveur récent) : rien à
  // envoyer, jamais le modèle brut ({url_music} non rempli). `message` absent (serveur plus ancien) : le modèle avec {pseudo}.
  const personal = c.message === null ? '' : c.message ?? personalize(template || '', c.author)
  const missing = keyword ? c.missing_refs || [] : []
  // Aucune variante utilisable sans référence manquante : message trop long une fois rempli.
  const tooLong = keyword && c.message === null && !missing.length
  const agent = agentBadge(c)
  const agentWho = agent?.by === AGENT_BY_ASSISTANT ? t(AGENT_BY_ASSISTANT) : agent?.by
  const { main, more } = commentActions(c, keyword)

  const run = async (fn: () => Promise<Comment>) => {
    const id = c.id
    edit(id, { busy: true, err: '' })
    try {
      const n = await fn()
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {})
      onChanged(n); edit(id, { mode: null, text: '' })
    } catch (e) { edit(id, { err: errText(e) }) } finally { edit(id, { busy: false }) }
  }
  const copy = async () => {
    const id = c.id
    const still = () => shownId.current === id
    try { await Clipboard.setStringAsync(personal); if (still()) setCopied(true); setTimeout(() => { if (still()) setCopied(false) }, 1500) }
    catch { edit(id, { err: t('Copie impossible.') }) }
  }
  const act = (id: CommentActionId) => {
    switch (id) {
      case 'reply': setOpened(true); edit(c.id, d => ({ mode: d.mode === 'reply' ? null : 'reply', text: '' })); break
      case 'private': setOpened(true); edit(c.id, d => ({ mode: d.mode === 'private' ? null : 'private', text: personal })); break
      case 'tiktok': if (c.video_url) openApp(c.video_url); break
      case 'copy': copy(); break
      case 'dm': if (c.dm_url) openApp(c.dm_url); break
      case 'profile': if (c.profile_url) openApp(c.profile_url); break
      case 'hide':
        showDialog(t('Masquer ce commentaire ?'), t('Il sera masqué pour tout le monde.'), [
          { text: t('Annuler'), style: 'cancel' },
          { text: t('Masquer'), style: 'destructive', onPress: () => run(() => commentAction(org, c.id, 'hide')) },
        ])
        break
      case 'done': run(() => commentAction(org, c.id, keyword ? 'contacted' : 'ignore')); break
      case 'reopen': run(() => commentAction(org, c.id, 'reopen')); break
    }
  }
  const items: MenuItem[] = more.map(a => ({ label: a.id === 'copy' && copied ? t('Copié ✓') : t(a.label), danger: a.danger, onPress: () => act(a.id) }))
  const who = c.author ? `@${c.author.replace(/^@/, '')}` : t('Anonyme')
  // Date ET heure (pas « il y a ») ; la plateforme est déjà dite par la ligne du compte (fil) ou par la vidéo.
  const meta = `${c.published_at ? fmtDateTime(c.published_at) : ''}${c.count && c.count > 1 ? ` · ${t('{n} commentaires', { n: c.count })}` : ''}`
  const link = commentUrl(c)
  const doneFr = c.status !== 'new' && !c.pending ? STATUS_DONE[c.status] : undefined
  const done = doneFr ? t(doneFr) : undefined

  return (
    <View style={{ flexDirection: 'row', gap: space.md, paddingVertical: space.md }}>
      <Avatar src={null} name={c.author} size={36} />
      <View style={{ flex: 1, gap: 6 }}>
        <Row gap={6} style={{ alignItems: 'flex-start' }}>
          <View accessible accessibilityLabel={`${who}, ${PLATFORM_LABEL[c.platform]}, ${meta}`} style={{ flex: 1, minWidth: 0, flexDirection: 'row', flexWrap: 'wrap', columnGap: 6 }}>
            <Txt bold numberOfLines={1} style={{ flexShrink: 1 }}>{who}</Txt>
            {meta ? <Txt small muted>· {meta}</Txt> : null}
          </View>
          {link ? (
            <Pressable onPress={() => openApp(link)} accessibilityRole="link" accessibilityLabel={t('Voir le commentaire sur {platform}', { platform: PLATFORM_LABEL[c.platform] })}
              hitSlop={8} style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: 3, opacity: pressed ? 0.6 : 1 })}>
              <Txt small color={col.primary}>{t('Voir')}</Txt>
              <Icon name="external" size={13} color={col.primary} />
            </Pressable>
          ) : null}
        </Row>
        <Txt selectable>{c.text}</Txt>
        {c.reply_text ? (
          <View style={{ backgroundColor: col.surface2, borderRadius: radius.md, padding: space.sm, paddingHorizontal: space.md, gap: 2 }}>
            <Txt small bold>{t('Vous')}</Txt>
            <Txt small selectable>{c.reply_text}</Txt>
          </View>
        ) : null}
        {done || agent ? (
          <Row gap={6} wrap>
            {done ? <Txt small color={col.ok}>{done}</Txt> : null}
            {agent ? (
              <View accessible accessibilityLabel={`${t('Traité MCP')}${agent.action ? ` : ${t(agent.action)}` : ''}${agentWho ? `, ${agentWho}` : ''}`}
                style={{ flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 8, paddingVertical: 2, borderRadius: 999, backgroundColor: col.surface2 }}>
                <Icon name="check" size={12} color={col.muted} />
                <Txt size={12} muted numberOfLines={1}>
                  {t('Traité MCP')}{agent.action ? ` · ${t(agent.action)}` : ''}{agentWho ? ` · ${agentWho}` : ''}
                </Txt>
              </View>
            ) : null}
          </Row>
        ) : null}
        {agent?.note ? <Txt size={12} muted numberOfLines={2}>{agent.note} · {fmtDateTime(agent.at)}</Txt> : null}
        {missing.length ? <Msg kind="warn">{t('Message impossible : la publication n’a pas de valeur pour {k}. Ajoutez-la sur le site.', { k: missing.map(k => `{${k}}`).join(', ') })}</Msg> : null}
        {tooLong ? <Msg kind="warn">{t('Rien à envoyer : message trop long une fois rempli.')}</Msg> : null}
        {c.pending ? <Txt small muted>{t('Envoi en cours par la routine…')}</Txt> : null}
        {c.error ? <Msg kind="err">{c.error}</Msg> : null}
        {err ? <Msg kind="err">{err}</Msg> : null}
        {canEdit && !c.pending && (main || items.length) && !mode ? (
          <Row style={{ justifyContent: 'space-between' }}>
            {main ? (
              <Button small kind="secondary" title={main.id === 'copy' && copied ? t('Copié ✓') : t(main.label)} onPress={() => act(main.id)} loading={busy && !mode} />
            ) : <View />}
            {items.length ? <IconButton icon="more" label={t('Plus d’actions')} onPress={() => setMenu(true)} color={col.muted} /> : null}
          </Row>
        ) : null}
        {mode ? (
          <View style={{ gap: space.sm }}>
            <Field value={text} onChangeText={v => edit(c.id, { text: v })} multiline maxLength={2200} autoFocus={opened}
              accessibilityLabel={mode === 'reply' ? t('Votre réponse') : t('Message privé')}
              placeholder={mode === 'reply' ? t('Votre réponse à {who}', { who }) : t('Message privé (une fois, dans les 7 jours)')} />
            <Row style={{ justifyContent: 'flex-end' }}>
              <Button small kind="ghost" title={t('Annuler')} onPress={() => edit(c.id, { mode: null })} />
              <Button small kind="primary" title={mode === 'reply' ? t('Publier') : t('Envoyer en privé')} disabled={!text.trim()} loading={busy}
                onPress={() => run(async () => {
                  const n = await commentAction(org, c.id, mode === 'reply' ? 'reply' : 'private-reply', text.trim())
                  // Mesure d'audience (même nom que le site) : plateforme et public / privé, jamais le texte.
                  track('commentaire_repondu', { plateforme: c.platform, prive: mode !== 'reply' })
                  return n
                })} />
            </Row>
          </View>
        ) : null}
      </View>
      <ActionMenu visible={menu} title={who} items={items} onClose={() => setMenu(false)} />
    </View>
  )
}

/** En-tête d'un groupe de commentaires (vidéo) ; touchable si la fiche vidéo existe. */
export function GroupHead({ title, thumb, sub, onPress }: { title: string; thumb: string | null; sub: string; onPress?: () => void }) {
  const { c } = useTheme()
  const body = (
    <>
      <Thumb uri={thumb} w={40} h={52} />
      <View style={{ flex: 1, minWidth: 0 }}>
        <Txt bold numberOfLines={1}>{title}</Txt>
        <Txt small muted numberOfLines={1}>{sub}</Txt>
      </View>
      {onPress ? <Icon name="right" size={18} color={c.faint} /> : null}
    </>
  )
  if (!onPress) return <Row gap={space.md} style={{ paddingBottom: space.sm }}>{body}</Row>
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={`${title}, ${sub}. ${t('Ouvrir la fiche vidéo')}`}

      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, paddingBottom: space.sm, opacity: pressed ? 0.6 : 1 })}>
      {body}
    </Pressable>
  )
}
