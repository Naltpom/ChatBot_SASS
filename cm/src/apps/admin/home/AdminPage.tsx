// Administration de la plateforme (/admin), réservée aux superadmins : réglages qui valent pour tous les
// utilisateurs de Chapote CM. Coque = onglets des rubriques (shared.tsx) au-dessus de chaque page ; tableau de
// bord = une tuile par rubrique avec son état : diffusion par plateforme (/admin/diffusion), niveaux des notifications (/admin/notifications), textes légaux
// (/admin/legal), nouveautés de « Quoi de neuf » (/admin/nouveautes), utilisateurs et fonctionnalités, liste d'attente comprise (/admin/utilisateurs),
// quotas des comptes connectés (/admin/quotas, onglet des utilisateurs : pas de rubrique à elle), carnet des
// user stories (/admin/user-stories), fonctionnalités par plateforme (/admin/fonctionnalites), feuille de route des
// réseaux de la page publique /vision (/admin/vision), briques et plans de Chain Maker (/admin/chain). L'accès est vérifié par l'API (second facteur exigé, re-vérification : ./shared.tsx).
// Au-dessus des tuiles, l'interrupteur global du MCP (mode urgence, coupé par défaut) : GET/PUT /api/cm/admin/mcp.
// Le plan de lancement (/promo) n'est pas de l'administration : il n'est pas ici.
import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { PLATFORM_LABEL, type Platform } from '../../../lib/api'
import { type AdminDashboard, type StoryStatus } from '../../../lib/admin-public-api'
import { getAdminDashboard, getAdminMcp, setAdminMcp } from '../api'
import { confirmDialog } from '../../../ui/confirm'
import { Icon, Msg, Skeleton } from '../../../ui/ui'
import { fmtDateTime } from '../../../lib/format'
import { locale, t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { AdminGate, AdminHead, AdminTabs, Pill, SECTIONS, SectionIcon, errorText, toneColor, useAdmin } from '../shared'
import { STORY_STATUSES, STORY_STATUS_LABEL, STORY_STATUS_TONE } from '../stories'
import { ACCES_META, AUDIT_TIKTOK, compteEtats } from '../../../core/apps/accueil/landing/features.ts'
import { APPS } from '../../../core/socle/apps.ts'
import { MCP_NOTE_MAX, mcpGlobalNote, type McpGlobal } from '../../../core/socle/mcp-access.ts'
import '../../../ui/notifications.css'

/** Sous-onglets d'une rubrique (pas des éditeurs) : les onglets des rubriques restent au-dessus. */
const TAB_PAGES = ['/admin/utilisateurs/attente', '/admin/chain/plans']

/** Page des superadmins seulement ; les autres voient « Page introuvable », comme pour une adresse inconnue.
 *  Les éditeurs (/admin/<rubrique>/<élément>) prennent toute la place : pas d'onglets au-dessus. */
export default function AdminLayout() {
  const { me } = useSession()
  const { pathname } = useLocation()
  if (!me?.is_superadmin) {
    return <div className="col"><h1>{t('Page introuvable')}</h1><Link to="/">{t('Retour à l’accueil')}</Link></div>
  }
  const path = pathname.replace(/\/+$/, '')
  const editor = path.split('/').length > 3 && !TAB_PAGES.includes(path)
  return (
    <AdminGate>
      <div className={`admin${editor ? ' admin-editor' : ''}`}>
        {!editor && <AdminTabs />}
        <Outlet />
      </div>
    </AdminGate>
  )
}

const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })
const sec = (to: string) => SECTIONS.find(s => s.to === to)

/** Tuile d'une rubrique : icône, titre, chiffre clé, état ; toute la tuile mène à la rubrique. */
function Tile({ to, metric, unit, children }: { to: string; metric?: ReactNode; unit?: string; children?: ReactNode }) {
  const s = sec(to)
  if (!s) return null
  return (
    <Link to={to} className="adm-tile" style={{ '--tone': s.tone } as CSSProperties}>
      <span className="adm-tile-top">
        <SectionIcon icon={s.icon} tone={s.tone} />
        <span className="adm-tile-title">{t(s.label)}</span>
        <span className="adm-tile-go" aria-hidden="true"><Icon name="right" size={16} /></span>
      </span>
      {metric != null && <span className="adm-tile-metric"><b>{metric}</b>{unit && <span>{unit}</span>}</span>}
      {children && <span className="adm-tile-body">{children}</span>}
    </Link>
  )
}

/** Répartition des user stories par état : barre empilée et légende. */
function StoriesBar({ c }: { c: Record<StoryStatus, number> }) {
  const total = STORY_STATUSES.reduce((n, s) => n + (c[s] || 0), 0)
  if (!total) return <span className="small muted">{t('Fonctionnalités imaginées, pour plus tard')}</span>
  return (
    <span className="col" style={{ gap: 8 }}>
      <span className="adm-stack" aria-hidden="true">
        {STORY_STATUSES.filter(s => c[s]).map(s => <span key={s} style={{ flexGrow: c[s], background: toneColor(STORY_STATUS_TONE[s]) }} />)}
      </span>
      <span className="adm-legend">
        {STORY_STATUSES.filter(s => c[s]).map(s => (
          <span key={s}><i style={{ background: toneColor(STORY_STATUS_TONE[s]) }} />{t(STORY_STATUS_LABEL[s])} <b>{c[s]}</b></span>
        ))}
      </span>
    </span>
  )
}

/** Interrupteur global du MCP : coupé, aucun assistant IA n'agit sur cm, pour personne ; jetons et connexions gardés.
 *  Chaque envoi porte la note du champ (vide : effacée). Refus du serveur (409) : son message tel quel. */
function McpGlobalCard() {
  const run = useAdmin()
  const [g, setG] = useState<McpGlobal | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => {
    let alive = true
    run(getAdminMcp).then(d => { if (alive) { setG(d); setNote(d.note || '') } }).catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [run])
  if (!g) return err ? <Msg kind="err">{err}</Msg> : null
  const save = async (enabled: boolean) => {
    if (g.enabled && !enabled && !await confirmDialog({
      message: t('Couper le MCP pour tout le monde ? Aucun assistant IA ne pourra plus agir sur cm ; les connexions sont gardées et refonctionnent dès qu’il est rallumé.'),
      confirmLabel: t('Couper'), cancelLabel: t('Garder'), danger: true,
    })) return
    setBusy(true); setErr('')
    try { const d = await run(() => setAdminMcp(enabled, mcpGlobalNote(note))); setG(d); setNote(d.note || '') }
    catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  const dirty = mcpGlobalNote(note) !== (g.note || null)
  return (
    <section className="card col" style={{ gap: 10 }} aria-labelledby="mcp-global-head">
      <div className="row" style={{ justifyContent: 'space-between', gap: 8 }}>
        <span className="row-nw" style={{ gap: 8 }}>
          <h2 id="mcp-global-head">{t('MCP de Chapote CM')}</h2>
          {g.enabled ? <Pill tone="ok" dot>{t('Allumé')}</Pill> : <Pill tone="warn" dot>{t('Coupé')}</Pill>}
        </span>
        <input type="checkbox" role="switch" className="nt-switch" checked={g.enabled} disabled={busy}
               aria-label={t('MCP allumé pour tout le monde')} onChange={e => save(e.target.checked)} />
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        {t('Interrupteur d’urgence. Coupé : aucun assistant IA ne peut agir sur cm, pour personne ; jetons et connexions sont gardés.')}
      </p>
      <label className="col" style={{ gap: 4 }}>
        <span className="small">{t('Note (raison, facultative)')}</span>
        <input type="text" className="input" maxLength={MCP_NOTE_MAX} value={note} disabled={busy} onChange={e => setNote(e.target.value)} />
      </label>
      <span className="row" style={{ gap: 8 }}>
        {dirty && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => save(g.enabled)}>{t('Enregistrer la note')}</button>}
        {g.updated_at && <span className="tiny muted">{t('Modifié le {date}', { date: fmtDateTime(g.updated_at) })}</span>}
      </span>
      {err && <Msg kind="err">{err}</Msg>}
    </section>
  )
}

export function AdminHome() {
  const run = useAdmin()
  const [d, setD] = useState<AdminDashboard | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { run(getAdminDashboard).then(setD).catch(e => setErr(errorText(e))) }, [run])
  const n = d?.notifications
  const c = d?.changelog
  const active = d?.stories ? (d.stories.idea || 0) + (d.stories.planned || 0) + (d.stories.in_progress || 0) : 0
  return (
    <>
      <AdminHead title={t('Administration')} action={
        <div className="row" style={{ gap: 8 }}>
          <Link to="/admin/nouveautes/nouvelle" className="btn btn-sm"><Icon name="plus" size={16} />{t('Nouveauté')}</Link>
          <Link to="/admin/user-stories/nouvelle" className="btn btn-sm btn-primary"><Icon name="plus" size={16} />{t('User story')}</Link>
        </div>
      }>{t('Réglages de la plateforme : ils valent pour tous les utilisateurs de Chapote CM.')}</AdminHead>
      <McpGlobalCard />
      {err && <Msg kind="err">{err}</Msg>}
      {!d && !err && <div className="adm-tiles"><Skeleton h={168} n={5} /></div>}
      {d && n && c && (
        <div className="adm-tiles">
          <Tile to="/admin/user-stories" metric={active} unit={t('à faire')}>
            <StoriesBar c={d.stories} />
          </Tile>
          <Tile to="/admin/nouveautes" metric={c.published} unit={c.published > 1 ? t('publiées') : t('publiée')}>
            <span className="row" style={{ gap: 6 }}>
              {c.last && <span className="small muted">{t('Dernière le {date}', { date: day(c.last) })}</span>}
              {c.drafts > 0 && <Pill tone="muted" dot>{c.drafts > 1 ? t('{n} brouillons', { n: c.drafts }) : t('1 brouillon')}</Pill>}
              {!c.last && !c.drafts && <span className="small muted">{t('Aucune nouveauté publiée')}</span>}
            </span>
          </Tile>
          <Tile to="/admin/legal">
            <span className="adm-mini-list">
              {d.legal.map(l => (
                <span key={l.kind} className="adm-mini-row">
                  <span className="ellipsis">{l.title}</span>
                  <span className="row-nw" style={{ gap: 4 }}>
                    {l.current ? <Pill tone="ok">{t('v{n}', { n: l.current })}</Pill> : <Pill tone="muted">{t('Origine')}</Pill>}
                    {l.upcoming && <Pill tone="info">{t('v{n} à venir', { n: l.upcoming })}</Pill>}
                    {l.draft && <Pill tone="warn" dot>{t('Brouillon')}</Pill>}
                  </span>
                </span>
              ))}
            </span>
          </Tile>
          <Tile to="/admin/diffusion">
            {d.diffusion?.manual.length
              ? <Pill tone="warn" dot>{t('À la main : {platforms}', { platforms: d.diffusion.manual.map(p => PLATFORM_LABEL[p as Platform] || p).join(', ') })}</Pill>
              : <span className="small muted">{t('Publication programmée partout')}</span>}
          </Tile>
          <Tile to="/admin/notifications" metric={n.types} unit={t('types')}>
            {n.overridden
              ? <Pill tone="warn" dot>{n.overridden > 1 ? t('{n} niveaux modifiés', { n: n.overridden }) : t('1 niveau modifié')}</Pill>
              : <span className="small muted">{t('Tous au niveau du catalogue')}</span>}
          </Tile>
          <Tile to={APPS.clip.siteHome}>
            <span className="small muted">{t('Prototype : une vidéo longue devient des clips verticaux sous-titrés (Whisper, Claude, rendu 9:16).')}</span>
          </Tile>
          <Tile to="/admin/automates">
            <span className="small muted">{t('Les modèles de Chain Maker par métier, disponibles ou en attente d’une brique.')}</span>
          </Tile>
          <Tile to="/admin/chain">
            <span className="small muted">{t('Les briques de Chain Maker (coupure pour tous ou par personne) et les plans : briques permises, limites, titulaires.')}</span>
          </Tile>
          <Tile to="/admin/fonctionnalites" metric={compteEtats().obtenu_fait} unit={t('cases 🟢')}>
            <span className="row" style={{ gap: 6 }}>
              {ACCES_META !== 'avance' && <Pill tone="warn" dot>{t('Meta : accès Standard')}</Pill>}
              {AUDIT_TIKTOK !== 'accepte' && <Pill tone="warn" dot>{t('TikTok : audit en revue')}</Pill>}
              {ACCES_META === 'avance' && AUDIT_TIKTOK === 'accepte' && <span className="small muted">{t('Aucune validation en attente')}</span>}
            </span>
          </Tile>
          <Tile to="/admin/vision" metric={d.vision?.total} unit={d.vision ? t('réseaux') : undefined}>
            {d.vision
              ? <span className="small muted">{t('{n} sur la page publique', { n: d.vision.public })}</span>
              : <span className="small muted">{t('Les réseaux qui arrivent, par ordre de priorité')}</span>}
          </Tile>
          <Tile to="/admin/utilisateurs" metric={d.users?.total} unit={d.users ? t('membres') : undefined}>
            {d.users
              ? <span className="row" style={{ gap: 6 }}>
                  {d.users.waitlist > 0 && <Pill tone="warn" dot>{t('{n} en liste d’attente', { n: d.users.waitlist })}</Pill>}
                  {d.users.overrides > 0 && <Pill tone="info">{d.users.overrides > 1 ? t('{n} exceptions', { n: d.users.overrides }) : t('1 exception')}</Pill>}
                  {!d.users.waitlist && !d.users.overrides && <span className="small muted">{t('Aucune exception')}</span>}
                </span>
              : <span className="small muted">{t('Fonctionnalités par personne, liste d’attente et accès bêta.')}</span>}
          </Tile>
          <Link to="/admin/quotas" className="adm-tile" style={{ '--tone': 'var(--g-teal)' } as CSSProperties}>
            <span className="adm-tile-top">
              <SectionIcon icon="chart" tone="var(--g-teal)" />
              <span className="adm-tile-title">{t('Quotas des comptes')}</span>
              <span className="adm-tile-go" aria-hidden="true"><Icon name="right" size={16} /></span>
            </span>
            <span className="adm-tile-body"><span className="small muted">{t('Publications par compte et par 24 h : utilisation, règles globales et personnelles.')}</span></span>
          </Link>
        </div>
      )}
    </>
  )
}
