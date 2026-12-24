export const DEFAULT_LANG = 'en_US'

const dict = {
  // main.ts
  'Web Interface': 0,
  'The web interface is ready': 1,
  'The web interface is not ready': 2,
  Isolation: 3,
  'No network access, data stays in memory': 4,
  'Not fully isolated on this server. The web interface shows what is missing.': 5,
  'Search finished': 6,
  'Open the web interface to see the result.': 7,

  // interfaces.ts
  'Web UI': 8,
  'Set up searches and see their results': 9,

  // actions/setPassword.ts
  'Create Password': 10,
  'Create a new password for the web interface': 11,
  'This replaces the current password and restarts the service. A running search ends, and all inputs and results are erased.': 12,
  'Your Password': 13,
  'Save it in your password manager. StartOS keeps only a hash and cannot show it again.': 14,

  // init/watchPassword.ts
  'The web interface needs a password': 15,
} as const

/**
 * Plumbing. DO NOT EDIT.
 */
export type I18nKey = keyof typeof dict
export type LangDict = Record<(typeof dict)[I18nKey], string>
export default dict
