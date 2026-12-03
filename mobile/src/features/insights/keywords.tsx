// Onglet Commentaires → Mot-clé : réponses automatiques par mot-clé (comme cm/src/components/KeywordRules.tsx).
// Une règle = des mots (BETA, bêta…), des variantes du message privé et des réponses publiques (conversation déjà
// ouverte / premier contact), tirées au hasard ; les comptes et groupes visés (toujours choisis) ; « Auto ».
// Accès partagé sans la permission « Peut modifier les mots-clés » : lecture seule (rule.can_edit).
import { useEffect, useState } from 'react'
import { Pressable, View } from 'react-native'
import {
  createKeywordRule, deleteKeywordRule, getKeywordSends, updateKeywordRule,
  type Account, type Group, type KeywordRule, type KeywordRuleIn, type KeywordSend,
} from '../../lib/api'
import { fmtDateTime } from '../../lib/format'
import { t } from '../../lib/i18n'
import { showDialog } from '../../ui/dialog'
import { Button, Card, Chip, Field, Icon, Label, Msg, Row, Sheet, Skeleton, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { Choice } from '../library/ui'
import { errText } from './hooks'
import { can } from '../../lib/platforms'
import { cleanVariants, KEYWORD_MAX_WORDS, KEYWORD_MESSAGE_MAX, KEYWORD_PUBLIC_MAX, parseWords, ruleName, ruleWebOnly } from '../../core/comments.ts'

type G = Group & { org_id: number | null }

/** Faux select : le nombre, et la liste en touchant, sans ouvrir la modification. */
function Peek({ label, items, empty }: { label: string; items: string[]; empty?: string }) {
  const { c } = useTheme()
  const [open, setOpen] = useState(false)
  if (!items.length && !empty) return null
  return (
    <View style={{ borderWidth: 1, borderColor: c.border, borderRadius: radius.md }}>
      <Pressable disabled={!items.length} onPress={() => setOpen(o => !o)} accessibilityRole="button" accessibilityState={{ expanded: open }}
        accessibilityLabel={`${label}, ${items.length}`}
        style={({ pressed }) => ({ minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: space.md, opacity: pressed ? 0.7 : 1 })}>
        <Txt small bold style={{ flex: 1 }}>{label}</Txt>
        {items.length ? (
          <>
            <View style={{ minWidth: 24, paddingHorizontal: 7, borderRadius: 999, backgroundColor: c.surface3, alignItems: 'center' }}><Txt size={12} bold>{items.length}</Txt></View>
            <View style={{ transform: [{ rotate: open ? '180deg' : '0deg' }] }}><Icon name="down" size={16} color={c.muted} /></View>
          </>
        ) : <Txt small muted>{empty}</Txt>}
      </Pressable>
      {open ? (
        <View style={{ borderTopWidth: 1, borderColor: c.border, padding: space.md, gap: space.sm }}>
          {items.map((x, i) => <Txt key={i} small selectable>{i + 1}. {x}</Txt>)}
        </View>
      ) : null}
    </View>
  )
}

/** Variantes : un champ par variante, « + Ajouter une variante », suppression. */
function Variants({ label, hint, items, onChange, max, optional }: { label: string; hint?: string; items: string[]; onChange: (v: string[]) => void; max: number; optional?: boolean }) {
  const list = items.length ? items : ['']
  return (
    <View style={{ gap: space.xs }}>
      <Label>{label}{optional ? ` · ${t('facultatif')}` : ''}</Label>
      {hint ? <Txt small muted>{hint}</Txt> : null}
      {list.map((v, i) => (
        <Row key={i} style={{ alignItems: 'flex-start' }}>
          <View style={{ flex: 1 }}>
            <Field value={v} multiline maxLength={max} accessibilityLabel={list.length > 1 ? `${label} ${i + 1}` : label}
              onChangeText={x => onChange(list.map((y, j) => (j === i ? x : y)))} />
          </View>
          {list.length > 1 ? <Button small kind="ghost" icon="trash" accessibilityLabel={t('Supprimer cette variante')} title="" onPress={() => onChange(list.filter((_, j) => j !== i))} /> : null}
        </Row>
      ))}
      {list.length < 10 ? <Button small kind="ghost" icon="plus" title={t('Ajouter une variante')} style={{ alignSelf: 'flex-start' }} onPress={() => onChange([...list, ''])} /> : null}
    </View>
  )
}

export function RuleSheet({ visible, rule, igAccounts, groups, onSave, onClose }: {
  visible: boolean; rule: Partial<KeywordRule>; igAccounts: Account[]; groups: G[]
  onSave: (b: KeywordRuleIn) => Promise<void>; onClose: () => void
}) {
  const [words, setWords] = useState('')
  const [messages, setMessages] = useState<string[]>([''])
  const [publics, setPublics] = useState<string[]>([''])
  const [publicsNew, setPublicsNew] = useState<string[]>([''])
  const [picked, setPicked] = useState<string[]>([])
  const [pickedGroups, setPickedGroups] = useState<number[]>([])
  const [auto, setAuto] = useState(true)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!visible) return
    setWords((rule.words || []).join(', ')); setMessages(rule.messages?.length ? rule.messages : [''])
    setPublics(rule.public_replies?.length ? rule.public_replies : ['']); setPublicsNew(rule.public_replies_new?.length ? rule.public_replies_new : [''])
    setPicked(rule.accounts?.length || rule.groups?.length ? rule.accounts || [] : igAccounts.length === 1 ? [`${igAccounts[0].platform}:${igAccounts[0].id}`] : [])
    setPickedGroups(rule.groups || []); setAuto(rule.auto ?? true); setErr('')
  }, [visible]) // eslint-disable-line react-hooks/exhaustive-deps
  const save = async () => {
    const list = parseWords(words)
    if (!list.length) return setErr(t('Écrivez au moins un mot.'))
    // Même limite que le site et le serveur : refusée ici plutôt que par une erreur de l'API à l'envoi.
    if (list.length > KEYWORD_MAX_WORDS) return setErr(t('{n} mots au plus par mot-clé.', { n: KEYWORD_MAX_WORDS }))
    if (!cleanVariants(messages).length) return setErr(t('Écrivez le message privé.'))
    if (!picked.length && !pickedGroups.length) return setErr(t('Choisissez les comptes ou les groupes où ce mot-clé s’applique.'))
    setErr(''); setBusy(true)
    try {
      await onSave({ words: list, messages: cleanVariants(messages), public_replies: cleanVariants(publics), public_replies_new: cleanVariants(publicsNew), auto, accounts: picked, groups: pickedGroups })
    } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  return (
    <Sheet visible={visible} title={rule.id ? t('Modifier le mot-clé') : t('Ajouter un mot-clé')} onClose={onClose}
      footer={<Row><Button flex title={t('Annuler')} onPress={onClose} /><Button flex kind="primary" title={t('Enregistrer')} loading={busy} onPress={save} /></Row>}>
      <Field label={t('Mots écrits en commentaire')} value={words} onChangeText={setWords} maxLength={300} placeholder="BETA, SHEET" autoCapitalize="characters" autoCorrect={false}
        hint={t('Séparés par des virgules. Majuscules et accents ignorés : BETA trouve aussi « beta » et « bêta ».')} />
      <Variants label={t('Message privé')} hint={t('{pseudo} = la personne. Plusieurs variantes : une est tirée au hasard pour chaque personne.')} items={messages} onChange={setMessages} max={KEYWORD_MESSAGE_MAX} />
      <Variants label={t('Réponse publique sous le commentaire')} hint={t('Par exemple « @{pseudo} regarde tes messages ! ». Envoyée après le message privé, à une personne qui vous a déjà écrit.')}
        items={publics} onChange={setPublics} max={KEYWORD_PUBLIC_MAX} optional />
      <Variants label={t('Réponse publique pour un premier contact')}
        hint={t('La personne ne vous a jamais écrit : Instagram range votre message dans ses « demandes de messages ». Dites-lui d’y regarder. Vide : la réponse ci-dessus.')}
        items={publicsNew} onChange={setPublicsNew} max={KEYWORD_PUBLIC_MAX} optional />
      <View>
        <Label>{t('Où ce mot-clé s’applique')}</Label>
        <Txt small muted>{t('Seulement sur ces comptes : un « beta » écrit sous une vidéo d’un autre compte ne déclenche rien. Un groupe suit ses comptes, y compris ceux ajoutés plus tard.')}</Txt>
        {groups.length ? <Txt small bold style={{ marginTop: space.sm }}>{t('Groupes de comptes')}</Txt> : null}
        {groups.map(g => (
          <Choice key={`g${g.id}`} label={g.name} hint={t('{n} compte(s) Instagram', { n: g.accounts.filter(a => can(a.platform, 'keywordReplies')).length })}
            checked={pickedGroups.includes(g.id)} onPress={() => setPickedGroups(p => (p.includes(g.id) ? p.filter(x => x !== g.id) : [...p, g.id]))} />
        ))}
        <Txt small bold style={{ marginTop: space.sm }}>{t('Comptes Instagram')}</Txt>
        {igAccounts.map(a => {
          const k = `${a.platform}:${a.id}`
          return <Choice key={k} label={a.name || a.username || k} checked={picked.includes(k)} onPress={() => setPicked(p => (p.includes(k) ? p.filter(x => x !== k) : [...p, k]))} />
        })}
      </View>
      <Choice label={t('Envoyer automatiquement')} checked={auto} onPress={() => setAuto(a => !a)}
        hint={t('Dès que le commentaire arrive, une seule fois par personne, dans les 7 jours qu’Instagram autorise. Sinon, vous envoyez vous-même depuis la liste.')} />
      {err ? <Msg kind="err">{err}</Msg> : null}
    </Sheet>
  )
}

function History({ org, rule }: { org: number | null; rule: KeywordRule }) {
  const { c } = useTheme()
  const [rows, setRows] = useState<KeywordSend[] | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { getKeywordSends(org, rule.id).then(setRows).catch(e => setErr(errText(e))) }, [org, rule.id, rule.sent, rule.failed])
  if (err) return <Msg kind="err">{err}</Msg>
  if (!rows) return <Skeleton h={40} n={2} />
  if (!rows.length) return <Txt small muted>{t('Aucun envoi pour l’instant.')}</Txt>
  return (
    <View style={{ gap: space.sm }}>
      {rows.map(r => (
        <View key={r.id}>
          <Txt small><Txt small bold>@{r.author}</Txt> <Txt size={12} muted>{fmtDateTime(r.sent_at)}</Txt></Txt>
          {r.error ? <Txt size={12} color={c.danger}>{t('refusé')} : {r.error}</Txt>
            : <Txt size={12} muted>{t('envoyé')}{r.first_contact === true ? ` · ${t('premier contact (demandes de messages)')}` : r.first_contact === false ? ` · ${t('conversation déjà ouverte')}` : ''}</Txt>}
          {r.comment ? <Txt size={12} muted numberOfLines={1}>« {r.comment} »</Txt> : null}
        </View>
      ))}
    </View>
  )
}

export function RuleCard({ org, rule, canEdit: canEditPage, igAccounts, groups, editAccounts, editGroups, selected, onSelect, onChanged }: {
  org: number | null; rule: KeywordRule; canEdit: boolean; igAccounts: Account[]; groups: G[]; editAccounts: Account[]; editGroups: G[]
  selected: boolean; onSelect: () => void; onChanged: (r: KeywordRule | null) => void
}) {
  const { c } = useTheme()
  const canEdit = canEditPage && rule.can_edit !== false
  // Réglée sur le site (étiquettes, une fois par publication, mot exact, sans mot) : pas de fiche « Modifier » ici.
  const webOnly = ruleWebOnly(rule)
  const words = rule.words || []
  const settings = [
    rule.match === 'exact' ? t('Le commentaire n’est que le mot (mot exact)') : '',
    rule.per_post ? t('Une fois par personne et par publication') : '',
    ...(rule.flags || []).map(f => t('Aussi sur l’étiquette « {f} »', { f })),
    ...(rule.references || []).map(k => t('Cite la référence {k}', { k: `{${k}}` })),
  ].filter(Boolean)
  const [edit, setEdit] = useState(false)
  const [hist, setHist] = useState(false)
  const [err, setErr] = useState('')
  const where = [
    ...rule.groups.map(id => groups.find(g => g.id === id)).filter(Boolean).map(g => t('Groupe « {g} »', { g: g!.name })),
    ...rule.accounts.map(k => igAccounts.find(a => `${a.platform}:${a.id}` === k)).filter(Boolean).map(a => a!.name || a!.username || ''),
  ]
  const setAuto = async (v: boolean) => { setErr(''); try { onChanged(await updateKeywordRule(org, rule.id, { auto: v })) } catch (e) { setErr(errText(e)) } }
  const remove = () => showDialog(t('Supprimer ce mot-clé ?'), ruleName(rule), [
    { text: t('Annuler'), style: 'cancel' },
    { text: t('Supprimer'), style: 'destructive', onPress: async () => { try { await deleteKeywordRule(org, rule.id); onChanged(null) } catch (e) { setErr(errText(e)) } } },
  ])
  return (
    <Card style={{ gap: space.sm, borderColor: selected ? c.primary : undefined, borderWidth: selected ? 2 : undefined }}>
      <Row style={{ justifyContent: 'space-between' }} wrap>
        <Row wrap style={{ flex: 1 }}>
          {words.map(w => <Chip key={w} label={w} />)}
          {(rule.flags || []).map(f => <Chip key={`#${f}`} label={`#${f}`} />)}
        </Row>
        <View style={{ minWidth: 90 }}><Choice label={t('Auto')} checked={rule.auto} disabled={!canEdit} onPress={() => setAuto(!rule.auto)} /></View>
      </Row>
      <Peek label={t('Où')} items={where} empty={t('aucun compte choisi')} />
      <Peek label={t('Réglages du site')} items={settings} />
      <Peek label={t('Messages privés')} items={rule.messages} />
      <Peek label={t('Réponses publiques (conversation ouverte)')} items={rule.public_replies} empty={t('aucune')} />
      <Peek label={t('Réponses publiques (premier contact)')} items={rule.public_replies_new} empty={rule.public_replies.length ? t('les mêmes') : t('aucune')} />
      <Txt size={12} muted>
        {rule.sent > 1 ? t('{n} personnes contactées', { n: rule.sent }) : t('{n} personne contactée', { n: rule.sent })}
        {rule.failed > 0 ? ` · ${rule.failed > 1 ? t('{n} envois refusés', { n: rule.failed }) : t('{n} envoi refusé', { n: rule.failed })}` : ''}
        {rule.last_sent_at ? ` · ${t('dernier envoi')} ${fmtDateTime(rule.last_sent_at)}` : ''}
      </Txt>
      {canEdit && webOnly ? <Txt size={12} muted>{t('Réglages faits sur le site : à modifier sur le site.')}</Txt> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Row wrap>
        <Button small kind={selected ? 'primary' : 'secondary'} icon="users" title={t('À contacter')} onPress={onSelect} />
        {rule.sent > 0 || rule.failed > 0 ? <Button small kind="ghost" icon="clock" title={t('Historique')} onPress={() => setHist(h => !h)} /> : null}
        {canEdit && !webOnly ? <Button small kind="ghost" icon="edit" title={t('Modifier')} onPress={() => setEdit(true)} /> : null}
        {canEdit ? <Button small kind="ghost" icon="trash" title={t('Supprimer')} onPress={remove} /> : null}
      </Row>
      {hist ? <History org={org} rule={rule} /> : null}
      {!webOnly ? <RuleSheet visible={edit} rule={rule} igAccounts={editAccounts} groups={editGroups} onClose={() => setEdit(false)}
        onSave={async b => { onChanged(await updateKeywordRule(org, rule.id, b)); setEdit(false) }} /> : null}
    </Card>
  )
}

export function useAddRule(org: number | null, onCreated: (r: KeywordRule) => void) {
  const [open, setOpen] = useState(false)
  return { open, setOpen, save: async (b: KeywordRuleIn) => { const r = await createKeywordRule(org, b); onCreated(r); setOpen(false) } }
}
