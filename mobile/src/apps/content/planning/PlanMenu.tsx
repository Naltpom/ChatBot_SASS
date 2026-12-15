// Menu d'actions d'une carte du planning (appui long, ou action d'accessibilité « Actions ») : feuille d'actions,
// confirmation qui dit la conséquence, appels d'API existants, message dans le planning. Les actions portent sur les
// cibles DE LA CARTE (withPost), la publication est relue au choix d'une action. Même déroulé que le site
// (cm/src/apps/content/planning/PlanningPage.tsx) : logique commune dans ../../core/planning-actions.ts, propre à l'app dans ./menu.ts
// (dont « Relancer » une cible en échec). Fichier retiré du stockage : « Média supprimé » en tête, « Publier
// maintenant » et « Relancer » grisés avec leur motif.
import * as Haptics from 'expo-haptics'
import { Fragment, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { AccessibilityInfo, ActivityIndicator, Pressable, View } from 'react-native'
import { cancelTarget, deletePost, getPost, holdPost, publishNow, publishedByHand, removePublished, removeVideo, retryTarget } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { useRole, useSession } from '../../../lib/session'
import { Divider, Icon, Sheet, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import {
  confirmationOf, listNames, namesOf, refreshAction, resultMessage, runSteps, stepsOf, withPost,
  type PlanningAction, type PlanningSubject,
} from '../../../core/socle/planning-actions.ts'
import { mediaRemovedState } from '../../../core/socle/post-preview.ts'
import { openTarget, shortTitle, type PlanGroup } from './calendar'
import { execWith, hasMore, MENU_ICON, RETRY_LABEL, retryAll, retryBlocked, retryTargets, rightsOf, rowMenu } from './menu'
import { confirm } from './PlatformCard'

/** Message après une action (déjà traduit : ne pas le repasser dans t()). */
export type Notice = { kind: 'ok' | 'err'; text: string }

const exec = execWith({ cancelTarget, publishNow, publishedByHand: id => publishedByHand(id), deletePost: (id, only) => deletePost(id, only), holdPost: (id, only) => holdPost(id, only),
  removePublished, removeVideo })
/** La feuille (Modal) doit avoir fini de descendre avant la fenêtre de confirmation (autre Modal) : sinon iOS ne
 *  l'affiche pas. */
const afterSheet = () => new Promise<void>(r => setTimeout(r, 380))

type Retry = ReturnType<typeof retryTargets>
interface Current { g: PlanGroup; subject: PlanningSubject; actions: PlanningAction[]; retry: Retry; blocked: Retry }

/** Menu des cartes du planning. `onOpen` : ouvrir la carte (comme un appui) ; `onNotice` : message à afficher ;
 *  `onChanged` : relire le planning. Renvoie `menuFor(g)` (undefined : rien d'autre qu'« Ouvrir », pas de menu) et
 *  la feuille à placer une fois dans l'écran. */
export function usePlanMenu({ onOpen, onNotice, onChanged }: {
  onOpen: (g: PlanGroup) => void; onNotice: (n: Notice) => void; onChanged: () => void
}): { menuFor: (g: PlanGroup) => (() => void) | undefined; sheet: ReactNode } {
  const { accounts } = useSession()
  const { canEdit } = useRole()
  const rights = useMemo(() => rightsOf(canEdit, accounts), [canEdit, accounts])
  const [cur, setCur] = useState<Current | null>(null)
  const [visible, setVisible] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  // Chaque ouverture ou fermeture change le numéro : une réponse arrivée après coup est ignorée.
  const run = useRef(0)
  const alive = useRef(true)
  useEffect(() => () => { alive.current = false }, [])

  const show = (g: PlanGroup) => {
    const { subject, actions } = rowMenu(g, rights, openTarget(g) != null)
    const retry = retryTargets(g, rights)
    const blocked = retryBlocked(g, rights)
    if (!hasMore(actions) && !retry.length && !blocked.length) { if (actions.length) onOpen(g); return }
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium).catch(() => {})
    run.current++
    setBusy(null); setCur({ g, subject, actions, retry, blocked }); setVisible(true)
  }
  const menuFor = (g: PlanGroup) =>
    (hasMore(rowMenu(g, rights, openTarget(g) != null).actions) || retryTargets(g, rights).length || retryBlocked(g, rights).length
      ? () => show(g) : undefined)
  const close = () => { run.current++; setBusy(null); setVisible(false) }

  const finish = (n: Notice) => {
    if (!alive.current) return
    Haptics.notificationAsync(n.kind === 'ok' ? Haptics.NotificationFeedbackType.Success : Haptics.NotificationFeedbackType.Error).catch(() => {})
    AccessibilityInfo.announceForAccessibility(n.text)
    onNotice(n)
    onChanged()
  }

  const choose = async (a: PlanningAction) => {
    if (!cur || busy || a.disabled) return
    if (a.id === 'open') { close(); onOpen(cur.g); return }
    const token = ++run.current
    setBusy(a.id)
    let fresh: PlanningSubject
    try {
      // Relue au choix (pas à l'ouverture de la feuille) : état à jour des cibles de la carte ; une cible ajoutée
      // entre-temps n'est jamais annulée (DELETE /posts ne vise que les cibles confirmées).
      // Vidéo publiée hors Chapote (pas de publication) : rien à relire.
      fresh = cur.subject.postId == null ? cur.subject : withPost(cur.subject, await getPost(cur.subject.postId))
    } catch (e) {
      if (token !== run.current) return
      close(); finish({ kind: 'err', text: (e as Error).message }); return
    }
    if (token !== run.current || !alive.current) return     // feuille fermée pendant la lecture
    close()
    const a2 = refreshAction(a, fresh, rights)
    if (!a2) { finish({ kind: 'err', text: t('Cette action n’est plus possible : la publication a changé.') }); return }
    const c = confirmationOf(a2, fresh, t)
    await afterSheet()
    if (c && !(await confirm(c.title, c.message, c.confirmLabel, c.danger, c.cancelLabel))) return
    const r = await runSteps(stepsOf(a2, fresh.postId), exec)
    finish(resultMessage(a2, r, t))
  }

  const relaunch = async () => {
    if (!cur || busy) return
    const list = cur.retry
    close()
    const r = await retryAll(list, retryTarget)
    const platforms = listNames(namesOf(list.filter(x => r.done.includes(x.platform))), t)
    finish(r.error ? { kind: 'err', text: r.error } : { kind: 'ok', text: t('Relance lancée : {platforms}.', { platforms }) })
  }

  const title = cur ? t('Actions sur « {title} »', { title: shortTitle(cur.g.title) || t('Sans titre') }) : ''
  const removedItem = cur?.g.items.find(i => i.kind === 'target' && i.media_removed)
  const removed = cur ? mediaRemovedState({ media_removed: removedItem?.kind === 'target' ? removedItem.media_removed : null,
    blocked_reason: cur.subject.mediaRemoved ? 'media_removed' : null, kind: cur.subject.kind ?? cur.subject.itemKind }) : null
  const hasRetry = !!cur && (cur.retry.length > 0 || cur.blocked.length > 0)
  const retryRows = cur && hasRetry ? (
    <>
      {cur.retry.length ? <RetryRow targets={cur.retry} disabled={!!busy} onPress={() => { relaunch() }} /> : null}
      {cur.blocked.length ? <RetryRow targets={cur.blocked} reason={removed?.blocked.retry} disabled /> : null}
    </>
  ) : null
  const sheet = (
    <Sheet visible={visible} title={title} onClose={close} scroll={false}>
      <View style={{ paddingBottom: space.sm }}>
        {removed ? <RemovedNote label={removed.label} detail={removed.detail} /> : null}
        {cur?.actions.map(a => (
          <Fragment key={a.id}>
            {a.danger ? retryRows : null}
            {a.danger ? <Divider /> : null}
            <ActionRow action={a} busy={busy === a.id} disabled={!!a.disabled || (!!busy && busy !== a.id)} onPress={() => { choose(a) }} />
          </Fragment>
        ))}
        {cur && !cur.actions.some(a => a.danger) ? retryRows : null}
      </View>
    </Sheet>
  )
  return { menuFor, sheet }
}

/** « Média supprimé » en tête de la feuille. */
function RemovedNote({ label, detail }: { label: string; detail: string }) {
  const { c } = useTheme()
  return (
    <View style={{ gap: 2, paddingHorizontal: space.sm, paddingBottom: space.sm }} accessible accessibilityLabel={`${t(label)}. ${t(detail)}`}>
      <Txt bold color={c.warn}>{t(label)}</Txt>
      <Txt small muted>{t(detail)}</Txt>
    </View>
  )
}

/** Une ligne de la feuille : icône, action, plateformes concernées (sauf « Ouvrir ») ; action grisée : son motif. */
function ActionRow({ action: a, busy, disabled, onPress }: { action: PlanningAction; busy: boolean; disabled: boolean; onPress: () => void }) {
  const { c } = useTheme()
  const color = a.danger ? c.danger : c.text
  const names = a.id === 'open' ? '' : listNames(namesOf(a.targets), t)
  const sub = a.disabled ? [names, t(a.disabled)].filter(Boolean).join(' · ') : names
  const label = t(a.label)
  return (
    <Pressable onPress={onPress} disabled={disabled || busy} accessibilityRole="button"
      accessibilityLabel={busy ? `${label}, ${t('Un instant…')}` : sub ? `${label}, ${sub}` : label}
      accessibilityState={{ disabled: disabled || busy, busy }}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 52, paddingVertical: space.sm,
        paddingHorizontal: space.sm, borderRadius: radius.md, backgroundColor: pressed ? c.surface2 : 'transparent', opacity: disabled ? 0.45 : 1 })}>
      {busy ? <ActivityIndicator size="small" color={color} style={{ width: 20 }} /> : <Icon name={MENU_ICON[a.id]} size={20} color={color} />}
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Txt bold color={color}>{label}</Txt>
        {sub ? <Txt small muted numberOfLines={2}>{sub}</Txt> : null}
      </View>
    </Pressable>
  )
}

/** « Relancer » : cibles en échec de la carte, renvoyées par le serveur ; `reason` : grisé, avec ce motif. */
function RetryRow({ targets, reason, disabled, onPress }: { targets: Retry; reason?: string; disabled: boolean; onPress?: () => void }) {
  const { c } = useTheme()
  const label = t(RETRY_LABEL)
  const names = listNames(namesOf(targets), t)
  const sub = reason ? [names, t(reason)].filter(Boolean).join(' · ') : names
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button" accessibilityLabel={sub ? `${label}, ${sub}` : label}
      accessibilityState={{ disabled }}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 52, paddingVertical: space.sm,
        paddingHorizontal: space.sm, borderRadius: radius.md, backgroundColor: pressed ? c.surface2 : 'transparent', opacity: disabled ? 0.45 : 1 })}>
      <Icon name="refresh" size={20} color={c.text} />
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Txt bold>{label}</Txt>
        {sub ? <Txt small muted numberOfLines={2}>{sub}</Txt> : null}
      </View>
    </Pressable>
  )
}
