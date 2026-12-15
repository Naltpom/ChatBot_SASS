// Briques de l'écran Comptes et de la fiche compte (comme cm/src/apps/espace/accounts/AccountsPage.tsx et AccountSheet.tsx) :
// ligne d'un compte, pastilles de filtre, sections (≥ 50 comptes), bloc « À traiter » (comptes à reconnecter,
// changements de propriétaire proposés, demandes de reprise), changement de propriétaire.
import { useState } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import {
  acceptAccountRequest, acceptTransfer, cancelAccountRequest, cancelTransfer, declineAccountRequest, declineTransfer, disputeAccountRequest,
  transferAccount, PLATFORM_LABEL, type AccountRequest, type Group, type Platform, type Transfer,
} from '../../../lib/api'
import { short } from '../../../lib/format'
import { useNow } from '../../../lib/hooks'
import type { ManagedAccount } from '../../../lib/api-accounts'
import { Avatar, Button, Card, Chip, Field, Icon, Msg, PlatformLogo, Row, Sheet, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { showDialog } from '../../../ui/dialog'
import { t } from '../../../lib/i18n'
import { upgradeOf } from '../../../lib/platforms'
import { GroupAvatar } from '../../../ui/GroupAvatar'
import {
  akey, canReconnectAccount, initiallyOpen, isEmail, problemOf, sectionsOf, sectionState, stateOf, SECTION_PAGE, type Section,
} from './logic'
import { networkChips, networkLabel, postBlockedLabel, type NetworkFilter, type NetworkRow } from '../../../core/socle/networks.ts'
import { TwitchLogo } from './TwitchLogo'

const accName = (a: ManagedAccount) => a.name || a.username || PLATFORM_LABEL[a.platform]

/** Une ligne : avatar (logo de la plateforme en pastille), nom, état. Toute la ligne ouvre la fiche. */
/** `checked` (mode sélection) : une case au début, la ligne coche le compte au lieu d'ouvrir sa fiche. */
export function AccountLine({ a, onOpen, first, checked }: { a: ManagedAccount; onOpen: () => void; first?: boolean; checked?: boolean }) {
  const { c } = useTheme()
  const st = stateOf(a)
  const tone = { ok: c.ok, warn: c.warn, danger: c.danger, muted: c.muted }[st.tone]
  const name = accName(a)
  const followers = a.stats_available && a.stats?.followers != null ? a.stats.followers : null
  const blocked = postBlockedLabel(a)
  return (
    <Pressable onPress={onOpen} accessibilityRole={checked !== undefined ? 'checkbox' : 'button'} accessibilityState={checked !== undefined ? { checked } : undefined}
      accessibilityLabel={[name, PLATFORM_LABEL[a.platform], t(st.label), blocked ? t(blocked) : null].filter(Boolean).join(', ')}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 64, paddingVertical: space.sm,
        borderTopWidth: first ? 0 : StyleSheet.hairlineWidth, borderColor: c.border, opacity: pressed ? 0.6 : 1 })}>
      {checked !== undefined ? <Box on={checked} /> : null}
      <Avatar src={a.avatar_url} name={name} platform={a.platform} />
      <View style={{ flex: 1, minWidth: 0 }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.xs }}>
          <Txt bold numberOfLines={1} style={{ flexShrink: 1 }}>{name}</Txt>
          {blocked ? (
            <View style={{ paddingHorizontal: 8, paddingVertical: 1, borderRadius: 999, borderWidth: StyleSheet.hairlineWidth, borderColor: c.border, backgroundColor: c.surface2 }}>
              <Txt size={11} bold color={c.muted}>{t(blocked)}</Txt>
            </View>
          ) : null}
        </View>
        <Txt small muted numberOfLines={1}>
          <Txt small color={tone}>{t(st.label)}</Txt>
          {followers != null ? ` · ${t('{n} abonnés', { n: short(followers) })}` : ''}
          {a.owner && a.mine === false ? ` · ${t('de {owner}', { owner: a.owner })}` : ''}
        </Txt>
      </View>
      <Icon name="right" size={18} color={c.muted} />
    </Pressable>
  )
}

/** Pastilles de la liste unique de Mes réseaux (comptes et chaînes Twitch). */
export function FilterBar({ rows, value, onChange }: { rows: NetworkRow<ManagedAccount>[]; value: NetworkFilter; onChange: (f: NetworkFilter) => void }) {
  const { c } = useTheme()
  const chips = networkChips(rows)
  const label = (f: NetworkFilter) => (f === 'all' ? t('Tous') : f === 'todo' ? t('À traiter') : networkLabel(f))
  return (
    // Passe à la ligne plutôt que de couper une puce au bord de l'écran.
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }} accessibilityLabel={t('Filtrer les comptes')}>
      {chips.map(ch => (
        <Chip key={ch.value} selected={ch.value === value} onPress={() => onChange(ch.value)} label={`${label(ch.value)} ${ch.count}`}
          left={<>
            {ch.value === 'twitch' ? <TwitchLogo size={16} />
              : ch.value !== 'all' && ch.value !== 'todo' ? <PlatformLogo platform={ch.value as Platform} size={16} /> : null}
            {ch.alert ? <View accessibilityLabel={t('à traiter')} style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: c.danger }} /> : null}
          </>} />
      ))}
    </View>
  )
}

/** ≥ 50 comptes : sections par groupe (sinon par plateforme), repliables, affichées par tranches de 50. */
/** Case à cocher (sélection en lot) ; `some` : section en partie cochée. */
function Box({ on, some }: { on: boolean; some?: boolean }) {
  const { c } = useTheme()
  return (
    <View style={{ width: 22, height: 22, borderRadius: 6, borderWidth: on || some ? 0 : 1.5, borderColor: c.borderStrong,
      backgroundColor: on || some ? c.primary : 'transparent', alignItems: 'center', justifyContent: 'center' }}>
      {on ? <Icon name="check" size={14} color={c.onPrimary} strokeWidth={3} /> : some ? <View style={{ width: 10, height: 2, backgroundColor: c.onPrimary }} /> : null}
    </View>
  )
}

export type Selection = { selected: ReadonlySet<string>; onToggle: (k: string) => void; onToggleAll: (keys: string[]) => void }

export function Sections({ list, groups, onOpen, forceOpen, selection }: { list: ManagedAccount[]; groups: Group[]; onOpen: (a: ManagedAccount) => void; forceOpen: boolean; selection?: Selection | null }) {
  const { c } = useTheme()
  const sections = sectionsOf(list, groups)
  const [open, setOpen] = useState<Set<string>>(() => initiallyOpen(sections))
  const [limit, setLimit] = useState<Record<string, number>>({})
  const toggle = (k: string) => setOpen(s => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n })
  return (
    <View style={{ gap: space.sm }}>
      {sections.map(s => {
        const isOpen = forceOpen || open.has(s.key)
        const max = limit[s.key] ?? SECTION_PAGE
        const alerts = s.accounts.filter(a => problemOf(a)).length
        return (
          <Card key={s.key} style={{ paddingVertical: space.sm }}>
            <Row gap={space.sm}>
            {selection ? (() => {
              const keys = s.accounts.map(a => akey(a.platform, a.id))
              const st = sectionState(selection.selected, keys)
              return (
                <Pressable onPress={() => selection.onToggleAll(keys)} accessibilityRole="checkbox" accessibilityState={{ checked: st === 'all' ? true : st === 'some' ? 'mixed' : false }}
                  accessibilityLabel={t('Tout le groupe')} hitSlop={8}>
                  <Box on={st === 'all'} some={st === 'some'} />
                </Pressable>
              )
            })() : null}
            <Pressable onPress={() => toggle(s.key)} accessibilityRole="button" accessibilityState={{ expanded: isOpen }}
              style={{ flex: 1, flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 44 }}>
              <SectionTitle s={s} />
              <Txt small muted>{s.accounts.length}</Txt>
              {alerts ? <Txt small color={c.danger}>{t('{n} à traiter', { n: alerts })}</Txt> : null}
              <View style={{ flex: 1 }} />
              <View style={{ transform: [{ rotate: isOpen ? '180deg' : '0deg' }] }}><Icon name="down" size={18} color={c.muted} /></View>
            </Pressable>
            </Row>
            {isOpen ? s.accounts.slice(0, max).map((a, i) => {
              const k = akey(a.platform, a.id)
              return selection
                ? <AccountLine key={k} a={a} first={i === 0} checked={selection.selected.has(k)} onOpen={() => selection.onToggle(k)} />
                : <AccountLine key={k} a={a} first={i === 0} onOpen={() => onOpen(a)} />
            }) : null}
            {isOpen && s.accounts.length > max ? (
              <Button small title={t('Afficher {n} de plus', { n: Math.min(SECTION_PAGE, s.accounts.length - max) })}
                onPress={() => setLimit(l => ({ ...l, [s.key]: max + SECTION_PAGE }))} style={{ alignSelf: 'flex-start' }} />
            ) : null}
          </Card>
        )
      })}
    </View>
  )
}

function SectionTitle({ s }: { s: Section<ManagedAccount> }) {
  if (s.kind === 'group') return <><GroupAvatar group={s.group} /><Txt bold numberOfLines={1} style={{ flexShrink: 1 }}>{s.group.name}</Txt></>
  if (s.kind === 'platform') return <><PlatformLogo platform={s.platform} size={18} /><Txt bold>{PLATFORM_LABEL[s.platform]}</Txt></>
  return <Txt bold>{t('Sans groupe')}</Txt>
}

const REQUEST_STATUS: Record<AccountRequest['status'], string> = {
  pending: 'en attente de réponse', accepted: 'acceptée', declined: 'refusée', cancelled: 'annulée', expired: 'sans réponse',
}
/** Un compte à reconnecter (ou à qui donner les nouvelles permissions), avec son bouton. */
function ProblemRow({ a, busy, compact, onOpen, onReconnect }: {
  a: ManagedAccount; busy: string | null; compact?: boolean; onOpen: (a: ManagedAccount) => void; onReconnect: (a: ManagedAccount) => void
}) {
  const { c } = useTheme()
  const p = problemOf(a)
  const can = canReconnectAccount(a)
  return (
    <View style={{ gap: space.sm, paddingTop: space.sm, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
      <Row gap={space.md}>
        <Avatar src={a.avatar_url} name={accName(a)} platform={a.platform} size={32} />
        <Txt small style={{ flex: 1 }}>
          <Txt small bold onPress={() => onOpen(a)}>{accName(a)}</Txt>{' '}
          {compact ? <Txt small muted>{PLATFORM_LABEL[a.platform]}</Txt>
            : p === 'reconnect' ? t('Connexion expirée : les publications sur ce compte sont en pause.')
            : t(upgradeOf(a.platform).line)}
          {!can ? ` ${a.owner ? t('Demandez à {owner} de le reconnecter.', { owner: a.owner }) : t('Demandez au propriétaire de le reconnecter.')}` : ''}
        </Txt>
      </Row>
      {can ? <Button small kind="primary" title={p === 'reconnect' ? t('Reconnecter') : t('Activer')} loading={busy === a.platform}
        onPress={() => onReconnect(a)} style={{ alignSelf: 'flex-end' }} /> : null}
    </View>
  )
}

/** « À traiter » : seulement s'il y a quelque chose à faire, chaque ligne avec son bouton. En dessous, ce que
 *  j'attends des autres (proposition envoyée, demande de reprise envoyée). */
export function TodoBlock({ accounts, transfers, requests, busy, onOpen, onReconnect, onChanged }: {
  accounts: ManagedAccount[]; transfers: { incoming: Transfer[]; outgoing: Transfer[] } | null
  requests: { incoming: AccountRequest[]; outgoing: AccountRequest[] } | null; busy: string | null
  onOpen: (a: ManagedAccount) => void; onReconnect: (a: ManagedAccount) => void
  onChanged: (text: string | null, err?: string) => void
}) {
  const { c } = useTheme()
  const [dispute, setDispute] = useState<AccountRequest | null>(null)
  const [batch, setBatch] = useState<'reconnect' | 'permissions' | null>(null)
  const [text, setText] = useState('')
  const [working, setWorking] = useState(false)
  const now = useNow(30_000)
  const problems = accounts.filter(a => problemOf(a))
  const inT = transfers?.incoming || []
  const inR = requests?.incoming || []
  const outT = transfers?.outgoing || []
  const outR = (requests?.outgoing || []).filter(r => r.status === 'pending' || r.can_dispute || now - Date.parse(r.created_at) < 7 * 864e5)
  if (!problems.length && !inT.length && !inR.length && !outT.length && !outR.length) return null
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    setWorking(true)
    try { await fn(); onChanged(ok) } catch (e) { onChanged(null, (e as Error).message) } finally { setWorking(false) }
  }
  const nameOf = (x: { account_name: string | null; platform: Platform }) => `${x.account_name || t('Compte')} (${PLATFORM_LABEL[x.platform]})`
  const who = (r: AccountRequest) => r.requester?.name || r.requester?.email || t('Quelqu’un')
  const todo = problems.length + inT.length + inR.length
  const line = { gap: space.sm, paddingTop: space.sm, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border } as const
  return (
    <Card style={todo ? { borderLeftWidth: 3, borderLeftColor: c.danger } : undefined}>
      <Txt bold size={17} accessibilityRole="header">{todo ? t('À traiter') : t('En attente')}</Txt>
      {/* Une ligne par compte quand il est seul dans son cas ; sinon UNE ligne « 5 comptes à reconnecter » dont le
          bouton ouvre la petite liste (une reconnexion à la fois). Chaque compte reste une seule fois dans la liste. */}
      {(['reconnect', 'permissions'] as const).map(kind => {
        const list = problems.filter(a => problemOf(a) === kind)
        if (!list.length) return null
        if (list.length === 1) return <ProblemRow key={kind} a={list[0]} busy={busy} onOpen={onOpen} onReconnect={onReconnect} />
        return (
          <View key={kind} style={line}>
            <Txt small>
              <Txt small bold>{kind === 'reconnect' ? t('{n} comptes à reconnecter', { n: list.length }) : t('{n} comptes avec de nouvelles permissions', { n: list.length })}</Txt>{' '}
              {kind === 'reconnect' ? t('Connexion expirée : les publications sur ces comptes sont en pause.')
                : t('Reconnectez-les pour lire et répondre aux commentaires depuis Chapote.')}
            </Txt>
            <Button small kind="primary" title={kind === 'reconnect' ? t('Reconnecter') : t('Activer')} onPress={() => setBatch(kind)} style={{ alignSelf: 'flex-end' }} />
          </View>
        )
      })}
      <Sheet visible={!!batch} title={batch === 'permissions' ? t('Nouvelles permissions') : t('Comptes à reconnecter')} onClose={() => setBatch(null)}>
        <Txt small muted>{t('La page de connexion de la plateforme s’ouvre pour chaque compte ; revenez ici pour le suivant.')}</Txt>
        {problems.filter(a => problemOf(a) === batch).map(a => (
          <ProblemRow key={akey(a.platform, a.id)} a={a} busy={busy} compact onOpen={x => { setBatch(null); onOpen(x) }} onReconnect={onReconnect} />
        ))}
      </Sheet>
      {inT.map(tr => (
        <View key={`t${tr.id}`} style={line}>
          <Txt small>{t('{from} vous propose de devenir propriétaire de {account}.', { from: tr.from || t('Quelqu’un'), account: nameOf(tr) })}</Txt>
          <Row gap={space.sm}>
            <Button small kind="primary" title={t('Accepter')} flex disabled={working}
              onPress={() => act(() => acceptTransfer(tr.id, null), t('{account} est maintenant dans vos comptes.', { account: tr.account_name || PLATFORM_LABEL[tr.platform] }))} />
            <Button small title={t('Refuser')} flex disabled={working} onPress={() => act(() => declineTransfer(tr.id), t('Proposition refusée.'))} />
          </Row>
        </View>
      ))}
      {inR.map(r => (
        <View key={`r${r.id}`} style={line}>
          <Txt small>{t('{who} demande à reprendre {account}. Cette personne vient de se connecter au compte chez {platform}.', {
            who: who(r) + (r.requester?.name && r.requester.email ? ` (${r.requester.email})` : ''), account: nameOf(r), platform: PLATFORM_LABEL[r.platform] })}</Txt>
          {r.message ? <Txt small muted>« {r.message} »</Txt> : null}
          <Row gap={space.sm}>
            <Button small kind="primary" title={t('Accepter')} flex disabled={working} onPress={() => showDialog(t('Donner {account} à {who} ?', { account: nameOf(r), who: who(r) }),
              t('Le compte part avec ses publications à venir ; l’historique reste chez vous.'), [
                { text: t('Annuler'), style: 'cancel' },
                { text: t('Accepter'), onPress: () => act(() => acceptAccountRequest(r.id), t('{account} a été transféré.', { account: nameOf(r) })) },
              ])} />
            <Button small title={t('Refuser')} flex disabled={working} onPress={() => showDialog(t('Refuser la demande ?'),
              t('Le compte reste chez vous. La personne pourra s’adresser au support de Chapote.'), [
                { text: t('Annuler'), style: 'cancel' },
                { text: t('Refuser'), style: 'destructive', onPress: () => act(() => declineAccountRequest(r.id), t('Demande refusée.')) },
              ])} />
          </Row>
        </View>
      ))}
      {outT.map(tr => (
        <View key={`ot${tr.id}`} style={line}>
          <Txt small muted>{t('Changement de propriétaire proposé à {email} : {account}.', { email: tr.to_email, account: nameOf(tr) })}</Txt>
          <Button small title={t('Annuler')} disabled={working} style={{ alignSelf: 'flex-start' }}
            accessibilityLabel={t('Annuler la proposition pour {account}', { account: nameOf(tr) })}
            onPress={() => act(() => cancelTransfer(tr.id), t('Proposition annulée.'))} />
        </View>
      ))}
      {outR.map(r => (
        <View key={`or${r.id}`} style={line}>
          <Txt small muted>
            {t('Votre demande pour {account} : {status}.', { account: nameOf(r), status: t(REQUEST_STATUS[r.status]) })}
            {r.disputed ? ` ${t('Réclamation envoyée : le support vous répond par e-mail.')}`
              : r.status === 'pending' && !r.can_dispute ? ` ${t('La personne a 7 jours pour répondre ; réclamation possible au bout de 3 jours sans réponse.')}` : ''}
          </Txt>
          <Row gap={space.sm} wrap>
            {r.can_dispute ? <Button small title={t('Faire une réclamation')} disabled={working} onPress={() => { setText(''); setDispute(r) }} /> : null}
            {r.status === 'pending' ? <Button small kind="ghost" title={t('Annuler la demande')} disabled={working}
              onPress={() => act(() => cancelAccountRequest(r.id), t('Demande annulée.'))} /> : null}
          </Row>
        </View>
      ))}
      <Sheet visible={!!dispute} title={t('Réclamation au support')} onClose={() => setDispute(null)}>
        <Txt muted>{t('Expliquez pourquoi ce compte vous revient (par exemple : c’est votre marque, la personne a quitté l’équipe). Le support de Chapote vérifie et vous répond par e-mail.')}</Txt>
        <Field label={t('Votre message')} value={text} onChangeText={setText} multiline maxLength={2000} placeholder={t('Au moins quelques mots')} />
        <Button kind="primary" title={t('Envoyer au support')} disabled={working || text.trim().length < 10} onPress={() => {
          const r = dispute
          if (!r) return
          setDispute(null)
          act(() => disputeAccountRequest(r.id, text.trim()), t('Réclamation envoyée au support : réponse par e-mail sous 5 jours ouvrés.'))
        }} />
      </Sheet>
    </Card>
  )
}

/** Changer de propriétaire : vers une autre personne, qui doit accepter. Rien ne change d'ici là. */
export function ChangeOwnerSheet({ a, visible, onClose, onDone }: { a: ManagedAccount; visible: boolean; onClose: () => void; onDone: (text: string) => void }) {
  const [email, setEmail] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const name = accName(a)
  const submit = async () => {
    setErr('')
    if (!isEmail(email)) { setErr(t('Adresse e-mail invalide.')); return }
    setBusy(true)
    try {
      await transferAccount(a.org_id ?? null, a, { to_email: email.trim() })
      setEmail('')
      onDone(t('Proposition envoyée à {email} : {account} changera de propriétaire quand cette personne acceptera.', { email: email.trim(), account: name }))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Sheet visible={visible} title={t('Changer de propriétaire')} onClose={onClose}
      footer={<Row gap={space.sm}>
        <Button title={t('Annuler')} onPress={onClose} flex />
        <Button kind="primary" title={t('Proposer')} loading={busy} disabled={!email.trim()} onPress={submit} flex />
      </Row>}>
      <Txt small muted>{t('{account} partira chez cette personne avec son planning à venir, ses chiffres et ses vidéos. Les publications déjà parties restent dans votre historique.', { account: name })}</Txt>
      <Field label={t('Adresse e-mail de la personne')} value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" autoCorrect={false}
        autoFocus hint={t('Elle verra la proposition sur sa page Comptes et aura 14 jours pour l’accepter. Rien ne change d’ici là.')} />
      {err ? <Msg kind="err">{err}</Msg> : null}
    </Sheet>
  )
}
