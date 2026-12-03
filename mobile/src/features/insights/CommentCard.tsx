// Un commentaire (onglet Commentaires, fiche vidéo) : avatar, « @pseudo · date heure », lien « Voir » vers le
// commentaire chez sa plateforme (son app si elle est installée), texte ;
// une action visible (Répondre, ou Réponse privée en mode mot-clé), le reste dans « … ».
// La réponse s'écrit sous le commentaire ; envoyée, elle s'affiche en bulle « Vous ».
import * as Clipboard from 'expo-clipboard'
import * as Haptics from 'expo-haptics'
import { useState } from 'react'
import { Pressable, View } from 'react-native'
import { commentAction, PLATFORM_LABEL, type Comment } from '../../lib/api'
import { commentUrl } from '../../lib/platforms'
import { fmtDateTime } from '../../lib/format'
import { useSession } from '../../lib/session'
import { Avatar, Button, Field, Icon, IconButton, Msg, Row, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { errText, openApp } from './hooks'
import { agentBadge, commentActions, personalize, STATUS_DONE, type CommentActionId } from './logic'
import { ActionMenu, Thumb, type MenuItem } from './parts'
import { showDialog } from '../../ui/dialog'
import { t } from '../../lib/i18n'
import { track } from '../../lib/analytics'

export function CommentCard({ c, onChanged, canEdit, template }:
  { c: Comment; onChanged: (c: Comment | null) => void; canEdit: boolean; template?: string }) {
  const { c: col } = useTheme()
  const { orgOf } = useSession()
  const org = orgOf(c.platform, c.account_id)
  const [mode, setMode] = useState<'reply' | 'private' | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [menu, setMenu] = useState(false)
  const [copied, setCopied] = useState(false)
  const keyword = template !== undefined
  // Message rendu par le serveur (références de la publication comprises). `message: null` (serveur récent) : rien à
  // envoyer, jamais le modèle brut ({url_music} non rempli). `message` absent (serveur plus ancien) : le modèle avec {pseudo}.
  const personal = c.message === null ? '' : c.message ?? personalize(template || '', c.author)
  const missing = keyword ? c.missing_refs || [] : []
  // Aucune variante utilisable sans référence manquante : message trop long une fois rempli.
  const tooLong = keyword && c.message === null && !missing.length
  const agent = agentBadge(c)
  const { main, more } = commentActions(c, keyword)

  const run = async (fn: () => Promise<Comment>) => {
    setBusy(true); setErr('')
    try {
      const n = await fn()
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {})
      onChanged(n); setMode(null); setText('')
    } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  const copy = async () => {
    try { await Clipboard.setStringAsync(personal); setCopied(true); setTimeout(() => setCopied(false), 1500) }
    catch { setErr(t('Copie impossible.')) }
  }
  const act = (id: CommentActionId) => {
    switch (id) {
      case 'reply': setMode(m => (m === 'reply' ? null : 'reply')); setText(''); break
      case 'private': setMode(m => (m === 'private' ? null : 'private')); setText(personal); break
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
              <View accessible accessibilityLabel={`${t('Traité MCP')}${agent.action ? ` : ${t(agent.action)}` : ''}${agent.by ? `, ${agent.by}` : ''}`}
                style={{ flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 8, paddingVertical: 2, borderRadius: 999, backgroundColor: col.surface2 }}>
                <Icon name="check" size={12} color={col.muted} />
                <Txt size={12} muted numberOfLines={1}>
                  {t('Traité MCP')}{agent.action ? ` · ${t(agent.action)}` : ''}{agent.by ? ` · ${agent.by}` : ''}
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
            <Field value={text} onChangeText={setText} multiline maxLength={2200} autoFocus
              accessibilityLabel={mode === 'reply' ? t('Votre réponse') : t('Message privé')}
              placeholder={mode === 'reply' ? t('Votre réponse à {who}', { who }) : t('Message privé (une fois, dans les 7 jours)')} />
            <Row style={{ justifyContent: 'flex-end' }}>
              <Button small kind="ghost" title={t('Annuler')} onPress={() => setMode(null)} />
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
