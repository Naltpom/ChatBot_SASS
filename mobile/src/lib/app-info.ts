// Version de l'app installée, du code en cours (mise à jour EAS) et du téléphone : Réglages › Aide et avis ›
// À propos, et jointe à chaque avis. Logique et tests : app-info-logic.ts.
import * as Application from 'expo-application'
import Constants from 'expo-constants'
import * as Device from 'expo-device'
import * as Updates from 'expo-updates'
import { Platform } from 'react-native'
import { feedbackClient, osLabel, type AppInfo } from './app-info-logic'

export function appInfo(): AppInfo {
  const embedded = !Updates.isEnabled || Updates.isEmbeddedLaunch
  return {
    platform: Platform.OS,
    version: Application.nativeApplicationVersion ?? Constants.expoConfig?.version ?? null,
    build: Application.nativeBuildVersion ?? null,
    updateId: embedded ? null : Updates.updateId,
    updateAt: embedded ? null : Updates.createdAt,
    os: osLabel(Device.osName, Device.osVersion, Device.modelName),
  }
}

/** Champ « client » d'un avis (POST /api/cm/mobile/feedback). */
export const appClient = () => feedbackClient(appInfo())
