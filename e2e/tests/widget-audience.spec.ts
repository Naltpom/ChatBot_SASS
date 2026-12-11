// Audience donnée par la page hôte (data-audience, setAudience) : le widget réel
// en mode bulle, sur une page servie par page.route, avec un bot DÉDIÉ en mode
// tree (input masqué, aucun chemin IA) dont l'arbre a un départ visiteur
// (`starts.guest`) et un départ membre (`start`).
import { expect, test, type Page, type Request } from '@playwright/test'
import { createBot, deleteBot, loadState } from '../helpers'
import { AUDIENCE_PAGE, AUDIENCE_TREE, serveAudiencePage } from '../widget-helpers'

const state = loadState()
// La page servie par page.route n'a pas d'adresse réseau connue : Chromium la tient pour publique
// et bloque le chargement de widget.js depuis l'API en loopback sans cette permission.
test.use({ permissions: ['local-network-access'] })
let botId: number
let publicKey: string

test.beforeAll(async ({ request }) => {
  const bot = await createBot(request, state, {
    name: `Bot audience E2E ${Date.now()}`,
    mode: 'tree',
    tree: AUDIENCE_TREE,
    design: { title: 'Bot audience E2E' },
  })
  botId = bot.id
  publicKey = bot.publicKey
})

test.afterAll(async ({ request }) => {
  await deleteBot(request, state, botId)
})

// Corps des POST /api/widget/session et /api/widget/message, dans l'ordre d'envoi.
function recordWidgetBodies(page: Page) {
  const bodies: { path: string; body: Record<string, unknown> }[] = []
  page.on('request', (req: Request) => {
    if (req.method() !== 'POST') return
    const path = new URL(req.url()).pathname
    if (path !== '/api/widget/session' && path !== '/api/widget/message') return
    bodies.push({ path, body: req.postDataJSON() ?? {} })
  })
  return bodies
}

const botMsgs = (page: Page) => page.locator('.kc-row.bot .kc-msg')
const userMsgs = (page: Page) => page.locator('.kc-row.user .kc-msg')
const option = (page: Page, label: string) => page.locator('.kc-opt', { hasText: label })

function setAudience(page: Page, audience: string) {
  return page.evaluate(
    ([key, a]) => (window as any).ChapoteWidget[key].setAudience(a),
    [publicKey, audience],
  )
}

test('data-audience="guest" : menu visiteur, audience envoyée à /session et /message', async ({ page }) => {
  const bodies = recordWidgetBodies(page)
  await serveAudiencePage(page, state, publicKey)
  await page.goto(`${AUDIENCE_PAGE}?audience=guest`)

  await expect(botMsgs(page).first()).toContainText('Menu des visiteurs')
  await expect(page.locator('.kc-inputrow')).toBeHidden()
  await expect(option(page, 'Mes publications')).toHaveCount(0)

  await option(page, 'Découvrir cm').click()
  await expect(botMsgs(page).last()).toContainText('cm planifie vos publications.')

  expect(bodies.map((b) => b.path)).toEqual(['/api/widget/session', '/api/widget/message'])
  for (const b of bodies) expect(b.body.audience).toBe('guest')
})

test('setAudience panneau ouvert : fil vidé et menu membre tout de suite', async ({ page }) => {
  const bodies = recordWidgetBodies(page)
  await serveAudiencePage(page, state, publicKey)
  await page.goto(`${AUDIENCE_PAGE}?audience=guest`)
  await option(page, 'Découvrir cm').click()
  await expect(botMsgs(page).last()).toContainText('cm planifie vos publications.')

  await setAudience(page, 'member')

  await expect(botMsgs(page)).toHaveCount(1)
  await expect(botMsgs(page).first()).toContainText('Menu des membres')
  await expect(option(page, 'Mes publications')).toBeVisible()
  await expect(userMsgs(page)).toHaveCount(0)
  const sessions = bodies.filter((b) => b.path === '/api/widget/session')
  expect(sessions.map((b) => b.body.audience)).toEqual(['guest', 'member'])

  // Même audience redonnée : rien ne change.
  await setAudience(page, 'member')
  await option(page, 'Mes publications').click()
  await expect(botMsgs(page).last()).toContainText('Vos publications sont dans le planning.')
  await expect(userMsgs(page)).toHaveCount(1)
})

test('setAudience pendant un envoi : la réponse en cours n\'est pas affichée', async ({ page }) => {
  await serveAudiencePage(page, state, publicKey)
  let release!: () => void
  const gate = new Promise<void>((resolve) => { release = resolve })
  await page.route(`${state.apiUrl}/api/widget/message`, async (route) => {
    await gate
    await route.continue()
  })
  await page.goto(`${AUDIENCE_PAGE}?audience=guest`)
  await expect(botMsgs(page).first()).toContainText('Menu des visiteurs')

  // Tous les choix affichés à un moment, même effacés ensuite par la nouvelle conversation.
  await page.evaluate(() => {
    const seen: string[] = []
    ;(window as any).__optionsSeen = seen
    new MutationObserver(() => {
      document.querySelectorAll('.kc-opt').forEach((o) => seen.push(o.textContent || ''))
    }).observe(document.body, { childList: true, subtree: true })
  })
  const sent = page.waitForRequest((req) => req.url().endsWith('/api/widget/message'))
  await option(page, 'Découvrir cm').click()
  await sent
  await setAudience(page, 'member')
  // Le fil disparaît dès le changement d'audience, avant la fin de l'envoi retenu.
  await expect(userMsgs(page)).toHaveCount(0)
  await expect(botMsgs(page)).toHaveCount(0)
  release()

  await expect(botMsgs(page).first()).toContainText('Menu des membres')
  await expect(botMsgs(page)).toHaveCount(1)
  await expect(page.locator('.kc-msg', { hasText: 'cm planifie' })).toHaveCount(0)
  await expect(userMsgs(page)).toHaveCount(0)
  const seen: string[] = await page.evaluate(() => (window as any).__optionsSeen)
  expect(seen.some((label) => label.includes('Menu visiteur'))).toBe(false)
  expect(seen.some((label) => label.includes('Mes publications'))).toBe(true)
})

test('setAudience avec une valeur inconnue : plus aucune audience envoyée', async ({ page }) => {
  const bodies = recordWidgetBodies(page)
  await serveAudiencePage(page, state, publicKey)
  await page.goto(`${AUDIENCE_PAGE}?audience=guest`)
  await option(page, 'Découvrir cm').click()
  await expect(botMsgs(page).last()).toContainText('cm planifie vos publications.')

  await setAudience(page, 'admin')
  await expect(botMsgs(page)).toHaveCount(1)
  await expect(botMsgs(page).first()).toContainText('Menu des membres')
  await expect(userMsgs(page)).toHaveCount(0)

  // null revient au même « sans audience » : rien ne change.
  await page.evaluate((key) => (window as any).ChapoteWidget[key].setAudience(null), publicKey)
  await option(page, 'Mes publications').click()
  await expect(botMsgs(page).last()).toContainText('Vos publications sont dans le planning.')
  await expect(userMsgs(page)).toHaveCount(1)

  const after = bodies.slice(2)
  expect(after.map((b) => b.path)).toEqual(['/api/widget/session', '/api/widget/message'])
  for (const b of after) expect('audience' in b.body).toBe(false)
})

test('réponse d\'avis arrivée après setAudience : son jeton n\'est pas repris', async ({ page }) => {
  await serveAudiencePage(page, state, publicKey)
  const staleToken = 'jeton-conversation-remplacee-e2e'
  let release!: () => void
  const gate = new Promise<void>((resolve) => { release = resolve })
  await page.route(`${state.apiUrl}/api/widget/feedback`, async (route) => {
    await gate
    const response = await route.fetch()
    const json = await response.json()
    await route.fulfill({ response, json: { ...json, refresh_token: staleToken } })
  })
  await page.goto(`${AUDIENCE_PAGE}?audience=guest`)
  await option(page, 'Découvrir cm').click()
  await expect(botMsgs(page).last()).toContainText('cm planifie vos publications.')

  const feedbackSent = page.waitForRequest((req) => req.url().endsWith('/api/widget/feedback'))
  await page.locator('.kc-rate button').last().click()
  await feedbackSent
  await setAudience(page, 'member')
  await expect(botMsgs(page).first()).toContainText('Menu des membres')
  const feedbackDone = page.waitForResponse((res) => res.url().endsWith('/api/widget/feedback'))
  release()
  await feedbackDone

  const nextMessage = page.waitForRequest((req) => req.url().endsWith('/api/widget/message'))
  await option(page, 'Mes publications').click()
  expect((await nextMessage).headers()['authorization']).not.toBe(`Bearer ${staleToken}`)
  await expect(botMsgs(page).last()).toContainText('Vos publications sont dans le planning.')
  const stored = await page.evaluate((key) => localStorage.getItem(`kc_sess_${key}`), publicKey)
  expect(JSON.parse(stored || '{}').token).not.toBe(staleToken)
})

test('setAudience panneau fermé : nouvelle conversation au prochain clic', async ({ page }) => {
  await serveAudiencePage(page, state, publicKey)
  await page.goto(`${AUDIENCE_PAGE}?audience=guest`)
  await option(page, 'Découvrir cm').click()
  await expect(botMsgs(page).last()).toContainText('cm planifie vos publications.')

  await page.evaluate((key) => (window as any).ChapoteWidget[key].close(), publicKey)
  await setAudience(page, 'member')
  await page.evaluate((key) => (window as any).ChapoteWidget[key].open(), publicKey)

  await expect(botMsgs(page).first()).toContainText('Menu des membres')
  await expect(botMsgs(page)).toHaveCount(1)
  await expect(userMsgs(page)).toHaveCount(0)
})

test('session gardée : reprise pour la même audience, oubliée pour une autre', async ({ page }) => {
  await serveAudiencePage(page, state, publicKey)
  await page.goto(`${AUDIENCE_PAGE}?audience=guest`)
  await option(page, 'Découvrir cm').click()
  await expect(botMsgs(page).last()).toContainText('cm planifie vos publications.')

  await page.goto(`${AUDIENCE_PAGE}?audience=guest`)
  await expect(userMsgs(page)).toHaveCount(1)
  await expect(page.locator('.kc-msg', { hasText: 'cm planifie' })).toHaveCount(1)

  await page.goto(`${AUDIENCE_PAGE}?audience=member`)
  await expect(botMsgs(page).first()).toContainText('Menu des membres')
  await expect(botMsgs(page)).toHaveCount(1)
  await expect(userMsgs(page)).toHaveCount(0)
})

test('sans data-audience : aucune clé audience envoyée, menu par défaut', async ({ page }) => {
  const bodies = recordWidgetBodies(page)
  await serveAudiencePage(page, state, publicKey)
  await page.goto(AUDIENCE_PAGE)

  await expect(botMsgs(page).first()).toContainText('Menu des membres')
  await option(page, 'Mes publications').click()
  await expect(botMsgs(page).last()).toContainText('Vos publications sont dans le planning.')

  expect(bodies.map((b) => b.path)).toEqual(['/api/widget/session', '/api/widget/message'])
  for (const b of bodies) expect('audience' in b.body).toBe(false)
})
