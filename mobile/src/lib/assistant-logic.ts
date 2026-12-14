// Règles de l'onglet Assistant sans React Native (testées : assistant-logic.test.ts).

/** Identifiant d'une demande de jeton « mes données » envoyée par la page de l'assistant, ou null. Seule la page
 *  chargée à l'adresse `base` peut la faire : une autre page ouverte dans la WebView n'obtient jamais le jeton. */
export function tokenRequestId(data: string, url: string | undefined, base: string): string | null {
  const fromBase = !!url && (url === base || (url.startsWith(base) && ['?', '#', '/'].includes(url.charAt(base.length))))
  if (!fromBase) return null
  let m: unknown
  try { m = JSON.parse(data) } catch { return null }
  if (typeof m !== 'object' || m === null || !('kind' in m) || m.kind !== 'token' || !('id' in m) || typeof m.id !== 'string') return null
  return m.id
}
