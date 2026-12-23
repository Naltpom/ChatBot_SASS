import type { Widget } from 'expo-widgets'
import type { AllProps, WidgetName } from './logic.ts'

/** Widgets de la plateforme ; null là où il n'y en a pas (web). */
export type WidgetSet = { [K in WidgetName]: Widget<AllProps[K]> | null }
