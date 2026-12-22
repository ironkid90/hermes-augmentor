import { mkdir, readFile, rename, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { homedir } from 'node:os'

export function resolveDataDir(customDir) {
  if (typeof customDir === 'string' && customDir.trim().length > 0) {
    return customDir.trim()
  }
  const profileDir = process.env.DSH_PROFILE_DIR
  if (profileDir && profileDir.trim().length > 0) {
    return join(profileDir, '.hermes-augmentor')
  }
  return join(homedir(), '.dsh', 'hermes-augmentor')
}

export class JsonStore {
  constructor(filePath, initialFactory) {
    this.filePath = filePath
    this.initialFactory = initialFactory
    this._tail = Promise.resolve()
  }

  async read() {
    try {
      const raw = await readFile(this.filePath, 'utf8')
      const parsed = JSON.parse(raw)
      return parsed && typeof parsed === 'object' ? parsed : this.initialFactory()
    } catch (err) {
      if (err && err.code === 'ENOENT') {
        return this.initialFactory()
      }
      throw err
    }
  }

  async _writeAtomic(data) {
    const dir = dirname(this.filePath)
    await mkdir(dir, { recursive: true })
    const tmp = `${this.filePath}.${process.pid}.${Date.now()}.${Math.random().toString(16).slice(2)}.tmp`
    await writeFile(tmp, JSON.stringify(data, null, 2) + '\n', 'utf8')
    await rename(tmp, this.filePath)
  }

  update(mutator) {
    const run = this._tail.then(async () => {
      const current = await this.read()
      const result = await mutator(current)
      const next = result && typeof result === 'object' && 'state' in result ? result.state : current
      await this._writeAtomic(next)
      return result && typeof result === 'object' && 'value' in result ? result.value : next
    })
    this._tail = run.then(() => undefined, () => undefined)
    return run
  }
}

export function isoNow() {
  return new Date().toISOString()
}

export function utf8Bytes(str) {
  return Buffer.byteLength(String(str ?? ''), 'utf8')
}

const SENSITIVE_PATTERNS = [
  /\b(?:sk|pk|rk)-(?:live|test|proj|ant|or)-[A-Za-z0-9_-]{16,}\b/i,
  /\bgh[pousr]_[A-Za-z0-9]{20,}\b/,
  /\bAIza[0-9A-Za-z_-]{30,}\b/,
  /\bAKIA[0-9A-Z]{16}\b/,
  /-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----/,
  /\bBearer\s+[A-Za-z0-9._~+/-]{24,}={0,2}\b/i,
]

export function containsSensitiveMaterial(text) {
  const s = String(text ?? '')
  return SENSITIVE_PATTERNS.some(re => re.test(s))
}

export function validateId(value, label = 'id') {
  if (typeof value !== 'string' || !/^[a-z][a-z0-9_-]{0,31}$/.test(value)) {
    throw new Error(`${label} must match /^[a-z][a-z0-9_-]{0,31}$/`)
  }
  return value
}
