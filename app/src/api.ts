import { withStepUp } from './utils/stepUp'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8001'

export class ApiError extends Error {
  status: number
  // `code` machine du contrat d'erreur unifié backend ({detail, code, message}).
  // Consommé par le mapper de localisation (utils/errors.ts → errMsg).
  code?: string
  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

// Un 401 hors
// /api/auth = session expirée/absente → redirection login. Les 401 des routes
// /api/auth sont des erreurs de credentials (login, register…) : l'écran de login
// gère lui-même, on ne redirige pas. Retourne true si une redirection a été lancée.
function redirectIfSessionExpired(status: number, path: string): boolean {
  if (status === 401 && !path.startsWith('/api/auth')) {
    window.location.href = '/login'
    return true
  }
  return false
}

// Construit une ApiError à partir d'une réponse non-OK, en lisant le contrat
// d'erreur unifié ({detail, code, message}). `detail` reste la source du message
// (rétrocompat) ; `code` alimente le mapper de localisation.
async function toApiError(res: Response, fallback: string): Promise<ApiError> {
  const data = await res.json().catch(() => ({} as any))
  return new ApiError(res.status, data.detail || data.message || fallback, data.code)
}

// Le JWT dashboard vit dans un cookie httpOnly `chapote_session` : inaccessible
// au JS. `credentials: 'include'` fait porter ce cookie sur chaque
// requête (l'API renvoie Access-Control-Allow-Credentials + origine explicite).
// Refus `twofa_session_required` (administration depuis une session d'appareil de confiance) : fenêtre de
// re-vérification puis une relance (utils/stepUp.ts) — vrai aussi pour postFile, postForm et putBytes.
export function api<T = any>(path: string, options: { method?: string; body?: any } = {}): Promise<T> {
  return withStepUp(() => request<T>(path, options), path)
}

async function request<T>(path: string, options: { method?: string; body?: any }): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }

  const res = await fetch(`${API_URL}${path}`, {
    method: options.method || 'GET',
    headers,
    credentials: 'include',
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  })

  redirectIfSessionExpired(res.status, path)
  if (!res.ok) {
    throw await toApiError(res, `Erreur ${res.status}`)
  }
  return res.json()
}

// Upload multipart générique (PDF de la base de connaissances, image…) — pas de
// Content-Type manuel (le navigateur pose le boundary).
export function postFile<T = any>(path: string, file: File, field = 'file'): Promise<T> {
  return withStepUp(() => postFileOnce<T>(path, file, field), path)
}

async function postFileOnce<T>(path: string, file: File, field: string): Promise<T> {
  const form = new FormData()
  form.append(field, file)
  const res = await fetch(`${API_URL}${path}`, {
    method: 'POST',
    credentials: 'include',
    body: form,
  })
  if (!res.ok) {
    throw await toApiError(res, `Envoi échoué (${res.status})`)
  }
  return res.json()
}

// Upload multipart générique avec FormData PRÉ-CONSTRUITE (plusieurs champs/
// fichiers, ex. génération d'arbre depuis sources). Comme postFile : pas de
// Content-Type manuel (boundary auto), et MÊME gestion 401/
// ApiError que api(). À utiliser quand le caller assemble lui-même le FormData.
export function postForm<T = any>(path: string, form: FormData): Promise<T> {
  return withStepUp(() => postFormOnce<T>(path, form), path)
}

async function postFormOnce<T>(path: string, form: FormData): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    method: 'POST',
    credentials: 'include',
    body: form,
  })
  redirectIfSessionExpired(res.status, path)
  if (!res.ok) {
    throw await toApiError(res, `Erreur ${res.status}`)
  }
  return res.json()
}

// Envoi d'octets bruts (PUT application/octet-stream) — morceaux de la vidéo
// du module TikTok, reçus par l'API avant l'envoi à TikTok. Même gestion 401/ApiError.
export function putBytes<T = any>(path: string, body: Blob, signal?: AbortSignal): Promise<T> {
  return withStepUp(() => putBytesOnce<T>(path, body, signal), path)
}

async function putBytesOnce<T>(path: string, body: Blob, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    method: 'PUT',
    credentials: 'include',
    headers: { 'Content-Type': 'application/octet-stream' },
    body,
    signal,
  })
  redirectIfSessionExpired(res.status, path)
  if (!res.ok) {
    throw await toApiError(res, `Envoi échoué (${res.status})`)
  }
  return res.json()
}

// Consomme un flux SSE (text/event-stream) via fetch (credentials: 'include' —
// porte le cookie de session) plutôt qu'EventSource, qui ne gère pas finement
// les requêtes cross-origin avec credentials. Appelle `onEvent` pour chaque
// trame `data: <json>`. Résout quand le serveur ferme le flux ; `signal`
// permet d'annuler (timeout / démontage du composant).
export async function streamSSE(
  path: string,
  onEvent: (ev: any) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`${API_URL}${path}`, { credentials: 'include', signal })
  redirectIfSessionExpired(res.status, path)
  if (!res.ok || !res.body) {
    throw new ApiError(res.status, `Flux indisponible (${res.status})`)
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    // Trames SSE séparées par une ligne vide ; on ne lit que les lignes `data:`.
    let sep: number
    while ((sep = buffer.indexOf('\n\n')) !== -1) {
      const frame = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      const dataLine = frame.split('\n').find(l => l.startsWith('data:'))
      if (!dataLine) continue
      try { onEvent(JSON.parse(dataLine.slice(5).trim())) } catch { /* trame partielle/commentaire : ignorée */ }
    }
  }
}

// Upload d'image -> renvoie l'URL publique. Délègue à postFile (même endpoint
// multipart, champ `file`).
export async function uploadImage(file: File): Promise<string> {
  const { url } = await postFile<{ url: string }>('/api/uploads', file)
  return url
}

export { API_URL }
