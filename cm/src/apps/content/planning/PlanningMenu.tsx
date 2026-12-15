// Menu d'actions des cartes du planning (bouton « ⋯ », clic droit, touche Menu / Maj+F10) : état, déroulé et
// message de résultat. Un seul menu ouvert à la fois pour toute la page (Planning.tsx appelle usePlanningMenu une
// fois et passe `menu` à chaque PlanRow).
// Déroulé (spec commune) : le menu s'ouvre tout de suite à partir de la carte ; au choix d'une action : publication
// relue à ce moment-là (GET /posts/{id}, withPost : état à jour des cibles DE LA CARTE) → action recalculée
// (refreshAction ; plus possible : message) → confirmation (confirmationOf, phrase par conséquence) → étapes (runSteps,
// routes existantes ; DELETE /posts n'annule que les cibles confirmées) → message (resultMessage) → planning relu. Droits : canEdit (useRole) et rôle du compte (roleOf) ; une action non
// permise n'apparaît pas, le serveur revérifie (un 403 s'affiche comme erreur).
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { type Post } from '../../../lib/api'
import { cancelTarget, deletePost, getPost, holdPost, publishNow, publishedByHand, removePublished, removeVideo } from '../api'
import { ActionMenu, type MenuCloseReason, type MenuPlace } from '../../../ui/ActionMenu'
import { confirmDialog } from '../../../ui/confirm'
import { Msg } from '../../../ui/ui'
import { useRole, useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import {
  confirmationOf, planningActions, refreshAction, resultMessage, runSteps, stepsOf, subjectFromItems, withPost,
  type PlanningAction, type PlanningActionId,
} from '../../../core/socle/planning-actions.ts'
import { cardKey, execWith, menuItemsOf, rightsOf } from './planning-menu.ts'
import { shortTitle, type Group_ } from './PlanningParts'

const exec = execWith({ cancelTarget, publishNow, publishedByHand, deletePost, holdPost, removePublished, removeVideo })

/** Ce que reçoit chaque carte. */
export interface PlanMenu {
  /** Actions de la carte (instantané ; « Ouvrir » toujours en premier). */
  actionsOf: (g: Group_) => PlanningAction[]
  /** Carte dont le menu est ouvert (cardKey : une même publication peut avoir une carte par jour). */
  openKey: string | null
  /** id du menu ouvert (aria-controls). */
  menuId: string
  /** Ouvre le menu de la carte : `returnTo` reprend le focus à la fermeture ; `trigger` : bouton « ⋯ » (son clic ne
   *  ferme pas le menu par « clic à côté », il le referme lui-même). */
  open: (g: Group_, at: { place: MenuPlace; returnTo: HTMLElement | null; trigger?: HTMLElement | null; initial?: 'first' | 'last' }) => void
  close: () => void
}

interface Opened {
  g: Group_; place: MenuPlace; returnTo: HTMLElement | null; trigger: HTMLElement | null; initial: 'first' | 'last'; seq: number
}
type Notice = { kind: 'ok' | 'err' | 'info'; text: string }

export function usePlanningMenu({ onOpen, onChanged }: { onOpen: (g: Group_) => void; onChanged: () => void }): {
  menu: PlanMenu; view: ReactNode; notice: ReactNode
} {
  const { canEdit } = useRole()
  const { roleOf } = useSession()
  const rights = useMemo(() => rightsOf(canEdit, roleOf), [canEdit, roleOf])
  const actionsOf = useCallback((g: Group_) => planningActions(subjectFromItems(g.items, g.key), rights), [rights])
  const [opened, setOpened] = useState<Opened | null>(null)
  const [busy, setBusy] = useState<PlanningActionId | null>(null)
  const [notice, setNotice] = useState<Notice | null>(null)
  const seq = useRef(0)
  const menuId = 'plan-menu'

  useEffect(() => {
    if (!notice || notice.kind === 'info') return
    const id = setTimeout(() => setNotice(null), 6000)
    return () => clearTimeout(id)
  }, [notice])

  const open: PlanMenu['open'] = (g, at) => {
    setBusy(null)
    setOpened({ g, place: at.place, returnTo: at.returnTo, trigger: at.trigger ?? null, initial: at.initial || 'first', seq: ++seq.current })
  }
  /** Ferme ; `restore` : focus rendu au bouton d'origine (pas après un clic à côté : le focus va où l'on a cliqué). */
  const shut = (restore: boolean) => {
    const back = opened?.returnTo
    seq.current++
    setOpened(null); setBusy(null)
    if (restore && back?.isConnected) back.focus({ preventScroll: true })
  }
  const onClose = (reason: MenuCloseReason) => shut(reason !== 'outside')

  const choose = async (id: string) => {
    const cur = opened
    if (!cur || busy) return
    const a = actionsOf(cur.g).find(x => x.id === id)
    if (!a || a.disabled) return
    if (a.id === 'open') { shut(true); onOpen(cur.g); return }
    const subject = subjectFromItems(cur.g.items, cur.g.key)
    setBusy(a.id)
    const mine = seq.current
    let post: Post | null = null
    try {
      // Relue au choix (pas à l'ouverture du menu) : une cible ajoutée entre-temps est vue, et la confirmation la nomme.
      // Vidéo publiée hors Chapote (pas de publication) : rien à relire.
      if (subject.postId != null) post = await getPost(subject.postId)
    } catch (e) {
      if (seq.current !== mine) return   // menu fermé entre-temps
      shut(true)
      setNotice({ kind: 'err', text: (e as Error)?.message || t('Erreur') })
      onChanged()
      return
    }
    if (seq.current !== mine) return
    // Focus rendu à la carte AVANT la confirmation : elle le rendra à son tour à la carte en se fermant.
    shut(true)
    const fresh = post ? withPost(subject, post) : subject
    const next = refreshAction(a, fresh, rights)
    if (!next) {
      setNotice({ kind: 'err', text: t('Cette action n’est plus possible : la publication a changé.') })
      onChanged()
      return
    }
    // Grisée à la relecture (média retiré entre-temps) : son motif, rien n'est envoyé.
    if (next.disabled) { setNotice({ kind: 'err', text: t(next.disabled) }); onChanged(); return }
    const c = confirmationOf(next, fresh, t)
    if (c && !await confirmDialog(c)) return
    setNotice({ kind: 'info', text: t('Un instant…') })
    const r = await runSteps(stepsOf(next, fresh.postId), exec)
    const m = resultMessage(next, r, t)
    setNotice({ kind: m.kind, text: m.text })
    onChanged()
  }

  const menu: PlanMenu = { actionsOf, openKey: opened ? cardKey(opened.g) : null, menuId, open, close: () => shut(true) }
  const view = opened && (
    <ActionMenu key={opened.seq} id={menuId} items={menuItemsOf(actionsOf(opened.g), t)} place={opened.place} initial={opened.initial}
                labelledBy={opened.trigger?.id || undefined}
                label={t('Actions sur « {title} »', { title: shortTitle(opened.g.title) || t('Sans titre') })}
                busy={busy} busyLabel={t('Un instant…')} ignore={opened.trigger} onSelect={choose} onClose={onClose} />
  )
  const shown = notice && <Msg kind={notice.kind}>{notice.text}</Msg>
  return { menu, view, notice: shown }
}
