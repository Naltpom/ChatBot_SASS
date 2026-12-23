// Actions en lot de l'écran Comptes (à partir de 50 comptes), comme le site (cm/src/apps/espace/accounts/AccountsBulk.tsx) :
// - « Ajouter à un groupe » : un groupe dont je suis admin, ou un nouveau groupe ; un seul appel au serveur
//   (POST /api/cm/groups/add-accounts), qui dit compte par compte ce qui n'a pas pu entrer (rien d'ignoré en silence) ;
// - suivi de la reconnexion en lot : « Compte 3 sur 12 », la page de la plateforme (navigateur) pour chaque compte
//   (une émission de podcast se reconnecte sur place), « Passer », « Arrêter ». Règles de la file : core/apps/espace/accounts/reconnect.ts ; elle est gardée dans AsyncStorage.
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { View } from 'react-native'
import { addAccountsToGroup, openAuthorize, PLATFORM_LABEL, startOAuth, type Platform } from '../../../lib/api'
import type { ManagedAccount } from '../../../lib/api-accounts'
import type { ManagedGroup } from '../../../lib/api-sharing'
import { useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { Avatar, Button, Card, Field, Msg, Row, SearchField, Seg, Sheet, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { Choice } from '../../../ui/choices'
import { akey, groupAddReport, groupChoices, joinableGroups, newGroupOrg, splitForGroup } from './logic'
import { defaultGroupName } from '../../../core/socle/groups.ts'
import { current, finished, itemKey, launch, progress, recordFailure, recordReturn, shouldAutoOpen, skip, type ReconnectQueue } from '../../../core/apps/espace/accounts/reconnect.ts'
import { reconnectShow } from './podcasts/api'
import { isOAuth } from '../../../lib/platforms'
import { GroupAvatar } from '../../../ui/GroupAvatar'
import { useChangedOrMount } from '../../../lib/hooks'

type Flash = { kind: 'ok' | 'info' | 'err'; text: string }
/** Plafond d'un groupe (MAX_GROUP_ACCOUNTS côté serveur). */
const GROUP_MAX = 200
const nComptes = (n: number) => (n > 1 ? t('{n} comptes', { n }) : t('{n} compte', { n }))

/** Le bouton « Ajouter à un groupe » a-t-il un sens : un groupe où ajouter, ou un nouveau groupe possible. */
export function canAddToGroup(picked: ManagedAccount[], groups: ManagedGroup[], spaces: { org_id: number | null; cm_role?: string }[]) {
  return picked.length > 0 && (groupChoices(groups).length > 0 || newGroupOrg(picked, spaces) !== undefined)
}

/** `existingOnly` : depuis la fiche d'un compte, seulement les groupes existants qui peuvent le recevoir (« Nouveau
 *  groupe avec ce compte » a son propre bouton, avec photo et description). */
export function AddToGroupSheet({ picked, existingOnly, onClose, onDone }: { picked: ManagedAccount[]; existingOnly?: boolean; onClose: () => void; onDone: (m: Flash) => void }) {
  const { groups, spaces, reloadGroups } = useSession()
  const choices = existingOnly ? joinableGroups(groups as ManagedGroup[], picked) : groupChoices(groups as ManagedGroup[])
  const createOrg = existingOnly ? undefined : newGroupOrg(picked, spaces)
  const [mode, setMode] = useState<'existing' | 'new'>(choices.length ? 'existing' : 'new')
  const [gid, setGid] = useState<number | null>(choices.length === 1 ? choices[0].id : null)
  const [gq, setGq] = useState('')
  // Nouveau groupe : titre proposé = nom du premier compte qui peut y entrer (modifiable), comme sa photo par défaut.
  const [name, setName] = useState(() => defaultGroupName(splitForGroup(picked, createOrg).send[0]))
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const target = mode === 'existing' ? choices.find(g => g.id === gid) ?? null : null
  const org = mode === 'existing' ? (target ? target.org_id ?? null : undefined) : createOrg
  const split = splitForGroup(picked, org)
  const shown = choices.filter(g => !gq.trim() || g.name.toLowerCase().includes(gq.trim().toLowerCase()))
  const ready = !busy && split.send.length > 0 && (mode === 'existing' ? target != null : createOrg !== undefined && name.trim().length > 0)

  const submit = async () => {
    setErr('')
    if (!ready) return
    const dest = mode !== 'existing' ? { group_name: name.trim() } : target ? { group_id: target.id } : null
    if (!dest) return
    setBusy(true)               // deux appuis : un seul envoi (un nouveau groupe ne doit pas être créé deux fois)
    try {
      const r = await addAccountsToGroup(org ?? null, dest,
        split.send.map(a => ({ platform: a.platform, account_id: a.id })))
      const rep = groupAddReport(r.counts, split.otherOwner.length)
      const parts = [rep.added > 1 ? t('{n} comptes ajoutés à « {group} »', { n: rep.added, group: r.group.name })
        : t('{n} compte ajouté à « {group} »', { n: rep.added, group: r.group.name })]
      if (rep.already) parts.push(t('{n} déjà dans le groupe', { n: rep.already }))
      if (rep.notYours) parts.push(t('{n} non ajouté(s) : seul leur propriétaire peut les mettre dans ce groupe', { n: rep.notYours }))
      if (rep.elsewhere) parts.push(t('{n} non ajouté(s) : comptes d’un autre propriétaire ou déconnectés', { n: rep.elsewhere }))
      if (rep.full) parts.push(t('{n} non ajouté(s) : le groupe est complet ({max} comptes au plus)', { n: rep.full, max: GROUP_MAX }))
      await reloadGroups()
      onDone({ kind: rep.complete ? 'ok' : 'info', text: parts.join(' · ') + '.' })
    } catch (e) { setErr((e as Error).message); setBusy(false) }
  }

  return (
    <Sheet visible title={existingOnly ? t('Ajouter à un groupe existant') : t('Ajouter à un groupe')} onClose={onClose}
      footer={<Row gap={space.sm}><Button title={t('Annuler')} onPress={onClose} flex /><Button kind="primary" icon="plus" title={t('Ajouter ({n})', { n: org === undefined ? picked.length : split.send.length })} disabled={!ready} loading={busy} onPress={submit} flex /></Row>}>
      {!existingOnly ? <Txt small muted>{picked.length > 1 ? t('{n} sélectionnés', { n: picked.length }) : t('{n} sélectionné', { n: picked.length })}</Txt> : null}
      {choices.length > 0 && createOrg !== undefined ? (
        <Seg<'existing' | 'new'> label={t('Groupe')} value={mode} onChange={setMode}
          options={[['existing', t('Un groupe existant')], ['new', t('Nouveau groupe')]]} />
      ) : null}
      {mode === 'existing' ? (
        <View accessibilityRole="radiogroup" accessibilityLabel={t('Groupe')}>
          {choices.length >= 15 ? <SearchField value={gq} onChangeText={setGq} placeholder={t('Rechercher un groupe')} /> : null}
          {shown.map(g => <Choice key={g.id} radio label={g.name} hint={nComptes(g.accounts.length)} checked={gid === g.id} left={<GroupAvatar group={g} size={28} />} onPress={() => setGid(g.id)} />)}
        </View>
      ) : (
        <Field label={t('Nom du nouveau groupe')} value={name} onChangeText={setName} maxLength={60} placeholder={t('Ex. Client A, Montage')} autoFocus
          hint={t('Proposé d’après le premier compte, comme la photo du groupe : modifiables ensuite dans Mes réseaux › Groupes.')} />
      )}
      {org !== undefined && split.otherOwner.length > 0 ? (
        <Txt small muted>
          {split.send.length
            ? t('{n} compte(s) d’un autre propriétaire n’entreront pas dans ce groupe : un groupe réunit les comptes d’un même propriétaire.', { n: split.otherOwner.length })
            : t('Aucun des comptes choisis ne peut entrer dans ce groupe : ils sont à un autre propriétaire.')}
        </Txt>
      ) : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
    </Sheet>
  )
}

/** Secondes avant d'ouvrir tout seul le compte suivant (le temps de « Passer » ou « Arrêter »). */
const AUTO_DELAY = 5

/** Suivi de la reconnexion en lot, en haut de l'écran Comptes. `onChange` garde la file. */
export function ReconnectPanel({ queue, accounts, hint, onChange, onStop, focused = true }: {
  queue: ReconnectQueue; accounts: ManagedAccount[]; hint: (p: Platform) => string | null
  onChange: (q: ReconnectQueue) => void; onStop: (q: ReconnectQueue) => void
  /** L'écran Comptes est devant : le compte suivant ne s'ouvre pas tout seul derrière un autre écran (oauth-return…). */
  focused?: boolean
}) {
  const { c } = useTheme()
  const item = current(queue)
  const pr = progress(queue)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [secs, setSecs] = useState<number | null>(null)
  const latest = useRef(queue)
  useLayoutEffect(() => { latest.current = queue })
  const auto = focused && shouldAutoOpen(queue) && pr.done + pr.skipped > 0 && !busy && !err
  const a = item ? accounts.find(x => akey(x.platform, x.id) === itemKey(item)) : undefined
  const name = item ? item.name || PLATFORM_LABEL[item.platform] : ''

  const go = async () => {
    const q = latest.current, it = current(q)
    if (!it) return
    setBusy(true); setErr(''); setSecs(null)
    try {
      // Émission de podcast : reconnectée sur place, sans page d'autorisation.
      if (!isOAuth(it.platform)) {
        await reconnectShow(it.org_id, it.id)
        onChange(recordReturn(launch(q, Date.now()), it.platform, it.id, Date.now()))
        return
      }
      const r = await startOAuth(it.platform, it.org_id)
      onChange(launch(q, Date.now()))
      await openAuthorize(r.authorize_url)
    } catch (e) { setErr((e as Error).message); onChange(recordFailure(q, Date.now())) } finally { setBusy(false) }
  }
  // Après un compte réussi ou passé : le suivant s'ouvre au bout de quelques secondes.
  const key = item ? itemKey(item) : ''
  const countdown = useChangedOrMount(auto, key)
  if (countdown) setSecs(auto ? AUTO_DELAY : null)
  const goLatest = useRef<(() => Promise<void>) | null>(null)
  useLayoutEffect(() => { goLatest.current = auto ? go : null })
  useEffect(() => {
    if (!auto) return
    let left = AUTO_DELAY
    const id = setInterval(() => {
      left -= 1
      setSecs(left)
      if (left === 0) goLatest.current?.()
    }, 1000)
    return () => clearInterval(id)
  }, [auto, key])

  if (finished(queue) || !item) {
    return (
      <Card>
        <Txt bold>{t('Reconnexion terminée')}</Txt>
        <Txt small>{t('{done} reconnecté(s), {skipped} passé(s).', { done: pr.done, skipped: pr.skipped })}</Txt>
        <Blocked queue={queue} />
        <Button small title={t('Fermer')} onPress={() => onStop(queue)} style={{ alignSelf: 'flex-start' }} />
      </Card>
    )
  }
  const h = hint(item.platform)
  return (
    <Card style={{ borderColor: c.primary }}>
      <Row style={{ justifyContent: 'space-between' }}>
        <Txt bold>{t('Reconnexion des comptes')}</Txt>
        <Txt small muted>{t('Compte {i} sur {n}', { i: pr.index, n: pr.total })}</Txt>
      </Row>
      <View accessibilityRole="progressbar" accessibilityLabel={t('Compte {i} sur {n}', { i: pr.index, n: pr.total })}
        accessibilityValue={{ min: 0, max: pr.total, now: pr.done + pr.skipped }}
        style={{ height: 6, borderRadius: 3, backgroundColor: c.border, overflow: 'hidden' }}>
        <View style={{ height: 6, width: `${Math.round(((pr.done + pr.skipped) / Math.max(1, pr.total)) * 100)}%`, backgroundColor: c.primary }} />
      </View>
      <Row gap={space.md}>
        <Avatar src={a?.avatar_url} name={name} platform={item.platform} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt bold numberOfLines={1}>{name}</Txt>
          <Txt small muted>{PLATFORM_LABEL[item.platform]}</Txt>
        </View>
      </Row>
      {queue.note === 'other' ? <Msg>{t('Ce n’est pas {name} qui a été reconnecté. Sur la page de {platform}, connectez-vous avec ce compte, ou passez au suivant.', { name, platform: PLATFORM_LABEL[item.platform] })}</Msg>
        : queue.note === 'unchanged' ? <Msg>{t('{name} n’est pas encore reconnecté. Réessayez, ou passez au suivant.', { name })}</Msg>
        : queue.note === 'failed' && !err ? <Msg kind="err">{t('La reconnexion de {name} n’a pas abouti. Réessayez, ou passez au suivant.', { name })}</Msg>
        : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {secs != null && secs > 0 ? <Txt small muted>{t('La page de connexion de {platform} s’ouvre dans {n} s.', { platform: PLATFORM_LABEL[item.platform], n: secs })}</Txt> : null}
      <Txt small muted>{t('Sur la page de {platform}, connectez-vous avec ce compte-là.', { platform: PLATFORM_LABEL[item.platform] })}{h ? ` ${h}` : ''}</Txt>
      <Row wrap>
        <Button small kind="primary" icon="refresh" loading={busy} title={queue.note || err ? t('Réessayer') : t('Reconnecter {name}', { name })} onPress={go} />
        <Button small title={t('Passer')} disabled={busy} onPress={() => { setErr(''); onChange(skip(queue, Date.now())) }} />
        <Button small kind="ghost" title={t('Arrêter')} onPress={() => onStop(queue)} />
      </Row>
      <Blocked queue={queue} />
    </Card>
  )
}

/** Comptes écartés au départ : seul leur propriétaire peut les reconnecter. */
function Blocked({ queue }: { queue: ReconnectQueue }) {
  if (!queue.blocked.length) return null
  return (
    <View style={{ gap: 2 }}>
      <Txt small muted>{t('{n} compte(s) écarté(s) : seul leur propriétaire peut les reconnecter', { n: queue.blocked.length })}</Txt>
      {queue.blocked.slice(0, 20).map((b, i) => (
        <Txt key={i} small faint>• {b.name || t('Compte')} · {b.owner ? t('Demandez à {owner} de le reconnecter.', { owner: b.owner }) : t('Demandez au propriétaire de le reconnecter.')}</Txt>
      ))}
      {queue.blocked.length > 20 ? <Txt small faint>…</Txt> : null}
    </View>
  )
}
