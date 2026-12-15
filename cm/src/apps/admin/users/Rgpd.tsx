// Administration → RGPD (/admin/rgpd) : demande reçue à rgpd@chapote.fr pour un compte réseau. On cherche le compte
// (nom, pseudo ou identifiant), puis on efface tout ce que Chapote garde sur lui : le compte s'il est encore là (avec
// son historique), et les copies masquées laissées par « Supprimer les données » (gardées la durée légale sinon).
// Rien n'est touché hors de Chapote : ni le Google Drive, ni le compte chez la plateforme. Confirmation « EFFACER ».
import { useState, type FormEvent } from 'react'
import { type RgpdSearch } from '../../../lib/admin-public-api'
import { rgpdEraseAccount, rgpdEraseArchive, rgpdSearch } from '../api'
import { PLATFORM_LABEL } from '../../../lib/api'
import { Msg } from '../../../ui/ui'
import { fmtDateTime } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { AdminHead, Pill, errorText, useAdmin } from '../shared'

const STATUS_LABEL = { connected: 'Connecté', update_permissions: 'Droits à mettre à jour', expired: 'Expiré · à reconnecter', disconnected: 'Déconnecté' } as const

export default function AdminRgpd() {
  const run = useAdmin()
  const [q, setQ] = useState('')
  const [data, setData] = useState<RgpdSearch | null>(null)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState('')
  const [busy, setBusy] = useState<string | null>(null)

  const search = async (e?: FormEvent) => {
    e?.preventDefault()
    if (q.trim().length < 2) return
    setErr(''); setBusy('search')
    try { setData(await run(() => rgpdSearch(q.trim()))) } catch (ex) { setErr(errorText(ex)) } finally { setBusy(null) }
  }
  const erase = async (key: string, label: string, fn: () => Promise<{ posts_deleted: number }>) => {
    const typed = window.prompt(t('Effacer définitivement tout ce que Chapote garde sur {nom} ? Tapez EFFACER pour confirmer.', { nom: label }))
    if ((typed || '').trim().toUpperCase() !== 'EFFACER') return
    setErr(''); setOk(''); setBusy(key)
    try {
      const r = await run(fn)
      setOk(t('Données de {nom} effacées ({n} publication(s)).', { nom: label, n: r.posts_deleted }))
      await search()
    } catch (ex) { setErr(errorText(ex)) } finally { setBusy(null) }
  }

  return (
    <>
      <AdminHead title={t('RGPD')}>
        {t('Demande reçue à rgpd@chapote.fr : cherchez le compte, puis effacez tout ce que Chapote garde sur lui ; les fichiers de ses publications quittent le stockage de Chapote dans les 24 heures. Un Google Drive relié et le compte chez la plateforme ne sont pas touchés.')}
      </AdminHead>
      <form className="row" style={{ gap: 8 }} onSubmit={search}>
        <input className="input grow" value={q} onChange={e => setQ(e.target.value)} placeholder={t('Nom, pseudo ou identifiant du compte')}
               aria-label={t('Rechercher un compte')} minLength={2} />
        <button className="btn btn-primary" disabled={busy != null || q.trim().length < 2}>{t('Rechercher')}</button>
      </form>
      {err && <Msg kind="err">{err}</Msg>}
      {ok && <Msg kind="ok">{ok}</Msg>}
      {data && (
        <>
          <section className="card col" style={{ gap: 8 }} aria-labelledby="rgpd-live">
            <h2 id="rgpd-live" className="acc-panel-h">{t('Comptes dans Chapote')}</h2>
            {data.accounts.length === 0 ? <p className="small muted" style={{ margin: 0 }}>{t('Aucun compte trouvé.')}</p> : (
              <ul className="list">
                {data.accounts.map(a => {
                  const label = a.name || a.slug
                  return (
                    <li key={`${a.platform}:${a.id}`} className="row-nw" style={{ gap: 10 }}>
                      <span className="col grow" style={{ gap: 0, minWidth: 0 }}>
                        <span className="strong ellipsis">{label} <span className="muted small">· {PLATFORM_LABEL[a.platform]}</span></span>
                        <span className="tiny muted">{[t(STATUS_LABEL[a.status]), t('{n} publication(s)', { n: a.targets }),
                          a.connected_at && t('connecté le {date}', { date: fmtDateTime(a.connected_at) })].filter(Boolean).join(' · ')}</span>
                      </span>
                      <button type="button" className="btn btn-sm btn-danger" disabled={busy != null}
                              onClick={() => erase(`a${a.platform}${a.id}`, label, () => rgpdEraseAccount(a))}>{t('Tout effacer')}</button>
                    </li>
                  )
                })}
              </ul>
            )}
          </section>
          <section className="card col" style={{ gap: 8 }} aria-labelledby="rgpd-masked">
            <h2 id="rgpd-masked" className="acc-panel-h">{t('Copies masquées (« Supprimer les données »)')}</h2>
            <p className="tiny muted" style={{ margin: 0 }}>{t('Gardées {n} jours après la suppression demandée par le propriétaire, puis effacées automatiquement.', { n: data.retention_days })}</p>
            {data.archives.length === 0 ? <p className="small muted" style={{ margin: 0 }}>{t('Aucune copie masquée.')}</p> : (
              <ul className="list">
                {data.archives.map(r => {
                  const label = r.name || `${PLATFORM_LABEL[r.platform]} ${r.account_id}`
                  return (
                    <li key={r.id} className="row-nw" style={{ gap: 10 }}>
                      <span className="col grow" style={{ gap: 0, minWidth: 0 }}>
                        <span className="strong ellipsis">{label} <span className="muted small">· {PLATFORM_LABEL[r.platform]}</span></span>
                        <span className="tiny muted">{t('Supprimé le {date}', { date: fmtDateTime(r.created_at) })} · {t('effacé le {date}', { date: fmtDateTime(r.purge_after) })} · {t('{n} publication(s)', { n: r.posts })}</span>
                      </span>
                      <Pill tone="muted">{t('Masqué')}</Pill>
                      <button type="button" className="btn btn-sm btn-danger" disabled={busy != null}
                              onClick={() => erase(`r${r.id}`, label, () => rgpdEraseArchive(r.id))}>{t('Effacer maintenant')}</button>
                    </li>
                  )
                })}
              </ul>
            )}
          </section>
        </>
      )}
    </>
  )
}
