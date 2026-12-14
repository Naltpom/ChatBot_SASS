import admin from './admin/manifest.ts'
import chain from './chain/manifest.ts'
import clip from './clip/manifest.ts'
import community from './community/manifest.ts'
import content from './content/manifest.ts'
import espace from './espace/manifest.ts'
import type { AppManifest } from './define.ts'

export const APPS: AppManifest[] = [content, community, clip, chain, espace, admin]
