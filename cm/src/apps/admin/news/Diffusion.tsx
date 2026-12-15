// Administration → Diffusion (/admin/diffusion) : pour chaque plateforme, publication programmée ou non (tous les
// utilisateurs). Cochée : cm publie à l'heure prévue. Décochée : à l'heure prévue rien n'est envoyé, la publication
// passe « À publier à la main » et la personne reçoit « C'est l'heure pour … » (fiche : vidéo, miniature, textes à
// copier, « Publié dans l'app »). Chaque ligne montre la notification reçue dans son cas. Enregistré dès le choix.
// API : GET/PUT /api/cm/admin/diffusion (api/src/cm/apps/admin/changelog/diffusion.py).
import { useEffect, useState } from 'react'
import { type AdminDiffusion } from '../../../lib/admin-public-api'
import { getAdminDiffusion, setAdminDiffusion } from '../api'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { confirmDialog } from '../../../ui/confirm'
import { BrandMark, Msg, Skeleton } from '../../../ui/ui'
import { fmtDateTime } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import type { Platform } from '../../../lib/api'
import { useSaved } from '../../espace/settings'
import '../../../ui/notifications.css'
import { AdminHead, Pill, errorText, useAdmin } from '../shared'

/** La notification telle qu'elle arrive sur le téléphone, pour une vidéo d'exemple. */
function Preview({ row }: { row: AdminDiffusion }) {
  const video = t('Ma vidéo')
  const account = t('@votre.compte')
  return (
    <div className="adm-push" aria-label={t('Aperçu de la notification')}>
      <span className="adm-push-app"><BrandMark size={16} />Chapote CM<span className="muted">· {t('maintenant')}</span></span>
      <span className="adm-push-body">
        <span className="col" style={{ gap: 2, minWidth: 0 }}>
          <span className="strong">{row.scheduled ? t('Vidéo publiée') : t('C’est l’heure pour {platform}', { platform: row.label })}</span>
          <span className="small">{row.scheduled
            ? t('« {video} » · {platform}', { video, platform: row.label })
            : t('« {video} » : à publier sur {account}', { video, account })}</span>
        </span>
        <PlatformLogo platform={row.platform as Platform} size={28} />
      </span>
      <span className="tiny muted">{row.scheduled
        ? t('Envoyée par cm à l’heure prévue, sans rien faire.')
        : t('Rien n’est envoyé à {platform} : la notification ouvre la fiche, avec la vidéo, la miniature et le texte à copier, puis « Publié dans l’app ».', { platform: row.label })}</span>
    </div>
  )
}

export default function AdminDiffusionPage() {
  const run = useAdmin()
  const [rows, setRows] = useState<AdminDiffusion[] | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [ok, saved] = useSaved()
  useEffect(() => { run(getAdminDiffusion).then(setRows).catch(e => setErr(errorText(e))) }, [run])
  const toggle = async (row: AdminDiffusion, on: boolean) => {
    if (!on && !await confirmDialog({
      message: t('Couper la publication programmée sur {platform} ? À l’heure prévue, rien ne partira : chaque personne sera prévenue et publiera elle-même.', { platform: row.label }),
      confirmLabel: t('Couper'), cancelLabel: t('Garder'), danger: true,
    })) return
    setBusy(row.platform); setErr('')
    try { setRows(await run(() => setAdminDiffusion(row.platform, on))); ok() } catch (e) { setErr(errorText(e)) } finally { setBusy(null) }
  }
  const manual = (rows || []).filter(r => !r.scheduled).length
  return (
    <>
      <AdminHead title={t('Diffusion par plateforme')}>
        {t('Pour chaque plateforme : les vidéos programmées partent toutes seules, ou chaque personne est prévenue à l’heure pour les publier elle-même. Vaut pour tous les utilisateurs.')}
      </AdminHead>
      {err && <Msg kind="err">{err}</Msg>}
      {!rows && !err && <Skeleton h={320} />}
      {rows && (
        <section className="card card-flush" aria-labelledby="diff-head">
          <h2 id="diff-head" className="adm-cat-head">{t('Publication programmée')}<span className="adm-count">{rows.length - manual}/{rows.length}</span></h2>
          {rows.map(r => (
            <div key={r.platform} className={`adm-notif adm-diff${r.scheduled ? '' : ' modified'}`}>
              <div className="adm-notif-text">
                <span className="row-nw" style={{ gap: 10 }}>
                  <PlatformLogo platform={r.platform as Platform} size={24} />
                  <span className="strong">{r.label}</span>
                  {r.scheduled ? <Pill tone="ok" dot>{t('Programmée')}</Pill> : <Pill tone="warn" dot>{t('À la main')}</Pill>}
                </span>
                {r.updated_at && <span className="tiny muted">{t('Modifié le {date}', { date: fmtDateTime(r.updated_at) })}</span>}
                <Preview row={r} />
              </div>
              <div className="adm-notif-pick">
                <label className="row-nw" style={{ gap: 10 }}>
                  <span className="small">{r.scheduled ? t('Publication programmée') : t('À publier à la main')}</span>
                  <input type="checkbox" role="switch" className="nt-switch" checked={r.scheduled} disabled={busy != null}
                         aria-label={t('Publication programmée sur {platform}', { platform: r.label })}
                         onChange={e => toggle(r, e.target.checked)} />
                </label>
              </div>
            </div>
          ))}
        </section>
      )}
      {saved}
    </>
  )
}
