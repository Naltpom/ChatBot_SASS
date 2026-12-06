// Page d'un projet de Clip Maker, rafraîchie toutes les 2 s tant qu'un traitement ou un rendu tourne.
import { Stack, useFocusEffect, useLocalSearchParams, useNavigation, useRouter } from 'expo-router'
import { useCallback, useLayoutEffect, useRef, useState } from 'react'
import { t } from '../../lib/i18n'
import { IconButton } from '../../ui/kit'
import { jobPollActive } from '../../core/clip-jobs.ts'
import { clipError, getJob, getSettings, type Job, type Settings } from '../../features/clip/api'
import { useClipAccess } from '../../features/clip/guard'
import { usePoll } from '../../features/clip/poll'
import { ProjectScreen } from '../../features/clip/project/ProjectScreen'

export default function ClipProject() {
  const router = useRouter()
  const navigation = useNavigation()
  const open = useClipAccess()
  const { id = '' } = useLocalSearchParams<{ id: string }>()
  const [job, setJob] = useState<Job | null>(null)
  const [settings, setSettings] = useState<Settings | null>(null)
  const [err, setErr] = useState('')

  const load = useCallback(() =>
    getJob(id)
      .then(j => { setJob(j); setErr(''); return true })
      .catch(e => { setErr(clipError(e)); return false }), [id])
  // Les réglages passent eux aussi par la vérification : demandés après un échec du projet, ils rouvriraient la fenêtre
  // que la personne vient de fermer.
  const loadSettings = useCallback(() => getSettings().then(setSettings).catch(() => {}), [])
  const loadAll = useCallback(() => load().then(ok => { if (ok) loadSettings() }), [load, loadSettings])
  // Chaque retour sur la page (écran posé par-dessus fermé) relit le projet, dont l'état de publication des clips a pu
  // changer ; les réglages seulement à la première lecture. Après une erreur, seul « Réessayer » relance.
  const loadedId = useRef('')
  const errRef = useRef(err)
  useLayoutEffect(() => { errRef.current = err })
  useFocusEffect(useCallback(() => {
    if (!open || !id || errRef.current) return
    if (loadedId.current === id) { load(); return }
    loadedId.current = id
    loadAll()
  }, [open, id, load, loadAll]))
  // Après une erreur (vérification annulée comprise), seul « Réessayer » relance : sinon la demande de vérification
  // reviendrait toutes les 2 s.
  usePoll(() => load().then(() => {}), open && !err && jobPollActive(job), 2000)

  if (!open) return null
  const title = job?.source.title || job?.source.file_name || t('Projet')
  // Ouverte depuis une notification ou un lien, la page n'a pas d'écran précédent : la flèche mène aux projets.
  const headerLeft = router.canGoBack()
    ? undefined
    : () => <IconButton icon="left" label={t('Projets de Clip Maker')} onPress={() => router.replace('/clip?onglet=projets')} />
  return (
    <>
      <Stack.Screen options={{ title, headerLeft, headerBackTitle: backTitle(navigation.getState()) }} />
      <ProjectScreen job={job} settings={settings} onJob={setJob} reload={loadAll} error={err} />
    </>
  )
}

type StackState = { index: number; routes: { name: string; state?: { index?: number; routes: { name: string; params?: object }[] } }[] }

/** Sous la page, le groupe d'onglets a pour titre son nom de route, « (tabs) » : la flèche dit plutôt où elle mène. */
function backTitle(stack: StackState | undefined): string | undefined {
  const below = stack?.routes[stack.index - 1]
  if (below?.name !== '(tabs)') return undefined
  const tab = below.state?.routes[below.state.index ?? 0]
  const projects = tab?.name === 'clip' && (tab.params as { onglet?: string } | undefined)?.onglet === 'projets'
  return projects ? t('Projets de Clip Maker') : t('Retour')
}
