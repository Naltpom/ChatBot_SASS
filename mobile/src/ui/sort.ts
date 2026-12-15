// Libellé d'une puce de tri (testé avec Node).
/** Tri : libellé avec flèche du sens. */
export const sortLabel = (label: string, active: boolean, order: 'asc' | 'desc') => (active ? `${label} ${order === 'asc' ? '↑' : '↓'}` : label)
