// Page d'un projet de Clip Maker, rafraîchie toutes les 2 s tant qu'un traitement ou un rendu tourne.
import { Stack, useFocusEffect, useLocalSearchParams, useRoute, useRouter } from 'expo-router'
import { useNavigationState } from 'expo-router/react-navigation'
import { useCallback, useLayoutEffect, useRef, useState } from 'react'
import { t } from '../../lib/i18n'
import { hasScreenBelow, tabUnder, type NavStack } from '../../lib/nav-logic'
import { IconButton } from '../../ui/kit'
import { jobPollActive } from '../../core/clip-jobs.ts'
import { clipError, getJob, getSettings, type Job, type LaunchSettings } from '../../features/clip/api'
import { useClipAccess } from '../../features/clip/guard'
import { usePoll } from '../../features/clip/poll'
import { ProjectScreen } from '../../features/clip/project/ProjectScreen'

export default function ClipProject() {
  const router = useRouter()
  const { key } = useRoute()
  const open = useClipAccess()
  const backTitle = useNavigationState(stack => projectBackTitle(stack, key))
  const below = useNavigationState(stack => hasScreenBelow(stack, key))
  const { id = '' } = useLocalSearchParams<{ id: string }>()
  const [job, setJob] = useState<Job | null>(null)
  const [settings, setSettings] = useState<LaunchSettings | null>(null)
  const [err, setErr] = useState('')

  const load = useCallback(() =>
    getJob(id)
      .then(j => { setJob(j); setErr(''); return true })
      .catch(e => { setErr(clipError(e)); return false }), [id])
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
  // Après une erreur, seul « Réessayer » relance : sinon le même refus reviendrait toutes les 2 s.
  usePoll(() => load().then(() => {}), open && !err && jobPollActive(job), 2000)

  if (!open) return null
  const title = job?.source.title || job?.source.file_name || t('Projet')
  // Sans écran dessous (lien ouvert à froid), la flèche mène aux projets. Une notification touchée app fermée pose
  // la page sur les onglets : le retour revient à l'onglet ouvert dessous.
  const headerLeft = below
    ? undefined
    : () => <IconButton icon="left" label={t('Projets de Clip Maker')} onPress={() => router.replace('/clip?onglet=projets')} />
  return (
    <>
      <Stack.Screen options={{ title, headerLeft, headerBackTitle: backTitle }} />
      <ProjectScreen job={job} settings={settings} onJob={setJob} reload={loadAll} error={err} />
    </>
  )
}

/** Libellé de la flèche d'un projet posé sur les onglets ; undefined sur un autre écran, dont le titre sert de libellé. */
function projectBackTitle(stack: NavStack | undefined, key: string): string | undefined {
  const tab = tabUnder(stack, key)
  if (!tab) return undefined
  const projects = tab.name === 'clip' && (tab.params as { onglet?: string } | undefined)?.onglet === 'projets'
  return projects ? t('Projets de Clip Maker') : t('Retour')
}
