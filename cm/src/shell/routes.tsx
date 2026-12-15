// Routes des apps, construites depuis leurs manifestes (apps/index.ts) : pages chargées à la demande, redirections,
// garde des apps disponibles et cadre propre à une app.
import type { ComponentType, ReactElement } from 'react'
import { Navigate, Route, useLocation, useParams } from 'react-router-dom'
import { APPS } from '../apps/index.ts'
import type { AppManifest, AppRoute, PageLoader } from '../apps/define.ts'
import { provideParts } from '../lib/app-parts'
import { lazyPage } from './lazy-page'

for (const app of APPS) if (app.parts) provideParts(app.parts)

const pages = new Map<PageLoader, ComponentType<Record<string, unknown>>>()
function pageOf(load: PageLoader) {
  let page = pages.get(load)
  if (!page) {
    page = lazyPage(load as () => Promise<{ default: ComponentType<Record<string, unknown>> }>)
    pages.set(load, page)
  }
  return page
}

function Redirect({ to }: { to: NonNullable<AppRoute['redirect']> }) {
  const where = useLocation()
  const params = useParams()
  return <Navigate to={typeof to === 'string' ? to : to(where, params)} replace />
}

function element(r: AppRoute): ReactElement | undefined {
  if (r.redirect) return <Redirect to={r.redirect} />
  if (!r.page) return undefined
  const Page = pageOf(r.page)
  return <Page {...r.props} />
}

function build(routes: AppRoute[], key: string): ReactElement[] {
  return routes.map((r, i) => r.index
    ? <Route key={`${key}-${i}`} index element={element(r)} />
    : <Route key={`${key}-${i}`} path={r.path} element={element(r)}>{r.children ? build(r.children, `${key}-${i}`) : null}</Route>)
}

function appGroup(app: AppManifest, routes: AppRoute[]): ReactElement[] {
  if (!app.frame || !routes.length) return build(routes, app.id)
  const Frame = pageOf(app.frame)
  return [<Route key={`${app.id}-frame`} element={<Frame />}>{build(routes, app.id)}</Route>]
}

/** Routes des apps : celles d'une app à garde dans `gate` (élément qui rend <Outlet /> si l'app est ouverte), les
 *  autres à côté. */
export function appRoutes(gate: ReactElement): ReactElement[] {
  const gated = APPS.filter(a => a.gated).flatMap(a => appGroup(a, a.routes.filter(r => !r.open)))
  const open = APPS.flatMap(a => build(a.gated ? a.routes.filter(r => r.open) : a.routes, `${a.id}-open`))
  return [<Route key="gate" element={gate}>{gated}</Route>, ...open]
}
