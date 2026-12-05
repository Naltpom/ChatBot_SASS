import js from '@eslint/js';
import comments from '@eslint-community/eslint-plugin-eslint-comments';
import depend from 'eslint-plugin-depend';
import reactHooks from 'eslint-plugin-react-hooks';
import unicorn from 'eslint-plugin-unicorn';
import { defineConfig, globalIgnores } from 'eslint/config';
import tseslint from 'typescript-eslint';

export default defineConfig([
  // src/core est une copie générée de shared/cm-core : on la corrige à la source.
  globalIgnores([
    'src/core/**',
    'plugins/**',
    'scripts/**',
    'app.config.js',
    'eslint.config.mjs',
    '.expo/**',
    'dist/**',
    'web-build/**',
    'ios/**',
    'android/**',
  ]),
  {
    files: ['src/**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      tseslint.configs.strict,
      reactHooks.configs.flat.recommended,
    ],
    linterOptions: { reportUnusedDisableDirectives: 'error' },
    plugins: {
      '@eslint-community/eslint-comments': comments,
      depend,
      unicorn,
    },
    rules: {
      'no-var': 'error',
      'prefer-const': 'error',
      'react-hooks/exhaustive-deps': 'error',
      'react-hooks/incompatible-library': 'error',
      'react-hooks/unsupported-syntax': 'error',
      'depend/ban-dependencies': 'error',
      '@eslint-community/eslint-comments/require-description': 'error',
      '@eslint-community/eslint-comments/no-unlimited-disable': 'error',
      'unicorn/prefer-at': 'error',
      'unicorn/prefer-string-replace-all': 'error',
      'unicorn/prefer-includes': 'error',
      'unicorn/prefer-object-from-entries': 'error',
      'unicorn/prefer-date-now': 'error',
      'unicorn/prefer-keyboard-event-key': 'error',
      'unicorn/prefer-query-selector': 'error',
      'unicorn/prefer-dom-node-append': 'error',
      'unicorn/prefer-add-event-listener': 'error',
      'unicorn/prefer-modern-dom-apis': 'error',
      'no-restricted-imports': [
        'error',
        {
          paths: [
            {
              name: 'react-native',
              importNames: ['Animated'],
              message: 'Utiliser react-native-reanimated.',
            },
            {
              name: 'react-native',
              importNames: [
                'TouchableOpacity',
                'TouchableHighlight',
                'TouchableWithoutFeedback',
                'TouchableNativeFeedback',
              ],
              message: 'Utiliser Pressable.',
            },
            { name: 'react-native', importNames: ['Image'], message: 'Utiliser expo-image.' },
          ],
        },
      ],
      'no-restricted-syntax': [
        'error',
        {
          selector: "CallExpression[callee.name='forwardRef']",
          message: 'React 19 : passer ref comme une prop, sans forwardRef.',
        },
        {
          selector: "CallExpression[callee.property.name='forwardRef']",
          message: 'React 19 : passer ref comme une prop, sans forwardRef.',
        },
      ],
    },
  },
]);
