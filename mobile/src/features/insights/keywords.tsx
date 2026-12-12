// Onglet Mots‑clés de Community Manager : réponses automatiques par mot-clé (comme cm/src/components/KeywordRules.tsx).
// Une règle = des mots (BETA, bêta…), des variantes du message privé et des réponses publiques (conversation déjà
// ouverte / premier contact), tirées au hasard ; les comptes et groupes visés (toujours choisis) ; « Auto ».
// Accès partagé sans la permission « Peut modifier les mots-clés » : lecture seule (rule.can_edit).
import { useEffect, useState } from 'react'
import { Pressable, View } from 'react-native'
import {
  createKeywordRule, deleteKeywordRule, getKeywordSends, updateKeywordRule, PLATFORM_LABEL,
  type Account, type Group, type KeywordRule, type KeywordRuleIn, type KeywordSend,
} from '../../lib/api'
import {
  keywordMembers, keywordRuleProblem, keywordTextNeeds, keywordTriggers, ruleTriggers, selectionPlatforms,
  type KeywordRuleProblem, type KeywordTargets, type KeywordTrigger,
} from '../../core/keyword-targets.ts'
import { fmtDateTime } from '../../lib/format'
import { t } from '../../lib/i18n'
import { useChangedOrMount } from '../../lib/hooks'
import { showDialog } from '../../ui/dialog'
import { Button, Card, Chip, Field, Icon, Label, Msg, Row, Sheet, Skeleton, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { Choice } from '../library/ui'
import { errText } from './hooks'
import { ruleName, ruleWebOnly } from './logic'

type G = Group & { org_id: number | null }

const accountLabel = (a: Account) => `${a.name || a.username || `${a.platform}:${a.id}`} · ${PLATFORM_LABEL[a.platform]}`
const triggerLabel = (x: KeywordTrigger) => (x === 'dm' ? t('Messages privés reçus') : t('Commentaires'))
const problemText = (p: KeywordRuleProblem) => ({
  no_target: t('Choisissez les comptes ou les groupes où ce mot-clé s’applique.'),
  no_trigger: t('Choisissez ce qui déclenche la réponse.'),
  dm_missing: t('Écrivez le message privé.'),
  public_missing: t('Écrivez la réponse publique.'),
  text_missing: t('Écrivez le message privé ou la réponse publique.'),
})[p]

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

export function RuleSheet({ visible, rule, accounts, groups, targets, onSave, onClose }: {
  visible: boolean; rule: Partial<KeywordRule>; accounts: Account[]; groups: G[]; targets: KeywordTargets | null
  onSave: (b: KeywordRuleIn) => Promise<void>; onClose: () => void
}) {
  const [words, setWords] = useState('')
  const [messages, setMessages] = useState<string[]>([''])
  const [publics, setPublics] = useState<string[]>([''])
  const [publicsNew, setPublicsNew] = useState<string[]>([''])
  const [picked, setPicked] = useState<string[]>([])
  const [pickedGroups, setPickedGroups] = useState<number[]>([])
  const [triggers, setTriggers] = useState<KeywordTrigger[]>(['comment'])
  const [auto, setAuto] = useState(true)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const visibleChanged = useChangedOrMount(visible)
  if (visibleChanged && visible) {
    setWords((rule.words || []).join(', ')); setMessages(rule.messages?.length ? rule.messages : [''])
    setPublics(rule.public_replies?.length ? rule.public_replies : ['']); setPublicsNew(rule.public_replies_new?.length ? rule.public_replies_new : [''])
    setPicked(rule.accounts?.length || rule.groups?.length ? rule.accounts || [] : accounts.length === 1 ? [`${accounts[0].platform}:${accounts[0].id}`] : [])
    setPickedGroups(rule.groups || []); setTriggers(ruleTriggers(rule.triggers)); setAuto(rule.auto ?? true); setErr('')
  }
  const chosenGroups = groups.filter(g => pickedGroups.includes(g.id))
  const platforms = selectionPlatforms(targets, picked, chosenGroups)
  const offered = keywordTriggers(targets, platforms)
  const chooseTrigger = offered.includes('dm')
  const chosen = chooseTrigger ? triggers.filter(x => offered.includes(x)) : offered
  const needs = keywordTextNeeds(targets, platforms, chosen).channels
  const withDm = needs.dm !== 'unused', withPublic = needs.public !== 'unused'
  const clean = (l: string[]) => l.map(x => x.trim()).filter(Boolean)
  const toggleTrigger = (x: KeywordTrigger) => setTriggers(l => (l.includes(x) ? l.filter(y => y !== x) : [...l, x]))
  const save = async () => {
    const list = words.split(/[,;\n]/).map(w => w.trim()).filter(Boolean)
    if (!list.length) return setErr(t('Écrivez au moins un mot.'))
    const body: KeywordRuleIn = {
      words: list, triggers: chosen, auto, accounts: picked, groups: pickedGroups,
      messages: withDm ? clean(messages) : [], public_replies: withPublic ? clean(publics) : [],
      public_replies_new: withDm && withPublic ? clean(publicsNew) : [],
    }
    const problem = keywordRuleProblem(targets, { ...body, triggers: chosen, groups: chosenGroups })
    if (problem) return setErr(problemText(problem))
    setErr(''); setBusy(true)
    try { await onSave(body) } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  return (
    <Sheet visible={visible} title={rule.id ? t('Modifier le mot-clé') : t('Ajouter un mot-clé')} onClose={onClose}
      footer={<Row><Button flex title={t('Annuler')} onPress={onClose} /><Button flex kind="primary" title={t('Enregistrer')} loading={busy} onPress={save} /></Row>}>
      <Field label={t('Mots qui déclenchent la réponse')} value={words} onChangeText={setWords} maxLength={300} placeholder="BETA, SHEET" autoCapitalize="characters" autoCorrect={false}
        hint={t('Séparés par des virgules. Majuscules et accents ignorés : BETA trouve aussi « beta » et « bêta ».')} />
      <View>
        <Label>{t('Où ce mot-clé s’applique')}</Label>
        <Txt small muted>{t('Seulement sur ces comptes : un « beta » écrit sous une vidéo d’un autre compte ne déclenche rien. Un groupe suit ses comptes, y compris ceux ajoutés plus tard.')}</Txt>
        {groups.length ? <Txt small bold style={{ marginTop: space.sm }}>{t('Groupes de comptes')}</Txt> : null}
        {groups.map(g => (
          <Choice key={`g${g.id}`} label={g.name} hint={t('{n} compte(s) concerné(s)', { n: keywordMembers(targets, g).length })}
            checked={pickedGroups.includes(g.id)} onPress={() => setPickedGroups(p => (p.includes(g.id) ? p.filter(x => x !== g.id) : [...p, g.id]))} />
        ))}
        <Txt small bold style={{ marginTop: space.sm }}>{t('Comptes')}</Txt>
        {accounts.map(a => {
          const k = `${a.platform}:${a.id}`
          return <Choice key={k} label={a.name || a.username || k} hint={PLATFORM_LABEL[a.platform]} checked={picked.includes(k)} onPress={() => setPicked(p => (p.includes(k) ? p.filter(x => x !== k) : [...p, k]))} />
        })}
      </View>
      {chooseTrigger ? (
        <View>
          <Label>{t('Ce qui déclenche la réponse')}</Label>
          {offered.map(x => (
            <Choice key={x} label={triggerLabel(x)} checked={triggers.includes(x)} onPress={() => toggleTrigger(x)}
              hint={x === 'dm' ? t('Réponse en message privé, seulement avec « Envoyer automatiquement ».') : undefined} />
          ))}
        </View>
      ) : null}
      {withDm ? (
        <Variants label={t('Message privé')} hint={t('{pseudo} = la personne. Plusieurs variantes : une est tirée au hasard pour chaque personne.')}
          items={messages} onChange={setMessages} max={1000} optional={needs.dm === 'optional'} />
      ) : null}
      {withPublic ? (
        <Variants label={t('Réponse publique sous le commentaire')}
          hint={withDm ? t('Par exemple « @{pseudo} regarde tes messages ! ». Envoyée après le message privé, à une personne qui vous a déjà écrit.')
            : t('{pseudo} = la personne. Plusieurs variantes : une est tirée au hasard pour chaque personne.')}
          items={publics} onChange={setPublics} max={300} optional={needs.public === 'optional'} />
      ) : null}
      {withDm && withPublic ? (
        <Variants label={t('Réponse publique pour un premier contact')}
          hint={t('La personne ne vous a jamais écrit : votre message peut arriver dans ses « demandes de messages ». Dites-lui d’y regarder. Vide : la réponse ci-dessus.')}
          items={publicsNew} onChange={setPublicsNew} max={300} optional />
      ) : null}
      <Choice label={t('Envoyer automatiquement')} checked={auto} onPress={() => setAuto(a => !a)}
        hint={t('Dès que le commentaire arrive, une seule fois par personne, dans le délai que le réseau autorise. Sinon, vous envoyez vous-même depuis la liste.')} />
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

export function RuleCard({ org, rule, canEdit: canEditPage, accounts, groups, targets, editAccounts, editGroups, selected, onSelect, onChanged }: {
  org: number | null; rule: KeywordRule; canEdit: boolean; accounts: Account[]; groups: G[]; targets: KeywordTargets | null; editAccounts: Account[]; editGroups: G[]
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
    ...rule.groups.map(id => groups.find(g => g.id === id)).filter(g => g !== undefined).map(g => t('Groupe « {g} »', { g: g.name })),
    ...rule.accounts.map(k => accounts.find(a => `${a.platform}:${a.id}` === k)).filter(a => a !== undefined).map(accountLabel),
  ]
  const triggers = ruleTriggers(rule.triggers)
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
      {triggers.includes('dm') ? <Peek label={t('Ce qui déclenche la réponse')} items={triggers.map(triggerLabel)} /> : null}
      <Peek label={t('Réglages du site')} items={settings} />
      <Peek label={t('Messages privés')} items={rule.messages} />
      {rule.messages.length ? (
        <>
          <Peek label={t('Réponses publiques (conversation ouverte)')} items={rule.public_replies} empty={t('aucune')} />
          <Peek label={t('Réponses publiques (premier contact)')} items={rule.public_replies_new} empty={rule.public_replies.length ? t('les mêmes') : t('aucune')} />
        </>
      ) : <Peek label={t('Réponses publiques')} items={rule.public_replies} empty={t('aucune')} />}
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
      {!webOnly ? <RuleSheet visible={edit} rule={rule} accounts={editAccounts} groups={editGroups} targets={targets} onClose={() => setEdit(false)}
        onSave={async b => { onChanged(await updateKeywordRule(org, rule.id, b)); setEdit(false) }} /> : null}
    </Card>
  )
}

export function useAddRule(org: number | null, onCreated: (r: KeywordRule) => void) {
  const [open, setOpen] = useState(false)
  return { open, setOpen, save: async (b: KeywordRuleIn) => { const r = await createKeywordRule(org, b); onCreated(r); setOpen(false) } }
}
