/** Page où revenir après la connexion (`?suite=`) : un chemin du site seulement. Une barre oblique inverse ou un
 *  caractère de contrôle refusé, car les navigateurs les lisent comme « // » ou les retirent : « /\exemple.com » ou
 *  « /<tab>/exemple.com » mèneraient hors du site. */
export function safeNextPath(raw: string | null): string {
  const next = raw || '/'
  const unsafe = !next.startsWith('/') || next.startsWith('//')
    || [...next].some(c => c === '\\' || c.charCodeAt(0) < 32 || c.charCodeAt(0) === 127)
  return unsafe ? '/' : next
}
