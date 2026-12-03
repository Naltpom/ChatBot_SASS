// Sélecteur de date (ou date et heure) du navigateur : seulement sur le web (./WebDateInput.web.tsx). Sur Android et
// iOS, les écrans gardent @react-native-community/datetimepicker : ce composant n'y affiche rien.
export interface WebDateInputProps {
  mode: 'date' | 'datetime'
  value: Date | null
  onChange: (d: Date) => void
  min?: Date
  max?: Date
  disabled?: boolean
  label: string
}
export function WebDateInput(_props: WebDateInputProps): null { return null }
