/**
 * Session mode state, history, and quantified fact ledger (inspired by Hermes+++ xurcroh_state).
 */

import { containsSensitiveMaterial, isoNow, utf8Bytes } from './storage.js'
import { classifyPrompt, DEFAULT_MOA_PANEL, DEFAULT_SWE_ROLES, modeGuidance, OVERRIDES } from './router.js'

const KEY_RE = /^[A-Za-z][A-Za-z0-9_.:-]{0,63}$/
const MAX_EVENTS = 250
const MAX_FACTS_PER_SESSION = 128

export function createInitialModeState() {
  return {
    version: 1,
    nextFactId: 1,
    sessions: {},
    events: [],
    facts: [],
  }
}

export class ModeEngine {
  constructor(store, { defaultMode = 'moa', minPanelChars = 40 } = {}) {
    this.store = store
    this.defaultMode = defaultMode
    this.minPanelChars = minPanelChars
  }

  async getSession(sessionKey) {
    const state = await this.store.read()
    const row = state.sessions[sessionKey]
    if (!row) {
      return {
        sessionKey,
        overrideMode: 'auto',
        lastAuto: this.defaultMode,
        lastMode: this.defaultMode,
        updatedAt: '',
      }
    }
    return { sessionKey, ...row }
  }

  async setOverride(sessionKey, mode) {
    const clean = String(mode ?? '').trim().toLowerCase()
    if (!OVERRIDES.includes(clean)) {
      throw new Error(`mode must be one of: ${OVERRIDES.join(', ')}`)
    }
    return this.store.update(state => {
      const prev = state.sessions[sessionKey] || {
        overrideMode: 'auto',
        lastAuto: this.defaultMode,
        lastMode: this.defaultMode,
        updatedAt: '',
      }
      const next = {
        ...prev,
        overrideMode: clean,
        lastMode: clean === 'auto' ? (prev.lastAuto || this.defaultMode) : clean,
        updatedAt: isoNow(),
      }
      state.sessions[sessionKey] = next
      state.events.push({
        sessionKey,
        mode: next.lastMode,
        reason: `operator_override:${clean}`,
        explicit: true,
        at: next.updatedAt,
      })
      if (state.events.length > MAX_EVENTS) state.events = state.events.slice(-MAX_EVENTS)
      return { state, value: { sessionKey, ...next } }
    })
  }

  async classify(sessionKey, text, { record = true } = {}) {
    const current = await this.getSession(sessionKey)
    const result = classifyPrompt(text, {
      previous: current.lastMode,
      override: current.overrideMode,
      minChars: this.minPanelChars,
    })
    if (record) {
      await this.store.update(state => {
        const prev = state.sessions[sessionKey] || {
          overrideMode: 'auto',
          lastAuto: this.defaultMode,
          lastMode: this.defaultMode,
          updatedAt: '',
        }
        const now = isoNow()
        state.sessions[sessionKey] = {
          overrideMode: prev.overrideMode,
          lastAuto: result.explicit ? prev.lastAuto : result.mode,
          lastMode: result.mode,
          updatedAt: now,
        }
        state.events.push({
          sessionKey,
          mode: result.mode,
          reason: result.reason,
          explicit: result.explicit,
          at: now,
        })
        if (state.events.length > MAX_EVENTS) state.events = state.events.slice(-MAX_EVENTS)
        return { state, value: true }
      })
    }
    return {
      ...result,
      overrideMode: current.overrideMode,
      guidance: modeGuidance(result.mode),
    }
  }

  async status(sessionKey) {
    const session = await this.getSession(sessionKey)
    const state = await this.store.read()
    const recent = state.events.filter(e => e.sessionKey === sessionKey).slice(-8)
    const factCount = state.facts.filter(f => f.sessionKey === sessionKey).length
    return {
      ok: true,
      session,
      guidance: modeGuidance(session.lastMode),
      factCount,
      recentEvents: recent,
    }
  }

  roles() {
    return {
      ok: true,
      sweRoles: DEFAULT_SWE_ROLES,
      moaPanel: DEFAULT_MOA_PANEL,
    }
  }

  async history(sessionKey, limit = 15) {
    const state = await this.store.read()
    const cap = Math.max(1, Math.min(50, Math.trunc(Number(limit) || 15)))
    const items = (sessionKey
      ? state.events.filter(e => e.sessionKey === sessionKey)
      : state.events).slice(-cap)
    return { ok: true, items }
  }

  async addFact(sessionKey, { key, value, unit = '', source = '', engagement = '' }) {
    if (typeof key !== 'string' || !KEY_RE.test(key)) {
      throw new Error('key must match /^[A-Za-z][A-Za-z0-9_.:-]{0,63}$/')
    }
    const serialized = JSON.stringify(value)
    if (serialized === undefined || utf8Bytes(serialized) > 1024) {
      throw new Error('value must be JSON-serializable and <= 1024 UTF-8 bytes')
    }
    if (containsSensitiveMaterial(serialized) || containsSensitiveMaterial(source)) {
      throw new Error('sensitive_input: omit secrets or tokens from fact ledger')
    }
    return this.store.update(state => {
      const sessionFacts = state.facts.filter(f => f.sessionKey === sessionKey)
      if (sessionFacts.length >= MAX_FACTS_PER_SESSION) {
        throw new Error('fact_ledger_full: clear or prune facts before adding more')
      }
      const id = state.nextFactId++
      const rec = {
        id,
        sessionKey,
        engagement: String(engagement || '').slice(0, 64),
        key,
        value,
        unit: String(unit || '').slice(0, 32),
        source: String(source || '').slice(0, 128),
        createdAt: isoNow(),
      }
      state.facts.push(rec)
      return { state, value: { ok: true, fact: rec } }
    })
  }

  async listFacts(sessionKey, { engagement, keyPrefix, limit = 30 } = {}) {
    const state = await this.store.read()
    const cap = Math.max(1, Math.min(100, Math.trunc(Number(limit) || 30)))
    let items = state.facts.filter(f => f.sessionKey === sessionKey)
    if (engagement) items = items.filter(f => f.engagement === engagement)
    if (keyPrefix) items = items.filter(f => f.key.startsWith(keyPrefix))
    return {
      ok: true,
      total: items.length,
      items: items.slice(-cap),
    }
  }

  async summaryFacts(sessionKey, { engagement } = {}) {
    const { items } = await this.listFacts(sessionKey, { engagement, limit: 100 })
    const latestByKey = {}
    for (const item of items) {
      latestByKey[item.key] = {
        value: item.value,
        unit: item.unit,
        source: item.source,
        createdAt: item.createdAt,
      }
    }
    return {
      ok: true,
      sessionKey,
      count: items.length,
      distinctKeys: Object.keys(latestByKey).length,
      latestByKey,
    }
  }

  async clearFacts(sessionKey, { engagement } = {}) {
    return this.store.update(state => {
      const before = state.facts.length
      state.facts = state.facts.filter(f => {
        if (f.sessionKey !== sessionKey) return true
        if (engagement && f.engagement !== engagement) return true
        return false
      })
      return { state, value: { ok: true, removed: before - state.facts.length } }
    })
  }
}
