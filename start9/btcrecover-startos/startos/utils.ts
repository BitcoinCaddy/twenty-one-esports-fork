import { randomBytes, scryptSync } from 'node:crypto'

export const uiPort = 8080

/** The format that `password_matches` in app/server.py understands. */
export const hashPassword = (password: string) => {
  const [N, r, p] = [16384, 8, 1]
  const salt = randomBytes(16)
  const hash = scryptSync(password, salt, 32, { N, r, p })
  return ['scrypt', N, r, p, salt.toString('hex'), hash.toString('hex')].join(
    ':',
  )
}
