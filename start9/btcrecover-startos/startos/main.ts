import { storeJson } from './fileModels/store.json'
import { i18n } from './i18n'
import { sdk } from './sdk'
import { uiPort } from './utils'

type Health = { network: boolean; ram: boolean; finished: number }

export const main = sdk.setupMain(async ({ effects }) => {
  const hash = await storeJson.read((s) => s.uiPasswordHash).const(effects)
  if (!hash) throw new Error(i18n('The web interface needs a password'))

  let finishedBefore = 0

  return sdk.Daemons.of(effects)
    .addDaemon('primary', {
      subcontainer: sdk.SubContainer.of(
        effects,
        { imageId: 'main' },
        sdk.Mounts.of(), // no volume: nothing it handles may reach the disk
        'btcrecover-sub',
      ),
      exec: {
        command: ['python3', '-s', '-B', '/app/launcher.py'],
        env: { UI_PASSWORD_HASH: hash },
      },
      ready: {
        display: i18n('Web Interface'),
        fn: () =>
          sdk.healthCheck.checkPortListening(effects, uiPort, {
            successMessage: i18n('The web interface is ready'),
            errorMessage: i18n('The web interface is not ready'),
          }),
      },
      requires: [],
    })
    .addHealthCheck('isolation', {
      ready: {
        display: i18n('Isolation'),
        fn: async () => {
          const response = await fetch(`http://127.0.0.1:${uiPort}/healthz`)
          const health = (await response.json()) as Health

          if (health.finished > finishedBefore) {
            await sdk.notification.create(effects, {
              level: 'info',
              title: i18n('Search finished'),
              message: i18n('Open the web interface to see the result.'),
            })
          }
          finishedBefore = health.finished

          return health.network && health.ram
            ? {
                result: 'success',
                message: i18n('No network access, data stays in memory'),
              }
            : {
                result: 'failure',
                message: i18n(
                  'Not fully isolated on this server. The web interface shows what is missing.',
                ),
              }
        },
      },
      requires: ['primary'],
    })
})
