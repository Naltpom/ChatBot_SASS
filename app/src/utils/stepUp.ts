// Re-vérification (« step-up ») de la session ouverte, sans React.
//
// Une session ouverte par un appareil de confiance (« C'est mon appareil » sur cm.chapote.fr : le cookie de
// session est commun à .chapote.fr) n'a pas franchi le second facteur. L'administration l'exige quand même :
// l'API répond 403 `twofa_session_required` (core/security.require_superadmin), ou `twofa_setup_required`
// quand le compte n'a aucun second facteur. Même règle à l'ajout d'une méthode de vérification.
//
// api.ts fait passer chaque appel par `withStepUp` : au premier `twofa_session_required`, la fenêtre
// (components/StepUpHost.tsx, enregistrée par `setStepUpHandler`) demande le code, la passkey ou un code
// de secours ; la session courante devient vérifiée (POST /api/auth/2fa/step-up puis /2fa/login/*), et
// l'appel refusé est relancé UNE fois. Fenêtre fermée : l'erreur d'origine remonte (message de errors.ts).
// `twofa_setup_required` : la fenêtre explique où activer la double authentification, l'erreur remonte.

export type StepUpReason = 'twofa_session_required' | 'twofa_setup_required'

/** Ouvre la fenêtre ; résolue quand la session est vérifiée, rejetée si elle est fermée. */
export type StepUpHandler = (reason: StepUpReason) => Promise<void>

/** Refus de l'API qui demande la re-vérification ou l'activation du second facteur (sinon null). */
export function stepUpReason(e: unknown): StepUpReason | null {
  const x = e as { status?: number; message?: string } | null
  if (!x || x.status !== 403) return null
  return x.message === 'twofa_session_required' || x.message === 'twofa_setup_required' ? x.message : null
}

/** Appels de la vérification elle-même : jamais relancés par la fenêtre (pas de boucle). */
const STEP_UP_FLOW = /^\/api\/auth\/2fa\/(?:step-up|login\/)/
export const isStepUpFlow = (path: string) => STEP_UP_FLOW.test(path)

let handler: StepUpHandler | null = null
// Plusieurs appels refusés en même temps (une page qui charge plusieurs listes) : une seule fenêtre,
// tous attendent la même réponse.
let inFlight: Promise<void> | null = null

/** Enregistre la fenêtre (une à la fois) ; renvoie de quoi la retirer sans écraser une plus récente. */
export function setStepUpHandler(h: StepUpHandler): () => void {
  handler = h
  return () => { if (handler === h) handler = null }
}

function ask(reason: StepUpReason): Promise<void> {
  if (!handler) return Promise.reject(new Error('no step-up handler'))
  if (reason === 'twofa_setup_required') return handler(reason)
  if (!inFlight) inFlight = handler(reason).finally(() => { inFlight = null })
  return inFlight
}

/** Exécute `fn` ; refusée faute de re-vérification : fenêtre, puis une seule relance. */
export async function withStepUp<T>(fn: () => Promise<T>, path = ''): Promise<T> {
  try {
    return await fn()
  } catch (e) {
    const reason = stepUpReason(e)
    if (!reason || !handler || isStepUpFlow(path)) throw e
    if (reason === 'twofa_setup_required') {
      ask(reason).catch(() => {})
      throw e
    }
    try { await ask(reason) } catch { throw e }
    return fn()
  }
}
