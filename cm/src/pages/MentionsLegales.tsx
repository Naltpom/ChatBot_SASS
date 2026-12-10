// Mentions légales de cm.chapote.fr (/mentions-legales), page publique PRÉ-RENDUE au build (src/prerender.tsx,
// scripts/prerender.mjs) : le nom de l'éditeur figure en clair dans le HTML servi, sans JavaScript (vérification
// d'entreprise Meta, qui lit cette page). Texte en français (obligation légale française).
// Champs vides = ligne retirée de la page.
import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { BrandMark } from '../components/ui'
import LegalFooter from '../components/LegalFooter'

export const EDITOR = {
  name: 'Nathan Provost',
  address: '1 rue du Danube, 78990 Élancourt, France',
  email: 'legal@chapote.fr',
  privacyEmail: 'rgpd@chapote.fr',      // données personnelles (même adresse que la politique de confidentialité)
  // TODO(Nathan) : numéro de téléphone, à afficher seulement s'il le confirme.
  phone: '',
  // Particulier, pas d'immatriculation (l'ancienne EI de 2020 est cessée : ne pas l'afficher). Le jour où une
  // entreprise existe : son SIREN ici (la ligne apparaît) et `status` à adapter.
  status: 'personne physique (particulier, non immatriculé au registre national des entreprises)',
  siren: '',
}

// Hébergeur : cm.chapote.fr tourne sur le même serveur que chapote.fr (docker-compose.prod.yml), chez OVH
// (mêmes coordonnées que app/src/legal/MENTIONS_LEGALES.md). Champ vide = ligne retirée.
export const HOST = {
  name: 'OVH SAS, serveurs situés en France (Gravelines)',
  address: '2 rue Kellermann, 59100 Roubaix, France',
  phone: '+33 9 72 10 10 07',
}

export default function MentionsLegales() {
  useEffect(() => { document.title = 'Mentions légales · Chapote CM'; window.scrollTo(0, 0) }, [])
  const hostKnown = Boolean(HOST.name)
  return (
    <div style={{ minHeight: '100dvh', background: 'var(--bg)' }}>
      <header style={{ maxWidth: 760, margin: '0 auto', padding: '16px 16px 0', display: 'flex', alignItems: 'center', gap: 10 }}>
        <Link to="/" className="row-nw" style={{ gap: 8, color: 'var(--text)', fontWeight: 700 }} aria-label="Chapote CM, accueil"><BrandMark size={28} />Chapote CM</Link>
      </header>
      <main className="legal" style={{ maxWidth: 760, margin: '0 auto', padding: '8px 16px 48px', lineHeight: 1.6, overflowWrap: 'anywhere' }}>
        <h1>Mentions légales</h1>
        <p>Le site <strong>cm.chapote.fr</strong> et le service <strong>Chapote CM</strong> (application « Chapote Publisher » chez Meta) sont édités par :</p>

        <h2 id="editeur">Éditeur</h2>
        <ul>
          <li><strong>Éditeur :</strong> {`${EDITOR.name}, ${EDITOR.status}`}</li>
          <li><strong>Adresse :</strong> {EDITOR.address}</li>
          <li><strong>Contact :</strong> <a href={`mailto:${EDITOR.email}`}>{EDITOR.email}</a></li>
          {EDITOR.phone && <li><strong>Téléphone :</strong> {EDITOR.phone}</li>}
          {EDITOR.siren && <li><strong>SIREN :</strong> {EDITOR.siren}</li>}
        </ul>

        <h2 id="directeur-de-la-publication">Directeur de la publication</h2>
        <p>{EDITOR.name}</p>

        <h2 id="hebergeur">Hébergeur</h2>
        {hostKnown ? (
          <ul>
            <li><strong>Hébergeur :</strong> {HOST.name}</li>
            {HOST.address && <li><strong>Adresse :</strong> {HOST.address}</li>}
            {HOST.phone && <li><strong>Téléphone :</strong> {HOST.phone}</li>}
          </ul>
        ) : (
          <p>Le site est hébergé sur un serveur exploité par l’éditeur. Coordonnées du fournisseur du serveur : sur demande à <a href={`mailto:${EDITOR.email}`}>{EDITOR.email}</a>.</p>
        )}

        <h2 id="donnees-personnelles">Données personnelles</h2>
        <p>Le traitement des données (comptes TikTok, YouTube, Instagram, Threads, Pages Facebook et profils LinkedIn connectés, vidéos, statistiques) est décrit dans la <Link to="/privacy">politique de confidentialité</Link>. Pour exercer vos droits : <a href={`mailto:${EDITOR.privacyEmail}`}>{EDITOR.privacyEmail}</a>.</p>

        <h2 id="propriete-intellectuelle">Propriété intellectuelle</h2>
        <p>Les éléments du service (marque « Chapote », logo, interface, code, textes) sont la propriété de l’éditeur, sauf mention contraire. Toute reproduction non autorisée est interdite.</p>
      </main>
      <LegalFooter />
    </div>
  )
}
