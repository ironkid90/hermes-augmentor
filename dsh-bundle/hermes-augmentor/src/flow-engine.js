/**
 * Human-gated DAG Flow Controller inspired by Hermes Augmentor's project-flow 1.0.0.
 * - Model calls plan/draft/status/submit_output (proposals only).
 * - Human operator controls review, approve <DIGEST>, advance, inspect <KEY>,
 *   accept <KEY> <TOKEN>, pause, resume, retry <KEY> <REASON>, cancel <DIGEST>, new <DIGEST>
 *   exclusively through the `/pflow` slash command.
 */

import { createHash, randomBytes } from 'node:crypto'
import { containsSensitiveMaterial, isoNow, utf8Bytes, validateId } from './storage.js'
import { DEFAULT_SWE_ROLES } from './router.js'

const MAX_TASKS = 24
const MAX_WRITES_PER_TASK = 16
const MAX_TOTAL_WRITES = 96
const MAX_AUDIT = 256

export function createInitialFlowState() {
  return {
    version: 1,
    projects: {},
  }
}

function shortDigest(payload) {
  return createHash('sha256').update(JSON.stringify(payload)).digest('hex').slice(0, 12).toUpperCase()
}

function reviewToken(project, runId, key, outputSummary, verification) {
  return createHash('sha256')
    .update(JSON.stringify({ project, runId, key, outputSummary, verification }))
    .digest('hex')
    .slice(0, 10)
    .toUpperCase()
}

function normalizeRelativeWrite(file) {
  if (typeof file !== 'string' || file.trim().length === 0) {
    throw new Error('writes entries must be non-empty relative paths')
  }
  const clean = file.replace(/\\/g, '/').trim()
  if (clean.startsWith('/') || /^[A-Za-z]:/.test(clean) || clean.includes('..') || clean.startsWith('.')) {
    throw new Error(`unsafe write path: "${file}"`)
  }
  return clean
}

function validateTaskGraph(tasks, validRoutes) {
  if (!Array.isArray(tasks) || tasks.length < 1 || tasks.length > MAX_TASKS) {
    throw new Error(`tasks must contain 1..${MAX_TASKS} entries`)
  }
  const seenKeys = new Set()
  const seenWrites = new Map()
  const normalized = []
  let totalWrites = 0

  for (const t of tasks) {
    if (!t || typeof t !== 'object') throw new Error('each task must be an object')
    const key = validateId(t.key, 'task.key')
    if (seenKeys.has(key)) throw new Error(`duplicate task key: "${key}"`)

    const goal = String(t.goal ?? '').trim()
    if (!goal || utf8Bytes(goal) > 1024) throw new Error(`task "${key}" goal must be 1..1024 bytes`)
    if (containsSensitiveMaterial(goal)) throw new Error(`sensitive_input in task "${key}" goal`)

    const check = String(t.check ?? '').trim()
    if (!check || utf8Bytes(check) > 512) throw new Error(`task "${key}" check must be 1..512 bytes`)

    const route = String(t.route ?? 'worker-a').trim()
    if (!validRoutes.has(route)) {
      throw new Error(`task "${key}" references unknown route "${route}" (valid: ${[...validRoutes].join(', ')})`)
    }

    const needs = Array.isArray(t.needs) ? t.needs : []
    const cleanNeeds = []
    for (const dep of needs) {
      const depKey = validateId(dep, `task "${key}" dependency`)
      if (!seenKeys.has(depKey)) {
        throw new Error(`task "${key}" depends on "${depKey}" which must appear earlier in topological order`)
      }
      if (!cleanNeeds.includes(depKey)) cleanNeeds.push(depKey)
    }

    const writes = Array.isArray(t.writes) ? t.writes : []
    if (writes.length > MAX_WRITES_PER_TASK) {
      throw new Error(`task "${key}" exceeds ${MAX_WRITES_PER_TASK} declared write paths`)
    }
    const cleanWrites = []
    for (const w of writes) {
      const rel = normalizeRelativeWrite(w)
      if (seenWrites.has(rel)) {
        throw new Error(`write path "${rel}" claimed by both "${seenWrites.get(rel)}" and "${key}" (disjoint write sets required)`)
      }
      seenWrites.set(rel, key)
      cleanWrites.push(rel)
      totalWrites += 1
    }

    seenKeys.add(key)
    normalized.push({
      key,
      goal,
      needs: cleanNeeds,
      writes: cleanWrites,
      check,
      route,
      status: 'draft',
      attempts: 0,
      maxAttempts: 2,
      outputSummary: '',
      verification: '',
      artifacts: [],
      reviewToken: '',
      lastNote: '',
      updatedAt: isoNow(),
    })
  }

  if (totalWrites > MAX_TOTAL_WRITES) {
    throw new Error(`total writes (${totalWrites}) exceeds limit (${MAX_TOTAL_WRITES})`)
  }

  // Verify single final sink: every earlier task is depended upon directly or transitively by the last task
  const referenced = new Set()
  for (const t of normalized) {
    for (const dep of t.needs) referenced.add(dep)
  }
  const sinks = normalized.filter(t => !referenced.has(t.key))
  if (sinks.length !== 1) {
    throw new Error(`task graph must have exactly one final QA/integration sink task (found ${sinks.length}: ${sinks.map(s => s.key).join(', ')})`)
  }

  return normalized
}

function appendAudit(proj, actor, action, detail) {
  proj.audit.push({ at: isoNow(), actor, action, detail })
  if (proj.audit.length > MAX_AUDIT) {
    proj.audit = proj.audit.slice(-MAX_AUDIT)
  }
}

export class FlowEngine {
  constructor(store, { maxParallelJobs = 2 } = {}) {
    this.store = store
    this.maxParallelJobs = Math.max(1, Math.min(4, Number(maxParallelJobs) || 2))
    this.validRoutes = new Set(DEFAULT_SWE_ROLES.map(r => r.route))
  }

  _ensureProject(state, project) {
    validateId(project, 'project')
    if (!state.projects[project]) {
      state.projects[project] = {
        project,
        revision: 0,
        phase: 'empty',
        runId: '',
        digest: '',
        goal: '',
        paused: false,
        parallel: this.maxParallelJobs,
        tasks: [],
        audit: [],
        archive: [],
        updatedAt: isoNow(),
      }
    }
    return state.projects[project]
  }

  async plan({ project }) {
    validateId(project, 'project')
    const state = await this.store.read()
    const proj = state.projects[project]
    if (!proj || proj.phase === 'empty') {
      return {
        ok: true,
        project,
        revision: proj ? proj.revision : 0,
        phase: 'empty',
        parallel: this.maxParallelJobs,
        validRoutes: DEFAULT_SWE_ROLES.map(r => ({ route: r.route, title: r.title, tool: r.tool, model: r.model })),
        tasks: [],
      }
    }
    return {
      ok: true,
      project,
      revision: proj.revision,
      phase: proj.phase,
      paused: proj.paused,
      runId: proj.runId,
      digest: proj.digest,
      goal: proj.goal,
      parallel: proj.parallel,
      tasks: proj.tasks.map(t => ({
        key: t.key,
        goal: t.goal,
        needs: t.needs,
        writes: t.writes,
        check: t.check,
        route: t.route,
        status: t.status,
        attempts: t.attempts,
      })),
    }
  }

  async draft({ project, revision, goal, tasks }) {
    validateId(project, 'project')
    if (!Number.isSafeInteger(revision) || revision < 0) {
      throw new Error('revision must be a non-negative integer matching current plan revision')
    }
    const cleanGoal = String(goal ?? '').trim()
    if (!cleanGoal || utf8Bytes(cleanGoal) > 1024) {
      throw new Error('goal must be 1..1024 UTF-8 bytes')
    }
    if (containsSensitiveMaterial(cleanGoal)) {
      throw new Error('sensitive_input in goal')
    }
    const cleanTasks = validateTaskGraph(tasks, this.validRoutes)

    return this.store.update(state => {
      const proj = this._ensureProject(state, project)
      if (proj.revision !== revision) {
        throw new Error(`revision conflict: expected ${revision}, current is ${proj.revision}`)
      }
      if (proj.phase === 'running' || proj.phase === 'approved') {
        throw new Error(`cannot overwrite an active plan (phase="${proj.phase}"); operator must cancel or finish first`)
      }
      const nextRev = proj.revision + 1
      const runId = `run-${randomBytes(4).toString('hex')}`
      const digest = shortDigest({
        project,
        revision: nextRev,
        runId,
        goal: cleanGoal,
        tasks: cleanTasks.map(t => ({ key: t.key, goal: t.goal, needs: t.needs, writes: t.writes, check: t.check, route: t.route })),
      })

      proj.revision = nextRev
      proj.phase = 'draft'
      proj.runId = runId
      proj.digest = digest
      proj.goal = cleanGoal
      proj.paused = false
      proj.tasks = cleanTasks
      proj.updatedAt = isoNow()
      appendAudit(proj, 'model', 'draft', `rev=${nextRev} tasks=${cleanTasks.length} digest=${digest}`)

      return {
        state,
        value: {
          ok: true,
          project,
          revision: nextRev,
          phase: 'draft',
          digest,
          taskCount: cleanTasks.length,
          nextOperatorStep: `Operator must inspect via /pflow ${project} review and approve via /pflow ${project} approve ${digest}`,
        },
      }
    })
  }

  async status({ project }) {
    validateId(project, 'project')
    const state = await this.store.read()
    const proj = state.projects[project]
    if (!proj) {
      return { ok: true, project, phase: 'empty', accepted: 0, total: 0, tasks: [] }
    }
    const accepted = proj.tasks.filter(t => t.status === 'accepted').length
    const readyToAdvance = proj.tasks
      .filter(t => t.status === 'parked' && t.needs.every(dep => proj.tasks.find(x => x.key === dep)?.status === 'accepted'))
      .map(t => t.key)
    return {
      ok: true,
      project,
      revision: proj.revision,
      phase: proj.phase,
      paused: proj.paused,
      digest: proj.digest,
      goal: proj.goal,
      parallel: proj.parallel,
      accepted,
      total: proj.tasks.length,
      readyToAdvance,
      tasks: proj.tasks.map(t => ({
        key: t.key,
        route: t.route,
        status: t.status,
        attempts: t.attempts,
        maxAttempts: t.maxAttempts,
        needs: t.needs,
        writes: t.writes,
        hasOutput: Boolean(t.outputSummary),
      })),
    }
  }

  async submitOutput({ project, key, status = 'done', outputSummary, verification, artifacts = [] }) {
    validateId(project, 'project')
    validateId(key, 'key')
    if (status !== 'done' && status !== 'blocked') {
      throw new Error('submit_output status must be "done" or "blocked"')
    }
    const cleanSummary = String(outputSummary ?? '').trim()
    const cleanVerification = String(verification ?? '').trim()
    if (!cleanSummary || utf8Bytes(cleanSummary) > 2048) {
      throw new Error('output_summary must be 1..2048 UTF-8 bytes')
    }
    if (status === 'done' && (!cleanVerification || utf8Bytes(cleanVerification) > 512)) {
      throw new Error('verification evidence (1..512 UTF-8 bytes) is required when submitting done output')
    }
    if (containsSensitiveMaterial(cleanSummary) || containsSensitiveMaterial(cleanVerification)) {
      throw new Error('sensitive_input in output_summary or verification')
    }

    return this.store.update(state => {
      const proj = state.projects[project]
      if (!proj || proj.phase !== 'running') {
        throw new Error(`project "${project}" is not running`)
      }
      const task = proj.tasks.find(t => t.key === key)
      if (!task) throw new Error(`unknown task "${key}"`)
      if (task.status !== 'released') {
        throw new Error(`task "${key}" is "${task.status}", expected "released" before submitting output`)
      }
      task.status = status === 'done' ? 'awaiting_review' : 'blocked'
      task.outputSummary = cleanSummary
      task.verification = cleanVerification
      task.artifacts = Array.isArray(artifacts) ? artifacts.slice(0, 16).map(a => String(a)) : []
      task.reviewToken = status === 'done'
        ? reviewToken(project, proj.runId, key, cleanSummary, cleanVerification)
        : ''
      task.updatedAt = isoNow()
      proj.updatedAt = isoNow()
      appendAudit(proj, 'model', `submit_${status}`, `key=${key} attempt=${task.attempts}`)
      return {
        state,
        value: {
          ok: true,
          project,
          key,
          status: task.status,
          nextOperatorStep: status === 'done'
            ? `Operator must run /pflow ${project} inspect ${key} and verify independently before accepting.`
            : `Task blocked; operator can inspect and run /pflow ${project} retry ${key} <reason>.`,
        },
      }
    })
  }

  // ---- Human-only operator transitions (invoked exclusively by /pflow slash command) ----

  async operatorReview(project) {
    validateId(project, 'project')
    const state = await this.store.read()
    const proj = state.projects[project]
    if (!proj || proj.phase === 'empty') {
      return `No plan exists for project "${project}". Ask the assistant to draft one with augmentor_flow.`
    }
    const lines = [
      `Project Flow Review · ${proj.project} (rev ${proj.revision}, phase: ${proj.phase}${proj.paused ? ', PAUSED' : ''})`,
      `Goal: ${proj.goal}`,
      `Digest: ${proj.digest} | Parallel slots: ${proj.parallel}`,
      '',
      'Tasks:',
    ]
    for (const t of proj.tasks) {
      const deps = t.needs.length ? t.needs.join(', ') : 'none'
      const writes = t.writes.length ? t.writes.join(', ') : 'none'
      lines.push(`- [${t.status}] ${t.key} (${t.route}) | needs: ${deps} | writes: ${writes}`)
      lines.push(`  goal: ${t.goal}`)
      lines.push(`  check: ${t.check}`)
    }
    if (proj.phase === 'draft') {
      lines.push('', `To approve and park tasks: /pflow ${proj.project} approve ${proj.digest}`)
    }
    return lines.join('\n')
  }

  async operatorApprove(project, digest) {
    validateId(project, 'project')
    const cleanDigest = String(digest ?? '').trim().toUpperCase()
    return this.store.update(state => {
      const proj = state.projects[project]
      if (!proj || proj.phase !== 'draft') {
        throw new Error(`project "${project}" has no draft awaiting approval`)
      }
      if (proj.digest !== cleanDigest) {
        throw new Error(`digest mismatch: expected ${proj.digest}, got ${cleanDigest || '(empty)'}`)
      }
      proj.phase = 'approved'
      for (const t of proj.tasks) {
        t.status = 'parked'
        t.updatedAt = isoNow()
      }
      proj.updatedAt = isoNow()
      appendAudit(proj, 'operator', 'approve', `digest=${cleanDigest}`)
      return {
        state,
        value: `Approved "${project}" (digest ${proj.digest}). Parked ${proj.tasks.length} task(s). Run /pflow ${project} advance to release the first eligible wave.`,
      }
    })
  }

  async operatorAdvance(project) {
    validateId(project, 'project')
    return this.store.update(state => {
      const proj = state.projects[project]
      if (!proj || (proj.phase !== 'approved' && proj.phase !== 'running')) {
        throw new Error(`project "${project}" must be approved or running before advance (current: ${proj?.phase || 'empty'})`)
      }
      if (proj.paused) {
        throw new Error(`project "${project}" is paused; run /pflow ${project} resume first`)
      }
      const activeCount = proj.tasks.filter(t => t.status === 'released').length
      const slotsLeft = Math.max(0, proj.parallel - activeCount)
      if (slotsLeft === 0) {
        return {
          state,
          value: `No free parallel slots (${activeCount}/${proj.parallel} active). Wait for current tasks to finish and be accepted.`,
        }
      }
      const eligible = proj.tasks.filter(
        t => t.status === 'parked' && t.needs.every(dep => proj.tasks.find(x => x.key === dep)?.status === 'accepted'),
      )
      if (eligible.length === 0) {
        const pendingReview = proj.tasks.filter(t => t.status === 'awaiting_review').map(t => t.key)
        const note = pendingReview.length
          ? ` Pending operator review: ${pendingReview.join(', ')}.`
          : ''
        return { state, value: `No parked tasks are currently eligible to release.${note}` }
      }
      const released = eligible.slice(0, slotsLeft)
      proj.phase = 'running'
      for (const t of released) {
        t.status = 'released'
        t.attempts += 1
        t.updatedAt = isoNow()
      }
      proj.updatedAt = isoNow()
      appendAudit(proj, 'operator', 'advance', `released=${released.map(t => t.key).join(',')}`)
      const summary = released.map(t => `${t.key} (route=${t.route}, attempt ${t.attempts}/${t.maxAttempts})`).join(', ')
      return {
        state,
        value: `Released wave for "${project}": ${summary}. You can now ask the assistant to execute these released task(s).`,
      }
    })
  }

  async operatorBrief(project) {
    validateId(project, 'project')
    const st = await this.status({ project })
    if (st.phase === 'empty') return `Project "${project}" has no active flow.`
    const lines = [
      `Flow Brief · ${project} | phase=${st.phase}${st.paused ? ' (PAUSED)' : ''} | accepted=${st.accepted}/${st.total} | digest=${st.digest}`,
      ...st.tasks.map(t => `- ${t.key}: ${t.status} (route=${t.route}, attempts=${t.attempts}/${t.maxAttempts})`),
    ]
    if (st.readyToAdvance.length > 0 && !st.paused) {
      lines.push(`Eligible to advance: ${st.readyToAdvance.join(', ')}`)
    }
    return lines.join('\n')
  }

  async operatorInspect(project, key) {
    validateId(project, 'project')
    validateId(key, 'key')
    const state = await this.store.read()
    const proj = state.projects[project]
    if (!proj) throw new Error(`unknown project "${project}"`)
    const task = proj.tasks.find(t => t.key === key)
    if (!task) throw new Error(`unknown task "${key}"`)
    const lines = [
      `Inspect · ${project}/${task.key} (status: ${task.status}, route: ${task.route}, attempts: ${task.attempts}/${task.maxAttempts})`,
      `Goal: ${task.goal}`,
      `Declared writes: ${task.writes.join(', ') || 'none'}`,
      `Expected check: ${task.check}`,
      `Output summary (untrusted): ${task.outputSummary || '(none submitted)'}`,
      `Verification evidence (untrusted): ${task.verification || '(none submitted)'}`,
      `Artifacts: ${task.artifacts.join(', ') || 'none'}`,
    ]
    if (task.status === 'awaiting_review' && task.reviewToken) {
      lines.push('', `Review token: ${task.reviewToken}`, `After independent verification, accept with: /pflow ${project} accept ${task.key} ${task.reviewToken}`)
    }
    return lines.join('\n')
  }

  async operatorAccept(project, key, token) {
    validateId(project, 'project')
    validateId(key, 'key')
    const cleanToken = String(token ?? '').trim().toUpperCase()
    return this.store.update(state => {
      const proj = state.projects[project]
      if (!proj) throw new Error(`unknown project "${project}"`)
      const task = proj.tasks.find(t => t.key === key)
      if (!task) throw new Error(`unknown task "${key}"`)
      if (task.status !== 'awaiting_review') {
        throw new Error(`task "${key}" is "${task.status}", not awaiting_review`)
      }
      if (!task.reviewToken || task.reviewToken !== cleanToken) {
        throw new Error(`invalid review token for "${key}"; run /pflow ${project} inspect ${key} to read the current token`)
      }
      task.status = 'accepted'
      task.updatedAt = isoNow()
      const allAccepted = proj.tasks.every(t => t.status === 'accepted')
      if (allAccepted) {
        proj.phase = 'completed'
      }
      proj.updatedAt = isoNow()
      appendAudit(proj, 'operator', 'accept', `key=${key} token=${cleanToken}`)
      return {
        state,
        value: allAccepted
          ? `Accepted "${key}". All ${proj.tasks.length} task(s) in "${project}" are accepted (phase: completed). No automatic merge/publish was performed.`
          : `Accepted "${key}". Run /pflow ${project} advance to release the next eligible wave.`,
      }
    })
  }

  async operatorPause(project, paused) {
    validateId(project, 'project')
    return this.store.update(state => {
      const proj = state.projects[project]
      if (!proj || proj.phase === 'empty') throw new Error(`no active flow for "${project}"`)
      proj.paused = Boolean(paused)
      proj.updatedAt = isoNow()
      appendAudit(proj, 'operator', paused ? 'pause' : 'resume', '')
      return {
        state,
        value: paused
          ? `Paused "${project}". New wave admissions are frozen.`
          : `Resumed "${project}". Run /pflow ${project} advance when ready to release a wave.`,
      }
    })
  }

  async operatorRetry(project, key, reason) {
    validateId(project, 'project')
    validateId(key, 'key')
    const cleanReason = String(reason ?? '').trim()
    if (!cleanReason) throw new Error('retry requires a correction reason')
    return this.store.update(state => {
      const proj = state.projects[project]
      if (!proj) throw new Error(`unknown project "${project}"`)
      if (proj.phase !== 'running') {
        throw new Error(`project "${project}" is "${proj.phase}"; retry is only allowed while running`)
      }
      if (proj.paused) {
        throw new Error(`project "${project}" is paused; run /pflow ${project} resume before retrying`)
      }
      const task = proj.tasks.find(t => t.key === key)
      if (!task) throw new Error(`unknown task "${key}"`)
      if (task.status !== 'blocked') {
        throw new Error(`only blocked tasks may be retried (current status: "${task.status}")`)
      }
      if (task.attempts >= task.maxAttempts) {
        throw new Error(`task "${key}" exhausted its attempt budget (${task.attempts}/${task.maxAttempts})`)
      }
      task.status = 'released'
      task.attempts += 1
      task.lastNote = cleanReason
      task.outputSummary = ''
      task.verification = ''
      task.reviewToken = ''
      task.updatedAt = isoNow()
      proj.updatedAt = isoNow()
      appendAudit(proj, 'operator', 'retry', `key=${key} attempt=${task.attempts} reason=${cleanReason.slice(0, 120)}`)
      return {
        state,
        value: `Re-released "${key}" (attempt ${task.attempts}/${task.maxAttempts}) with correction: ${cleanReason}`,
      }
    })
  }

  async operatorCancel(project, digest) {
    validateId(project, 'project')
    const cleanDigest = String(digest ?? '').trim().toUpperCase()
    return this.store.update(state => {
      const proj = state.projects[project]
      if (!proj || proj.phase === 'empty') throw new Error(`no plan to cancel for "${project}"`)
      if (proj.digest !== cleanDigest) {
        throw new Error(`digest mismatch: expected ${proj.digest}, got ${cleanDigest || '(empty)'}`)
      }
      proj.phase = 'cancelled'
      proj.paused = true
      for (const t of proj.tasks) {
        if (t.status === 'released' || t.status === 'parked') {
          t.status = 'blocked'
        }
      }
      proj.updatedAt = isoNow()
      appendAudit(proj, 'operator', 'cancel', `digest=${cleanDigest}`)
      return {
        state,
        value: `Cancelled "${project}" (digest ${cleanDigest}). Open tasks marked blocked for audit. Run /pflow ${project} new ${cleanDigest} after saving outputs to archive and reset.`,
      }
    })
  }

  async operatorNew(project, digest) {
    validateId(project, 'project')
    const cleanDigest = String(digest ?? '').trim().toUpperCase()
    return this.store.update(state => {
      const proj = state.projects[project]
      if (!proj || (proj.phase !== 'completed' && proj.phase !== 'cancelled')) {
        throw new Error(`new requires a terminal flow (completed or cancelled); current phase is "${proj?.phase || 'empty'}"`)
      }
      if (proj.digest !== cleanDigest) {
        throw new Error(`digest mismatch: expected ${proj.digest}, got ${cleanDigest || '(empty)'}`)
      }
      proj.archive.push({
        revision: proj.revision,
        runId: proj.runId,
        digest: proj.digest,
        phase: proj.phase,
        goal: proj.goal,
        archivedAt: isoNow(),
      })
      if (proj.archive.length > 32) proj.archive = proj.archive.slice(-32)
      proj.phase = 'empty'
      proj.runId = ''
      proj.digest = ''
      proj.goal = ''
      proj.paused = false
      proj.tasks = []
      proj.updatedAt = isoNow()
      appendAudit(proj, 'operator', 'archive_new', `digest=${cleanDigest}`)
      return {
        state,
        value: `Archived run ${cleanDigest} for "${project}". Project is reset to empty at revision ${proj.revision}.`,
      }
    })
  }

  async operatorAudit(project) {
    validateId(project, 'project')
    const state = await this.store.read()
    const proj = state.projects[project]
    if (!proj || proj.audit.length === 0) return `No audit events recorded for "${project}".`
    return proj.audit
      .slice(-20)
      .map(e => `${e.at} [${e.actor}] ${e.action} ${e.detail}`.trim())
      .join('\n')
  }
}
