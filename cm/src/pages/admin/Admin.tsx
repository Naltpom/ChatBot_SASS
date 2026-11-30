// Administration de la plateforme (/admin), réservée aux superadmins : réglages qui valent pour tous les
// utilisateurs de Chapote CM. Tableau de bord = trois rubriques avec leur état en une ligne : niveaux des
// notifications (/admin/notifications), textes légaux (/admin/legal), nouveautés de « Quoi de neuf »
// (/admin/nouveautes), carnet des user stories (/admin/user-stories). L'accès est vérifié par l'API (second facteur exigé, re-vérification : ./shared.tsx).
// Le plan de lancement (/promo) n'est pas de l'administration : il n'est pas ici.
import { useEffect, useState } from 'react'
import { Link, Outlet } from 'react-router-dom'
import { getAdminDashboard, type AdminDashboard } from '../../api/admin'
import { Icon, Msg, Skeleton, type IconName } from '../../components/ui'
import { locale, t } from '../../i18n'
import { useSession } from '../../session'
import { AdminGate, AdminHead, errorText, useAdmin } from './shared'

/** Page des superadmins seulement ; les autres voient « Page introuvable », comme pour une adresse inconnue. */
export default function AdminLayout() {
  const { me } = useSession()
  if (!me?.is_superadmin) {
    return <div className="col"><h1>{t('Page introuvable')}</h1><Link to="/">{t('Retour à l’accueil')}</Link></div>
  }
  return <AdminGate><div className="settings admin"><Outlet /></div></AdminGate>
}

const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })

function Row({ to, icon, label, status }: { to: string; icon: IconName; label: string; status?: string | null }) {
  return (
    <Link to={to} className="set-row">
      <Icon name={icon} />
      <span className="grow col" style={{ gap: 0, minWidth: 0 }}>
        <span>{label}</span>
        {status ? <span className="tiny muted">{status}</span> : <span className="tiny muted" aria-hidden="true">&nbsp;</span>}
      </span>
      <Icon name="right" size={16} />
    </Link>
  )
}

/** État des textes légaux en une ligne : « 1 texte publié ici · 1 version à venir · 1 brouillon ». */
function legalStatus(d: AdminDashboard['legal']): string {
  const pub = d.filter(x => x.current).length
  const next = d.filter(x => x.upcoming).length
  const drafts = d.filter(x => x.draft).length
  return [
    pub === 0 ? t('Textes d’origine du site') : pub > 1 ? t('{n} textes publiés ici', { n: pub }) : t('1 texte publié ici'),
    next > 1 ? t('{n} versions à venir', { n: next }) : next ? t('1 version à venir') : '',
    drafts > 1 ? t('{n} brouillons', { n: drafts }) : drafts ? t('1 brouillon') : '',
  ].filter(Boolean).join(' · ')
}

/** État du carnet en une ligne : « 3 idées · 1 prévue · 1 en cours » (les faites et abandonnées ne comptent pas). */
function storiesStatus(c: AdminDashboard['stories'] | undefined): string {
  if (!c) return ''
  const parts = [
    c.idea > 1 ? t('{n} idées', { n: c.idea }) : c.idea ? t('1 idée') : '',
    c.planned > 1 ? t('{n} prévues', { n: c.planned }) : c.planned ? t('1 prévue') : '',
    c.in_progress ? t('{n} en cours', { n: c.in_progress }) : '',
  ].filter(Boolean)
  return parts.length ? parts.join(' · ') : t('Fonctionnalités imaginées, pour plus tard')
}

export function AdminHome() {
  const run = useAdmin()
  const [d, setD] = useState<AdminDashboard | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { run(getAdminDashboard).then(setD).catch(e => setErr(errorText(e))) }, [run])
  const n = d?.notifications
  const c = d?.changelog
  return (
    <>
      <AdminHead title={t('Administration')}>{t('Réglages de la plateforme : ils valent pour tous les utilisateurs de Chapote CM.')}</AdminHead>
      {err && <Msg kind="err">{err}</Msg>}
      {!d && !err && <Skeleton h={180} />}
      {d && (
        <nav className="card set-card set-list" aria-label={t('Rubriques de l’administration')}>
          <Row to="/admin/notifications" icon="bell" label={t('Niveaux des notifications')}
               status={n!.overridden ? (n!.overridden > 1 ? t('{n} types modifiés sur {total}', { n: n!.overridden, total: n!.types }) : t('1 type modifié sur {total}', { total: n!.types }))
                 : t('Niveaux par défaut ({total} types)', { total: n!.types })} />
          <Row to="/admin/legal" icon="shield" label={t('Textes légaux')} status={legalStatus(d.legal)} />
          <Row to="/admin/nouveautes" icon="star" label={t('Nouveautés')}
               status={c!.published ? `${c!.published > 1 ? t('{n} publiées', { n: c!.published }) : t('1 publiée')}${c!.last ? ` · ${t('dernière le {date}', { date: day(c!.last) })}` : ''}${c!.drafts ? ` · ${c!.drafts > 1 ? t('{n} brouillons', { n: c!.drafts }) : t('1 brouillon')}` : ''}`
                 : c!.drafts ? (c!.drafts > 1 ? t('{n} brouillons', { n: c!.drafts }) : t('1 brouillon')) : t('Aucune nouveauté publiée')} />
          <Row to="/admin/beta" icon="users" label={t('Bêta et lancement')} status={t('Liste d’attente, accès, maintenance')} />
          <Row to="/admin/user-stories" icon="list" label={t('User stories')} status={storiesStatus(d.stories)} />
        </nav>
      )}
    </>
  )
}
