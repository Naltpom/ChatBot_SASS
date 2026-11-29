// Petit signal interne : des notifications viennent d'être lues (la pastille de la cloche se relit).
const subs = new Set<() => void>()
export function onNotificationsRead(fn: () => void): () => void { subs.add(fn); return () => { subs.delete(fn) } }
export function notificationsRead(): void { subs.forEach(fn => fn()) }
