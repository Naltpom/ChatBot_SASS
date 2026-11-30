# cm : une personne = un seul tiroir (plan, décidé le 01/12/2026)

## Pourquoi
cm range aujourd'hui les comptes dans des « espaces » : les comptes perso d'une personne, ou une équipe
(`organizations`, la même table que chapote.fr). Le premier partage d'un groupe crée une équipe en coulisse et y
déménage tout. Résultat : un perso vide qui garde des choses (le Drive le 30/11), des écrans qui regardent le
mauvais espace, des comptes connectés au mauvais endroit (Threads le 30/11). L'interface ne parle déjà plus
d'espace ; le serveur doit suivre.

## Modèle cible (cm seulement ; chapote.fr garde ses équipes pour ses chatbots et sa facturation)
```
Personne ──1─N──> Compte réseau        propriétaire : son Drive reçoit les vidéos
Personne ──1─N──> Groupe               propriétaire du groupe
Groupe   ──N─N──> Compte réseau        un compte peut être dans plusieurs groupes (cm_group_accounts)
Personne ──N─N──> Groupe + rôle        membres du groupe : Admin / Peut publier / Lecture seule (cm_group_shares)
Personne ──1─N──> Stockage Drive       attribuable à un groupe ou à un compte
```
- **Partager = ajouter quelqu'un à un groupe.** Pas de partage compte par compte : pour partager un compte seul,
  on le met dans un groupe. Les groupes implicites « Accès de … » deviennent de vrais groupes visibles.
- **Plus d'accès « tous les comptes d'une équipe »** : un ancien membre sans limite devient membre de chacun des
  groupes du propriétaire (avec son rôle).
- **Groupe** : photo, titre et description ; par défaut la photo et le nom du premier compte ajouté, à valider et
  modifiables.
- La table `organizations` (et `memberships`) n'est plus lue par cm ; les colonnes `organization_id` des tables cm
  restent vides (gardées pour un retour arrière, supprimées plus tard).

## Inventaire de la production (01/12/2026, `GET /api/cm/debug/fusion-inventory`)
| Équipe | Propriétaire | Membres | Groupes | Comptes (actifs / déconnectés) | Publications cm | Hors cm |
|---|---|---|---|---|---|---|
| 3 « Espace de Nathan Provost » | Nathan | 2 (dont « Play Review » limité au groupe Neuron) | 5 | 16 / 2 | 229 | 95 TikTok, 2 YouTube |
| 4 « Comptes de Meta Review » | compte de revue Meta | 2 (dont Nathan, admin du groupe) | 1 | 1 / 2 | 42 | 0 |

Aucun chatbot chapote.fr dans ces équipes. Une seule personne a des comptes perso ET une équipe (la revue Meta :
1 Instagram déconnecté en perso).

## Étapes (une PR chacune, déployée et vérifiée avant la suivante)
1. **Droits par groupe, sans équipe** (`services/cm_access.py`) : ce que je vois = mes comptes + ceux des groupes
   dont je suis membre ; rôle par compte = le plus haut de mes groupes. Lu à côté de l'ancien calcul, comparé en
   production (journal des écarts), sans encore servir.
2. **Migration des données** (script avec simulation et rapport, sauvegarde avant) : tout ce qui appartient à une
   équipe dans cm passe à son propriétaire (comptes, publications TikTok / YouTube comprises, groupes, Drive, dossiers,
   mots-clés, commentaires, propositions) ; membres et rôles cm → membres des groupes ; groupes implicites
   → groupes visibles. Contrôles : chaque compte, publication et accès existe toujours, personne ne perd d'accès.
3. **Bascule** : l'API ne lit plus que le propriétaire et les groupes ; `org_id` accepté et ignoré (apps déjà
   installées) ; `/spaces` ne renvoie qu'un élément ; le premier partage ne crée plus d'équipe ; connexions toujours
   chez la personne.
4. **Interfaces** : site et app sans logique d'espace (`shared/cm-core/spaces.ts` simplifié), groupes avec photo,
   titre et description, page Partage = membres des groupes.
5. **Routines claude-cloud** : `compte.json` → `diffusion.org_id` et `scripts/chapote_cm.py` sans équipe.
6. **Ménage** : colonnes `organization_id` des tables cm et routes de maintenance de la transition supprimées.

## Risques
- Droits (étape 1) : le plus sensible ; d'où le calcul en double et la comparaison avant la bascule.
- chapote.fr partage les tables TikTok / YouTube : ses pages TikTok / YouTube lisent les comptes par équipe ; après la
  migration elles les verront chez la personne (Nathan est le seul concerné aujourd'hui). À vérifier à l'étape 3.
- Apps Android déjà installées : continuent d'envoyer `org_id` ; il est ignoré, rien ne casse.
