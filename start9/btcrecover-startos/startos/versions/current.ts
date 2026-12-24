import { IMPOSSIBLE, VersionInfo } from '@start9labs/start-sdk'

export const current = VersionInfo.of({
  version: '1.13.0:0',
  releaseNotes: {
    en_US: 'First StartOS package of BTCRecover, with its own web interface.',
    es_ES:
      'Primer paquete de BTCRecover para StartOS, con su propia interfaz web.',
    de_DE: 'Erstes StartOS-Paket von BTCRecover, mit eigener Weboberfläche.',
    pl_PL:
      'Pierwszy pakiet BTCRecover dla StartOS, z własnym interfejsem webowym.',
    fr_FR:
      'Premier paquet StartOS de BTCRecover, avec sa propre interface web.',
  },
  migrations: {
    up: async ({ effects }) => {},
    down: IMPOSSIBLE,
  },
})
