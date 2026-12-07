// Règles et procédures (cliquet, suppressions, allow* de css/use-baseline) : docs/BONNES-PRATIQUES.md.
import css from '@eslint/css';
import js from '@eslint/js';
import comments from '@eslint-community/eslint-plugin-eslint-comments';
import depend from 'eslint-plugin-depend';
import reactHooks from 'eslint-plugin-react-hooks';
import unicorn from 'eslint-plugin-unicorn';
import { defineConfig } from 'eslint/config';
import globals from 'globals';
import tseslint from 'typescript-eslint';

const code = ['src/**/*.{ts,tsx}'];

export default defineConfig(
  { ignores: ['dist/', 'dist-ssr/', 'public/', 'scripts/', 'vite.config.ts', 'eslint.config.js'] },
  {
    files: code,
    extends: [js.configs.recommended, tseslint.configs.strict, reactHooks.configs.flat.recommended],
    languageOptions: { globals: globals.browser },
    plugins: { depend, unicorn, '@eslint-community/eslint-comments': comments },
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
    },
  },
  {
    files: ['src/**/*.css'],
    language: 'css/css',
    plugins: { css },
    rules: {
      'css/use-baseline': [
        'error',
        {
          available: 'widely',
          // Ignorées sans dommage par un navigateur qui ne les connaît pas : pas besoin de @supports.
          allowProperties: [
            'accent-color',
            'overscroll-behavior',
            'overscroll-behavior-x',
            'resize',
            'scrollbar-width',
            'user-select',
          ],
          allowPropertyValues: { 'font-family': ['ui-monospace'] },
          // Sans lui, l'élément paraît directement dans son état final, sans transition d'entrée.
          allowAtRules: ['starting-style'],
        },
      ],
    },
  },
);
