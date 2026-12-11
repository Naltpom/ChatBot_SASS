// Helpers spécifiques aux specs WIDGET du lot 2 — volontairement séparés de
// helpers.ts (qui appartient au lot 1) : zéro chevauchement de fichiers.
//
// RÈGLE ABSOLUE (MOCK_AI=false, vraies clés IA) : les bots exercés ici sont en
// mode tree (input masqué, aucun chemin IA possible) et AUCUNE requête réelle
// ne part vers Calendly — interceptCalendly stubbe tout l'hôte avant la
// moindre navigation.
import type { Page, Route } from '@playwright/test'
import type { E2EState } from './global-setup'

// Arbre à nœuds typés, conforme à tree_engine.validate_tree :
// - appointment : 'url' https:// obligatoire (rendue en overlay par widget.js)
// - lead : 'email' obligatoire dans fields (formulaire dans le widget)
// L'URL Calendly n'est JAMAIS résolue en vrai : voir interceptCalendly.
export const NODES_TREE = {
  start: 'root',
  nodes: {
    root: {
      message: 'Bonjour ! Que souhaitez-vous ?',
      options: [
        { label: 'Rendez-vous', next: 'rdv' },
        { label: 'Contact', next: 'contact' },
      ],
    },
    rdv: {
      type: 'appointment',
      url: 'https://calendly.com/e2e-demo/intro',
      message: 'Choisissez un créneau :',
      options: [{ label: 'Menu principal', next: 'root' }],
    },
    contact: {
      type: 'lead',
      fields: ['email', 'message'],
      message: 'Laissez-nous vos coordonnées :',
      options: [{ label: 'Menu principal', next: 'root' }],
    },
  },
}

// Arbre à un seul chemin handoff (parcours B — live chat), conforme à
// tree_engine.validate_tree / NODE_TYPES (cas handoff : aucun champ requis en
// plus ; le message du nœud sert d'intro, widget.js enchaîne requestHandoff()
// car resp.type==='handoff'). Pas de __ai__, pas d'appointment → interceptCalendly
// non requis pour cet arbre (mais reste disponible si besoin).
export const HANDOFF_TREE = {
  start: 'root',
  nodes: {
    root: {
      message: 'Bonjour ! Comment puis-je aider ?',
      options: [{ label: 'Parler à un conseiller', next: 'live' }],
    },
    live: {
      type: 'handoff',
      message: 'Je vous mets en relation avec un conseiller…',
      options: [],
    },
  },
}

// Stub de TOUT le trafic Calendly (domaine racine + sous-domaines) : l'iframe
// de l'overlay RDV ne charge RIEN de réel. page.route s'applique aussi aux
// sous-frames en Chromium. À poser AVANT toute navigation du test.
export async function interceptCalendly(page: Page) {
  const stub = (route: Route) =>
    route.fulfill({ status: 200, contentType: 'text/html', body: '<!doctype html><title>stub e2e</title>' })
  await page.route('https://calendly.com/**', stub)
  await page.route('https://*.calendly.com/**', stub)
}

// Widget réel en mode iframe (pattern de widget.spec) : /widget-frame est
// servi par l'API ; allowed_domains ['localhost'] + ENV=dev couvrent l'origin.
export async function openFrame(page: Page, state: E2EState, publicKey: string) {
  await page.goto(`${state.apiUrl}/widget-frame?key=${publicKey}`)
}

// Arbre à deux départs : `start` (membres, audience absente) et `starts.guest`
// (visiteurs). Chaque menu a son message et son choix propres pour savoir lequel
// le widget affiche.
export const AUDIENCE_TREE = {
  start: 'root',
  starts: { guest: 'visitor' },
  nodes: {
    root: {
      message: 'Menu des membres',
      options: [{ label: 'Mes publications', next: 'posts' }],
    },
    posts: {
      message: 'Vos publications sont dans le planning.',
      options: [{ label: 'Menu principal', next: 'root' }],
    },
    visitor: {
      message: 'Menu des visiteurs',
      options: [{ label: 'Découvrir cm', next: 'discover' }],
    },
    discover: {
      message: 'cm planifie vos publications.',
      options: [{ label: 'Menu visiteur', next: 'visitor' }],
    },
  },
}

// Page hôte servie par page.route (aucun serveur derrière) qui charge le vrai
// widget.js de l'API en mode bulle, panneau ouvert au chargement. L'origine
// localhost passe le contrôle de domaine de l'API en ENV=dev.
export const AUDIENCE_PAGE = 'http://localhost:3001/__e2e/widget-audience'

export async function serveAudiencePage(page: Page, state: E2EState, publicKey: string) {
  await page.route(`${AUDIENCE_PAGE}**`, (route: Route) => {
    const audience = new URL(route.request().url()).searchParams.get('audience')
    const attr = audience ? ` data-audience="${audience}"` : ''
    route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: '<!doctype html><html><head><meta charset="utf-8"><title>Audience E2E</title></head><body>'
        + `<script src="${state.apiUrl}/widget.js" data-bot-key="${publicKey}"${attr} data-open="true" defer></script>`
        + '</body></html>',
    })
  })
}
