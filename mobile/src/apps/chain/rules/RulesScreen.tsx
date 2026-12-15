// Chain Maker : liste des automatisations, relue à chaque retour sur l'écran pour suivre les changements faits sur le
// site. Liste vide : modèles que la personne peut utiliser.
import { useFocusEffect, useIsFocused, useRoute, useRouter } from 'expo-router'
import { useNavigationState } from 'expo-router/react-navigation'
import { useCallback, useEffect, useRef, useState } from 'react'
import { View } from 'react-native'
import { getChainCatalog, getChainRules, reactivateChainRule, setChainRuleEnabled } from '../api'
import { t } from '../../../lib/i18n'
import { tabUnder } from '../../../lib/nav-logic'
import { useSession } from '../../../lib/session'
import { Button, Card, Empty, Msg, Screen, Skeleton, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { launcherHas } from '../../../core/socle/apps.ts'
import { sortRules, type Catalog, type Rule, type Template } from '../../../core/apps/chain/rules/chain.ts'
import { RuleCard } from './RuleCard'
import { usableTemplates, withRule } from './rules-logic.ts'

/** Sans Chain Maker ouvert à la personne (`apps.chain` de la configuration) : retour en arrière. Seulement sur l'écran
 *  affiché : l'onglet Chain reste monté en arrière-plan, et son retour, sans historique d'onglets, fermerait l'écran
 *  posé par-dessus. */
export function useChainAccess(): boolean {
  const router = useRouter()
  const focused = useIsFocused()
  const { ready, config } = useSession()
  const open = launcherHas(config?.apps, 'chain')
  useEffect(() => {
    if (!ready || open || !focused) return
    if (router.canGoBack()) router.back()
    else router.replace('/')
  }, [ready, open, focused]) // eslint-disable-line react-hooks/exhaustive-deps -- router omis : seul un changement de ready, de open ou du focus décide de quitter l'écran
  return open
}

/** Libellé de la flèche d'un écran de Chain posé sur les onglets, relu à chaque changement de la pile. Sur un autre
 *  écran (l'éditeur posé sur la fiche), undefined : le titre de cet écran sert de libellé. */
export function useChainBackTitle(): string | undefined {
  const { key } = useRoute()
  return useNavigationState(stack => {
    const tab = tabUnder(stack, key)
    if (!tab) return undefined
    return tab.name === 'chain' ? t('Automatisations') : t('Retour')
  })
}

function TemplateCard({ tpl, onUse }: { tpl: Template; onUse: () => void }) {
  return (
    <Card style={{ gap: space.xs }}>
      <Txt bold>{tpl.title}</Txt>
      {tpl.description ? <Txt small muted>{tpl.description}</Txt> : null}
      {tpl.gain ? <Txt size={12} muted>{tpl.gain}</Txt> : null}
      <Button small icon="plus" title={t('Pré-remplir')} onPress={onUse} style={{ alignSelf: 'flex-start' }} />
    </Card>
  )
}

export function RulesScreen() {
  const router = useRouter()
  const [rules, setRules] = useState<Rule[] | null>(null)
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [err, setErr] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const seq = useRef(0)
  const load = useCallback(async () => {
    const n = ++seq.current
    try {
      const [r, cat] = await Promise.all([getChainRules(), getChainCatalog()])
      if (n === seq.current) { setRules(r); setCatalog(cat); setErr('') }
    } catch (e) { if (n === seq.current) setErr((e as Error)?.message || t('Chargement impossible')) }
  }, [])
  useFocusEffect(useCallback(() => { load() }, [load]))
  const refresh = async () => { setRefreshing(true); try { await load() } finally { setRefreshing(false) } }

  const update = async (p: Promise<Rule>) => {
    const rule = await p
    setRules(list => (list ? withRule(list, rule) : list))
  }
  const create = (modele?: string) => router.push({ pathname: '/chain/edit', params: modele ? { modele } : {} } as never)
  const templates = usableTemplates(catalog)

  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      <Txt muted>{t('Des automatisations simples : quand quelque chose arrive, Chapote s’en occupe.')}</Txt>
      {rules?.length ? <Button kind="primary" small icon="plus" title={t('Nouvelle automatisation')} onPress={() => create()} style={{ alignSelf: 'flex-start' }} /> : null}
      {err ? <><Msg kind="err">{err}</Msg><Button title={t('Réessayer')} icon="refresh" onPress={load} /></> : null}
      {(!rules || !catalog) && !err ? <Skeleton h={140} n={3} /> : null}
      {rules && catalog && !rules.length ? (
        <View style={{ gap: space.sm }}>
          <Empty title={t('Aucune automatisation')} icon="bolt"
            action={<Button kind="primary" small icon="plus" title={t('Nouvelle automatisation')} onPress={() => create()} />}>
            {templates.length ? t('Partez d’un modèle ou créez la vôtre.') : t('Créez votre première automatisation.')}
          </Empty>
          {templates.map(tpl => <TemplateCard key={tpl.key} tpl={tpl} onUse={() => create(tpl.key)} />)}
        </View>
      ) : null}
      {catalog && rules ? sortRules(rules, catalog).map(r => (
        <RuleCard key={r.id} rule={r} catalog={catalog}
          onOpen={() => router.push({ pathname: '/chain/[id]', params: { id: String(r.id) } } as never)}
          onToggle={on => update(setChainRuleEnabled(r.id, on))}
          onReactivate={() => update(reactivateChainRule(r.id))} />
      )) : null}
    </Screen>
  )
}
