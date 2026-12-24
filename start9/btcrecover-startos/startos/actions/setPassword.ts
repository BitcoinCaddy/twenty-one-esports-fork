import { utils } from '@start9labs/start-sdk'
import { storeJson } from '../fileModels/store.json'
import { i18n } from '../i18n'
import { sdk } from '../sdk'
import { hashPassword } from '../utils'

export const setPassword = sdk.Action.withoutInput(
  'set-password',

  async ({ effects }) => ({
    name: i18n('Create Password'),
    description: i18n('Create a new password for the web interface'),
    warning: (await storeJson.read((s) => s.uiPasswordHash).const(effects))
      ? i18n(
          'This replaces the current password and restarts the service. A running search ends, and all inputs and results are erased.',
        )
      : null,
    allowedStatuses: 'any',
    group: null,
    visibility: 'enabled',
  }),

  async ({ effects }) => {
    const password = utils.getDefaultString({
      charset: 'a-z,A-Z,0-9',
      len: 24,
    })
    await storeJson.merge(effects, { uiPasswordHash: hashPassword(password) })

    return {
      version: '1',
      title: i18n('Your Password'),
      message: i18n(
        'Save it in your password manager. StartOS keeps only a hash and cannot show it again.',
      ),
      result: {
        type: 'single',
        value: password,
        masked: true,
        copyable: true,
        qr: false,
      },
    }
  },
)
