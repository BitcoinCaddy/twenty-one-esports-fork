import { setupManifest } from '@start9labs/start-sdk'
import { long, short } from './i18n'

export const manifest = setupManifest({
  id: 'btcrecover',
  title: 'BTCRecover',
  license: 'GPL-2.0-or-later',
  packageRepo: 'https://github.com/BitcoinCaddy/twenty-one-esports-fork',
  upstreamRepo: 'https://github.com/3rdIteration/btcrecover',
  marketingUrl: 'https://btcrecover.readthedocs.io/',
  donationUrl: null,
  description: { short, long },
  volumes: ['startos'],
  images: {
    main: {
      source: { dockerBuild: {} },
      arch: ['x86_64', 'aarch64'],
    },
  },
})
