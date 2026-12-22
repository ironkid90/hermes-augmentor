/**
 * Scoped Project Context engine inspired by Hermes Augmentor's project-context 1.0.0.
 * Provides allowlisted file indexing, bounded snippet search with SHA-256 staleness checks,
 * scoped decision/memory/progress journal, and compare-and-set task checkpoints.
 */

import { createHash } from 'node:crypto'
import { lstat, readFile, realpath } from 'node:fs/promises'
import { isAbsolute, normalize, relative, resolve, sep } from 'node:path'
import { containsSensitiveMaterial, isoNow, utf8Bytes, validateId } from './storage.js'

const MAX_FILE_BYTES = 128 * 1024
const MAX_ALLOWLIST_FILES = 96
const MAX_JOURNAL_RECORDS = 500
const PHASES = new Set(['plan', 'working', 'blocked', 'review', 'done'])
const SAVE_KINDS = new Set(['memory', 'decision', 'progress'])

export function createInitialContextState() {
  return {
    version: 1,
    nextId: 1,
    projects: {},
    journal: [],
    checkpoints: {},
  }
}

function sha256(buf) {
  return createHash('sha256').update(buf).digest('hex')
}

function normalizeRelPath(p) {
  if (typeof p !== 'string' || p.trim().length === 0) {
    throw new Error('path must be a non-empty relative path')
  }
  const clean = p.replace(/\\/g, '/').trim()
  if (clean.startsWith('/') || /^[A-Za-z]:/.test(clean) || clean.includes('..') || clean.startsWith('.')) {
    throw new Error(`unsafe allowlist path: "${p}"`)
  }
  return clean
}

function normalizeQueryTerms(query) {
  const raw = String(query ?? '').trim()
  if (!raw || utf8Bytes(raw) > 256) {
    throw new Error('query must be 1..256 UTF-8 bytes')
  }
  const tokens = raw
    .toLowerCase()
    .split(/[^a-z0-9_./:-]+/)
    .filter(t => t.length >= 2)
  const unique = [...new Set(tokens)].slice(0, 16)
  if (unique.length === 0) {
    throw new Error('query must contain at least one searchable term (2+ chars)')
  }
  return unique
}

function checkpointKey(project, task) {
  return `${project}::${task}`
}

export class ContextEngine {
  constructor(store, { maxBudgetBytes = 8192 } = {}) {
    this.store = store
    this.maxBudgetBytes = maxBudgetBytes
  }

  async status({ project }) {
    validateId(project, 'project')
    const state = await this.store.read()
    const proj = state.projects[project]
    if (!proj) {
      return {
        ok: true,
        configured: false,
        project,
        budget: this.maxBudgetBytes,
        files: 0,
        journalCount: 0,
        checkpoints: 0,
      }
    }
    const journalCount = state.journal.filter(r => r.project === project).length
    const checkpoints = Object.keys(state.checkpoints).filter(k => k.startsWith(`${project}::`)).length
    return {
      ok: true,
      configured: true,
      project,
      root: proj.root,
      allowlistCount: proj.allowlist.length,
      indexedFiles: Object.keys(proj.index || {}).length,
      budget: proj.budget || this.maxBudgetBytes,
      journalCount,
      checkpoints,
      updatedAt: proj.updatedAt,
    }
  }

  async configure({ project, root, allowlist, budget }) {
    validateId(project, 'project')
    if (typeof root !== 'string' || !isAbsolute(root)) {
      throw new Error('root must be an absolute directory path')
    }
    const resolvedRoot = await realpath(root)
    const files = Array.isArray(allowlist) ? allowlist : []
    if (files.length > MAX_ALLOWLIST_FILES) {
      throw new Error(`allowlist may contain at most ${MAX_ALLOWLIST_FILES} files`)
    }
    const cleanFiles = [...new Set(files.map(normalizeRelPath))]
    const resolvedBudget = budget === undefined
      ? this.maxBudgetBytes
      : Math.max(512, Math.min(this.maxBudgetBytes, Math.trunc(Number(budget))))

    return this.store.update(state => {
      const existing = state.projects[project]
      state.projects[project] = {
        project,
        root: resolvedRoot,
        allowlist: cleanFiles,
        budget: resolvedBudget,
        index: existing?.index || {},
        updatedAt: isoNow(),
      }
      return {
        state,
        value: {
          ok: true,
          project,
          root: resolvedRoot,
          allowlist: cleanFiles,
          budget: resolvedBudget,
        },
      }
    })
  }

  async index({ project }) {
    validateId(project, 'project')
    const state = await this.store.read()
    const proj = state.projects[project]
    if (!proj) {
      throw new Error(`project "${project}" is not configured; call op="configure" first`)
    }

    const nextIndex = {}
    let indexed = 0
    let unchanged = 0
    const skipped = []

    for (const rel of proj.allowlist) {
      const full = resolve(proj.root, rel)
      const relCheck = relative(proj.root, full)
      if (relCheck.startsWith('..') || isAbsolute(relCheck)) {
        skipped.push({ path: rel, reason: 'outside_root' })
        continue
      }
      try {
        const st = await lstat(full)
        if (!st.isFile() || st.isSymbolicLink()) {
          skipped.push({ path: rel, reason: 'not_regular_file' })
          continue
        }
        if (st.size > MAX_FILE_BYTES) {
          skipped.push({ path: rel, reason: 'exceeds_128kib' })
          continue
        }
        const buf = await readFile(full)
        if (buf.includes(0)) {
          skipped.push({ path: rel, reason: 'binary_file' })
          continue
        }
        const text = buf.toString('utf8')
        if (containsSensitiveMaterial(text)) {
          skipped.push({ path: rel, reason: 'sensitive_content_filtered' })
          continue
        }
        const digest = sha256(buf)
        const prev = proj.index?.[rel]
        if (prev && prev.digest === digest) {
          unchanged += 1
          nextIndex[rel] = prev
        } else {
          indexed += 1
          nextIndex[rel] = {
            path: rel,
            digest,
            bytes: buf.length,
            lines: text.split(/\r?\n/),
            indexedAt: isoNow(),
          }
        }
      } catch (err) {
        skipped.push({ path: rel, reason: err?.code || 'read_error' })
      }
    }

    await this.store.update(s => {
      if (s.projects[project]) {
        s.projects[project].index = nextIndex
        s.projects[project].updatedAt = isoNow()
      }
      return { state: s, value: true }
    })

    return {
      ok: true,
      project,
      indexed,
      unchanged,
      totalIndexed: Object.keys(nextIndex).length,
      skipped,
    }
  }

  async search({ project, task, query, limit = 6, budget }) {
    validateId(project, 'project')
    if (task !== undefined && task !== '') validateId(task, 'task')
    const terms = normalizeQueryTerms(query)
    const state = await this.store.read()
    const proj = state.projects[project]
    const maxHits = Math.max(1, Math.min(10, Math.trunc(Number(limit) || 6)))
    const cap = Math.max(512, Math.min(proj?.budget || this.maxBudgetBytes, Math.trunc(Number(budget) || proj?.budget || this.maxBudgetBytes)))

    const candidates = []
    let stale = 0

    if (proj && proj.index) {
      for (const entry of Object.values(proj.index)) {
        const lines = Array.isArray(entry.lines) ? entry.lines : []
        let currentDigest = entry.digest
        try {
          const buf = await readFile(resolve(proj.root, entry.path))
          currentDigest = sha256(buf)
        } catch {
          currentDigest = 'missing'
        }
        const isStale = currentDigest !== entry.digest
        if (isStale) stale += 1

        for (let i = 0; i < lines.length; i += 1) {
          const lower = lines[i].toLowerCase()
          let hits = 0
          for (const t of terms) {
            if (lower.includes(t)) hits += 1
          }
          if (hits > 0) {
            const start = Math.max(0, i - 1)
            const end = Math.min(lines.length - 1, i + 2)
            const excerpt = lines.slice(start, end + 1).join('\n')
            candidates.push({
              score: hits * 10 + (entry.path.toLowerCase().includes(terms[0]) ? 3 : 0),
              item: {
                kind: 'file',
                path: entry.path,
                line: start + 1,
                endLine: end + 1,
                digest: entry.digest,
                stale: isStale,
                text: excerpt,
              },
            })
            i = end
          }
        }
      }
    }

    for (const rec of state.journal) {
      if (rec.project !== project) continue
      if (rec.task && rec.task !== (task || '')) continue
      const haystack = `${rec.kind} ${rec.text} ${rec.source}`.toLowerCase()
      let hits = 0
      for (const t of terms) {
        if (haystack.includes(t)) hits += 1
      }
      if (hits > 0) {
        candidates.push({
          score: hits * 12 + (rec.kind === 'decision' ? 4 : 0),
          item: {
            kind: rec.kind,
            id: rec.id,
            task: rec.task || '',
            text: rec.text,
            source: rec.source,
            revision: rec.revision,
            updatedAt: rec.updatedAt,
          },
        })
      }
    }

    candidates.sort((a, b) => b.score - a.score)

    const items = []
    let usedBytes = 0
    let truncated = false
    for (const c of candidates) {
      if (items.length >= maxHits) {
        truncated = true
        break
      }
      const serialized = JSON.stringify(c.item)
      const bytes = utf8Bytes(serialized)
      if (usedBytes + bytes > cap) {
        truncated = true
        continue
      }
      items.push(c.item)
      usedBytes += bytes
    }

    return {
      ok: true,
      project,
      task: task || '',
      terms,
      items,
      stale,
      budget: cap,
      usedBytes,
      truncated,
      untrusted: true,
    }
  }

  async save({ project, task = '', kind, text, source = '' }) {
    validateId(project, 'project')
    if (task !== '') validateId(task, 'task')
    if (!SAVE_KINDS.has(kind)) {
      throw new Error('kind must be one of: memory, decision, progress')
    }
    if (typeof text !== 'string' || text.trim().length === 0 || utf8Bytes(text) > 4096) {
      throw new Error('text must be 1..4096 UTF-8 bytes')
    }
    if (utf8Bytes(source) > 128) {
      throw new Error('source must be at most 128 UTF-8 bytes')
    }
    if (containsSensitiveMaterial(text) || containsSensitiveMaterial(source)) {
      throw new Error('sensitive_input: omit secrets or tokens from saved context')
    }

    return this.store.update(state => {
      const projectRecords = state.journal.filter(r => r.project === project)
      if (projectRecords.length >= MAX_JOURNAL_RECORDS) {
        throw new Error('journal_full: review or prune old records')
      }
      const id = state.nextId++
      const now = isoNow()
      const record = {
        id,
        project,
        task,
        kind,
        text: text.trim(),
        source: String(source || '').trim(),
        revision: 1,
        createdAt: now,
        updatedAt: now,
      }
      state.journal.push(record)
      return {
        state,
        value: { ok: true, id, revision: 1, project, task, kind },
      }
    })
  }

  async checkpoint({ project, task, expected, phase, text, nextStep = '', source = '' }) {
    validateId(project, 'project')
    validateId(task, 'task')
    if (!Number.isSafeInteger(expected) || expected < 0) {
      throw new Error('expected must be current checkpoint head id or 0')
    }
    if (!PHASES.has(phase)) {
      throw new Error('phase must be one of: plan, working, blocked, review, done')
    }
    if (typeof text !== 'string' || text.trim().length === 0 || utf8Bytes(text) > 1024) {
      throw new Error('text must be 1..1024 UTF-8 bytes')
    }
    if (utf8Bytes(nextStep) > 512) {
      throw new Error('next_step must be at most 512 UTF-8 bytes')
    }
    if (utf8Bytes(source) > 128) {
      throw new Error('source must be at most 128 UTF-8 bytes')
    }
    if (containsSensitiveMaterial(text) || containsSensitiveMaterial(nextStep) || containsSensitiveMaterial(source)) {
      throw new Error('sensitive_input: omit secrets or tokens from checkpoints')
    }

    return this.store.update(state => {
      const key = checkpointKey(project, task)
      const prev = state.checkpoints[key]
      const currentHead = prev ? prev.id : 0
      if (currentHead !== expected) {
        throw new Error(`conflict: expected head ${expected}, actual head is ${currentHead}`)
      }
      const id = state.nextId++
      const now = isoNow()
      const record = {
        id,
        project,
        task,
        phase,
        text: text.trim(),
        nextStep: String(nextStep || '').trim(),
        source: String(source || '').trim(),
        revision: 1,
        updatedAt: now,
      }
      state.checkpoints[key] = record
      return {
        state,
        value: { ok: true, id, revision: 1, project, task, phase },
      }
    })
  }

  async resume({ project, task }) {
    validateId(project, 'project')
    validateId(task, 'task')
    const state = await this.store.read()
    const key = checkpointKey(project, task)
    const cp = state.checkpoints[key] || null
    return {
      ok: true,
      project,
      task,
      checkpoint: cp,
      untrusted: true,
    }
  }

  async inspect({ project, task }) {
    validateId(project, 'project')
    if (task !== undefined && task !== '') validateId(task, 'task')
    const state = await this.store.read()
    const items = state.journal
      .filter(r => r.project === project && (task === undefined ? true : r.task === task))
      .slice(-25)
    const checkpoints = Object.values(state.checkpoints).filter(
      cp => cp.project === project && (task === undefined ? true : cp.task === task),
    )
    return {
      ok: true,
      project,
      items,
      checkpoints,
    }
  }
}
