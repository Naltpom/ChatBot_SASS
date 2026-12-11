/** Glyphe plein : un tracé de la case 24 × 24 rempli de la couleur du texte, formes imbriquées creusées (evenodd).
 *  Décoratif : le texte voisin le nomme. */
export function Glyph({ d, size = 32 }: { d: string; size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="currentColor" style={{ flex: 'none' }}>
      <path d={d} fillRule="evenodd" />
    </svg>
  )
}
