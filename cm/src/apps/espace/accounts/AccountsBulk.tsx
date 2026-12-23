// Actions en lot de la page Comptes (à partir de 50 comptes) qui ont besoin d'une fenêtre ou d'un suivi :
// - « Ajouter à un groupe » : un groupe dont je suis admin, ou un nouveau groupe ; un seul appel au serveur
//   (POST /api/cm/groups/add-accounts), qui dit compte par compte ce qui n'a pas pu entrer (rien d'ignoré en silence) ;
// - suivi de la reconnexion en lot : « Compte 3 sur 12 », la page de la plateforme pour chaque compte (une émission
//   de podcast se reconnecte sans quitter la page), « Passer », « Arrêter ». Règles de la file : core/apps/espace/accounts/reconnect.ts ; elle est gardée dans sessionStorage (reconnect-store.ts).
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { PLATFORM_LABEL, startOAuth, type Platform } from '../../../lib/api'
import { addAccountsToGroup } from './api'
import type { ManagedAccount } from './api'
import type { ManagedGroup } from '../sharing'
import { SearchBox } from '../../../ui/list'
import { Avatar, Icon, Msg, Seg, Sheet } from '../../../ui/ui'
import { useSession } from '../../../lib/session'
import { useChangedOrMount } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'
import { reconnectShow } from './podcasts-api'
import { accountKey, connectsByForm, groupAddReport, groupChoices, joinableGroups, newGroupOrg, splitForGroup } from './accounts-logic'
import { defaultGroupName } from '../../../core/socle/groups.ts'
import { current, finished, itemKey, launch, progress, recordFailure, recordReturn, shouldAutoOpen, skip, type ReconnectQueue } from '../../../core/apps/espace/accounts/reconnect.ts'
import { GroupAvatar } from '../../../ui/GroupAvatar'

type Flash = { kind: 'ok' | 'info' | 'err'; text: string }
/** Plafond d'un groupe (MAX_GROUP_ACCOUNTS côté serveur). */
const GROUP_MAX = 200
const n_comptes = (n: number) => (n > 1 ? t('{n} comptes', { n }) : t('{n} compte', { n }))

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

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    if (!ready) return
    const dest = mode !== 'existing' ? { group_name: name.trim() } : target ? { group_id: target.id } : null
    if (!dest) return
    setBusy(true)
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
    } catch (ex) { setErr((ex as Error).message); setBusy(false) }
  }

  return (
    <Sheet title={existingOnly ? t('Ajouter à un groupe existant') : t('Ajouter à un groupe')} onClose={onClose} labelledBy="atg-title">
      <form className="col" style={{ gap: 16 }} onSubmit={submit}>
        {!existingOnly && <p className="small muted" style={{ margin: 0 }}>{picked.length > 1 ? t('{n} sélectionnés', { n: picked.length }) : t('{n} sélectionné', { n: picked.length })}</p>}
        {choices.length > 0 && createOrg !== undefined && (
          <Seg<'existing' | 'new'> label={t('Groupe')} value={mode} onChange={setMode}
               options={[['existing', t('Un groupe existant')], ['new', t('Nouveau groupe')]]} />
        )}
        {mode === 'existing' ? (
          <div className="col" style={{ gap: 4 }} role="radiogroup" aria-label={t('Groupe')}>
            {choices.length >= 15 && <SearchBox value={gq} onChange={setGq} label={t('Rechercher un groupe')} />}
            {shown.map(g => (
              <label key={g.id} className="check" style={{ alignItems: 'center', paddingTop: 0, minHeight: 44 }}>
                <input type="radio" name="atg-group" checked={gid === g.id} onChange={() => setGid(g.id)} style={{ marginTop: 0 }} />
                <GroupAvatar group={g} size={28} />
                <span className="grow ellipsis">{g.name}</span>
                <span className="tiny muted">{n_comptes(g.accounts.length)}</span>
              </label>
            ))}
          </div>
        ) : (
          <label className="field">{t('Nom du nouveau groupe')}
            <input className="input" value={name} maxLength={60} onChange={e => setName(e.target.value)} required autoFocus placeholder={t('Ex. Client A, Montage')} />
            <span className="field-hint">{t('Proposé d’après le premier compte, comme la photo du groupe : modifiables ensuite dans Mes réseaux › Groupes.')}</span>
          </label>
        )}
        {org !== undefined && split.otherOwner.length > 0 && (
          <p className="tiny muted" style={{ margin: 0 }}>
            {split.send.length
              ? t('{n} compte(s) d’un autre propriétaire n’entreront pas dans ce groupe : un groupe réunit les comptes d’un même propriétaire.', { n: split.otherOwner.length })
              : t('Aucun des comptes choisis ne peut entrer dans ce groupe : ils sont à un autre propriétaire.')}
          </p>
        )}
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row-nw">
          <button type="button" className="btn grow" onClick={onClose}>{t('Annuler')}</button>
          <button className="btn btn-primary grow" disabled={!ready}><Icon name="plus" size={16} />{t('Ajouter ({n})', { n: org === undefined ? picked.length : split.send.length })}</button>
        </div>
      </form>
    </Sheet>
  )
}

/** Secondes avant d'ouvrir tout seul le compte suivant (le temps de « Passer » ou « Arrêter »). */
const AUTO_DELAY = 5

/** Suivi de la reconnexion en lot, en haut de la page Comptes. `onChange` garde la file (null : terminée, arrêtée).
 *  `onReload` relit les comptes et la session après une reconnexion faite sans quitter la page (émission). */
export function ReconnectPanel({ queue, accounts, hint, onChange, onStop, onReload }: {
  queue: ReconnectQueue; accounts: ManagedAccount[]; hint: (p: Platform) => string | null
  onChange: (q: ReconnectQueue) => void; onStop: (q: ReconnectQueue) => void; onReload: () => void
}) {
  const item = current(queue)
  const pr = progress(queue)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [secs, setSecs] = useState<number | null>(null)
  const latest = useRef(queue)
  useLayoutEffect(() => { latest.current = queue })
  const auto = shouldAutoOpen(queue) && pr.done + pr.skipped > 0 && !busy && !err
  const a = item ? accounts.find(x => accountKey(x) === itemKey(item)) : undefined
  const name = item ? item.name || PLATFORM_LABEL[item.platform] : ''

  const go = async () => {
    const q = latest.current, it = current(q)
    if (!it) return
    setBusy(true); setErr(''); setSecs(null)
    try {
      if (connectsByForm(it.platform)) {
        await reconnectShow(it.id, it.org_id)
        onChange(recordReturn(q, it.platform, it.id, Date.now()))
        onReload()
        setBusy(false)
        return
      }
      const r = await startOAuth(it.platform, it.org_id)
      onChange(launch(q, Date.now()))
      window.location.assign(r.authorize_url)
    } catch (e) { setErr((e as Error).message); onChange(recordFailure(q, Date.now())); setBusy(false) }
  }
  const latestGo = useRef<(() => Promise<void>) | null>(null)
  useLayoutEffect(() => { latestGo.current = auto ? go : null })
  // Après un compte réussi ou passé : le suivant s'ouvre au bout de quelques secondes.
  const key = item ? itemKey(item) : ''
  const countdownChanged = useChangedOrMount(auto, key)
  if (countdownChanged) setSecs(auto ? AUTO_DELAY : null)
  useEffect(() => {
    if (!auto) return
    let left = AUTO_DELAY
    const id = window.setInterval(() => {
      left -= 1
      setSecs(left)
      if (left === 0) latestGo.current?.()
    }, 1000)
    return () => window.clearInterval(id)
  }, [auto, key])
  // Retour arrière depuis la page de la plateforme, page restaurée telle quelle par le navigateur (cache « précédent ») :
  // les boutons ne doivent pas rester bloqués sur « en cours ».
  useEffect(() => {
    const restored = (e: PageTransitionEvent) => { if (e.persisted) setBusy(false) }
    window.addEventListener('pageshow', restored)
    return () => window.removeEventListener('pageshow', restored)
  }, [])

  if (finished(queue) || !item) {
    return (
      <section className="card col acc-reco" aria-labelledby="reco-title" aria-live="polite">
        <h2 id="reco-title">{t('Reconnexion terminée')}</h2>
        <p className="small" style={{ margin: 0 }}>{t('{done} reconnecté(s), {skipped} passé(s).', { done: pr.done, skipped: pr.skipped })}</p>
        <Blocked queue={queue} />
        <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => onStop(queue)}>{t('Fermer')}</button>
      </section>
    )
  }
  const h = hint(item.platform)
  return (
    <section className="card col acc-reco" aria-labelledby="reco-title">
      <div className="row-nw" style={{ gap: 8, justifyContent: 'space-between' }}>
        <h2 id="reco-title" style={{ margin: 0 }}>{t('Reconnexion des comptes')}</h2>
        <span className="small muted" aria-live="polite">{t('Compte {i} sur {n}', { i: pr.index, n: pr.total })}</span>
      </div>
      <progress className="acc-reco-bar" max={pr.total} value={pr.done + pr.skipped} aria-label={t('Compte {i} sur {n}', { i: pr.index, n: pr.total })} />
      <div className="row-nw" style={{ gap: 12 }}>
        <Avatar src={a?.avatar_url} name={name} platform={item.platform} />
        <div className="col" style={{ gap: 0, minWidth: 0 }}>
          <span className="strong ellipsis">{name}</span>
          <span className="tiny muted">{PLATFORM_LABEL[item.platform]}</span>
        </div>
      </div>
      <div aria-live="polite">
        {queue.note === 'other' ? <Msg kind="info">{t('Ce n’est pas {name} qui a été reconnecté. Sur la page de {platform}, connectez-vous avec ce compte, ou passez au suivant.', { name, platform: PLATFORM_LABEL[item.platform] })}</Msg>
          : queue.note === 'unchanged' ? <Msg kind="info">{t('{name} n’est pas encore reconnecté. Réessayez, ou passez au suivant.', { name })}</Msg>
          : queue.note === 'failed' && !err ? <Msg kind="err">{t('La reconnexion de {name} n’a pas abouti. Réessayez, ou passez au suivant.', { name })}</Msg>
          : null}
        {err && <Msg kind="err">{err}</Msg>}
        {secs != null && secs > 0 && <p className="small muted" style={{ margin: 0 }}>{t('La page de connexion de {platform} s’ouvre dans {n} s.', { platform: PLATFORM_LABEL[item.platform], n: secs })}</p>}
      </div>
      <p className="tiny muted" style={{ margin: 0 }}>{t('Sur la page de {platform}, connectez-vous avec ce compte-là.', { platform: PLATFORM_LABEL[item.platform] })}{h ? ` ${h}` : ''}</p>
      <div className="row" style={{ gap: 8 }}>
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={go}>
          <Icon name="refresh" size={16} />{queue.note || err ? t('Réessayer') : t('Reconnecter {name}', { name })}
        </button>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => { setErr(''); onChange(skip(queue, Date.now())) }}>{t('Passer')}</button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => onStop(queue)}>{t('Arrêter')}</button>
      </div>
      <Blocked queue={queue} />
    </section>
  )
}

/** Comptes écartés au départ : seul leur propriétaire peut les reconnecter. */
function Blocked({ queue }: { queue: ReconnectQueue }) {
  if (!queue.blocked.length) return null
  return (
    <details className="tiny muted">
      <summary style={{ cursor: 'pointer' }}>{t('{n} compte(s) écarté(s) : seul leur propriétaire peut les reconnecter', { n: queue.blocked.length })}</summary>
      <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
        {queue.blocked.map((b, i) => (
          <li key={i}>{b.name || t('Compte')} · {b.owner ? t('Demandez à {owner} de le reconnecter.', { owner: b.owner }) : t('Demandez au propriétaire de le reconnecter.')}</li>
        ))}
      </ul>
    </details>
  )
}
