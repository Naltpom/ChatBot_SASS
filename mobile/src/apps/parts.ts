// Parties qu'une app prête à une autre (lib/app-parts.ts), fournies avant le premier écran.
import { provideParts } from '../lib/app-parts'
import { commentsPart } from './community/inbox'

provideParts({ comments: commentsPart })
