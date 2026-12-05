// Réglages → Assistant IA (/reglages/assistant-ia ; docs/CM_MCP.md, §3) : accord IA de l'utilisateur, ce qu'il autorise, et le
// tableau de permissions de chaque compte (modifiable par son possesseur, en lecture seule pour les
// personnes invitées). Retirer l'accord se fait en un geste et prend effet tout de suite.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  eraseAiConversations, getAiStatus, PLATFORM_LABEL, putAiConsent, putAiPermissions,
  type AiAccount, type AiKind, type AiStatus,
} from '../api'
import { Icon, Msg } from '../components/ui'
import { confirmDialog } from '../components/confirm'
import { SetHead } from './settings/shared'
import { t } from '../i18n'

const KINDS: { id: AiKind; label: string; hint: string }[] = [
  { id: 'stats', label: 'Statistiques', hint: 'Vues, j’aime, partages, enregistrements, abonnés.' },
  { id: 'planning', label: 'Planning et statuts', hint: 'Publications à venir, publiées, en échec.' },
  { id: 'captions', label: 'Titres et légendes', hint: 'Désactivé par défaut : ils peuvent contenir des noms de personnes.' },
]

export default function AssistantSettings() {
  const [st, setSt] = useState<AiStatus | null>(null)
  const [off, setOff] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [done, setDone] = useState('')

  useEffect(() => { getAiStatus().then(setSt).catch(e => (e.status === 404 ? setOff(true) : setErr(e.message))) }, [])
  useEffect(() => { if (!done) return; const t = setTimeout(() => setDone(''), 2000); return () => clearTimeout(t) }, [done])

  const run = async (fn: () => Promise<AiStatus | undefined> | Promise<void>, msg = t('Enregistré')) => {
    setBusy(true); setErr('')
    try { const r = await fn(); if (r) setSt(r); setDone(msg) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  if (off) return <><SetHead title={t('Assistant IA')} /><Msg kind="info">{t('L’assistant sur vos données n’est pas encore proposé.')}</Msg></>
  if (!st) return <div className="col" aria-busy="true"><SetHead title={t('Assistant IA')} />{err && <Msg kind="err">{err}</Msg>}</div>

  const c = st.consent
  const provider = st.provider || t('notre prestataire d’IA')
  const toggleExcluded = (a: AiAccount) => run(() => putAiConsent({
    excluded_accounts: a.excluded ? c.excluded_accounts.filter(k => k !== a.key) : [...c.excluded_accounts, a.key] }))
  const setPerm = (a: AiAccount, kind: AiKind, value: boolean) => {
    const cur = a.permissions || { stats: true, planning: true, captions: false }
    const [platform, id] = a.key.split(':')
    return run(() => putAiPermissions(platform as AiAccount['platform'], Number(id), { ...cur, [kind]: value }))
  }
  const erase = async () => {
    if (!await confirmDialog({ message: t('Effacer toutes vos conversations avec l’assistant ? C’est définitif.'), confirmLabel: t('Tout effacer'), danger: true })) return
    run(async () => { const r = await eraseAiConversations(); setDone(t('{n} conversation(s) effacée(s)', { n: r.deleted })) }, '')
  }

  return (
    <>
      <SetHead title={t('Assistant IA')}>
        {t('L’assistant peut lire vos données Chapote CM pour répondre à vos questions, par exemple « fais-moi le bilan de mes vidéos de la semaine ». Il ne fait que lire. Ces données sont traitées par')}{' '}
        <b>{provider}</b>{t(', notre fournisseur d’IA.')}
      </SetHead>
      {err && <Msg kind="err">{err}</Msg>}
      {st.needs_review && <Msg kind="info">{t('La politique IA ou le prestataire a changé : relisez-la et réactivez l’assistant si vous êtes d’accord.')}</Msg>}

      <section className="card col set-card" aria-labelledby="t-ai">
        <h2 id="t-ai">{t('Mon accord')}</h2>
        {!st.old_enough
          ? <p className="small muted" style={{ margin: 0 }}>{t('L’assistant sur vos données est réservé aux personnes de 15 ans et plus.')}</p>
          : <label className="check">
              <input type="checkbox" checked={st.active} disabled={busy}
                     onChange={e => run(() => putAiConsent({ enabled: e.target.checked, source: 'profil' }))} />
              <span><b>{t('Activer l’assistant IA sur mes données')}</b><br />
                <span className="small muted">{t('Facultatif. Refuser ou retirer votre accord ne change rien d’autre dans Chapote CM.')}
                  {' '}<Link to="/politique-ia">{t('Politique IA')}</Link></span></span>
            </label>}
        {st.active && <>
          <div className="small strong muted" style={{ marginTop: 8 }}>{t('Ce que l’assistant peut lire')}</div>
          {KINDS.map(k => (
            <label key={k.id} className="check">
              <input type="checkbox" checked={c[k.id]} disabled={busy} onChange={e => run(() => putAiConsent({ [k.id]: e.target.checked }))} />
              <span>{t(k.label)}<br /><span className="small muted">{t(k.hint)}</span></span>
            </label>
          ))}
        </>}
      </section>

      <section className="card col set-card" aria-labelledby="t-acc">
        <h2 id="t-acc">{t('Comptes')}</h2>
        <p className="small muted" style={{ margin: 0 }}>{t('Pour chaque compte, son propriétaire décide de ce qui peut être envoyé à l’IA. Les personnes invitées voient ces réglages sans pouvoir les changer. Un compte jamais réglé n’envoie rien. Sous les noms, l’IA ne voit que « Compte TikTok 1 », jamais vos pseudos.')}</p>
        {st.accounts.length === 0 && <p className="small muted" style={{ margin: 0 }}>{t('Aucun compte connecté.')}</p>}
        {st.accounts.map(a => (
          <div key={a.key} className="col" style={{ gap: 2, paddingTop: 10, borderTop: '1px solid var(--border)' }}>
            <span className="strong">{a.name || a.alias}</span>
            <span className="tiny muted">{PLATFORM_LABEL[a.platform]} · {t('vu par l’IA comme « {alias} »', { alias: a.alias })}
              {a.owner ? ` · ${t('vous en êtes le possesseur')}` : ` · ${t('réglé par son possesseur')}`}</span>
            <span className="small muted" style={{ marginTop: 4 }}>{t('Peut être envoyé à l’IA :')}</span>
            {KINDS.map(k => (
              <label key={k.id} className={`check${!a.owner ? ' disabled' : ''}`}>
                <input type="checkbox" checked={!!a.permissions?.[k.id]} disabled={!a.owner || busy}
                       onChange={e => setPerm(a, k.id, e.target.checked)} />
                <span>{t(k.label)}</span>
              </label>
            ))}
            <label className={`check${!st.active ? ' disabled' : ''}`}>
              <input type="checkbox" checked={!a.excluded} disabled={!st.active || busy} onChange={() => toggleExcluded(a)} />
              <span>{t('Inclure ce compte dans mes conversations')}</span>
            </label>
          </div>
        ))}
      </section>

      <section className="card col set-card" aria-labelledby="t-conv">
        <h2 id="t-conv">{t('Mes conversations')}</h2>
        <p className="small muted" style={{ margin: 0 }}>{t('Les conversations sur vos données sont gardées 30 jours, puis supprimées.')}</p>
        <button type="button" className="btn btn-ghost btn-danger" disabled={busy} onClick={erase}><Icon name="trash" />{t('Effacer mes conversations avec l’assistant')}</button>
        <Link to="/politique-ia" className="small">{t('Lire la politique IA')}</Link>
      </section>
      {done && <div className="toast" role="status"><Icon name="check" size={16} />{done}</div>}
    </>
  )
}
