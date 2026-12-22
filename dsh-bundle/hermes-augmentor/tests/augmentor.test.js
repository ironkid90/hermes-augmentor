import assert from 'node:assert/strict'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'

import { apply } from '../index.js'
import { JsonStore } from '../src/storage.js'
import { ContextEngine, createInitialContextState } from '../src/context-engine.js'
import { FlowEngine, createInitialFlowState } from '../src/flow-engine.js'
import { ModeEngine, createInitialModeState } from '../src/mode-engine.js'

test('ContextEngine: configure, index, search, staleness, save, checkpoint CAS, sensitive filter', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'ha-ctx-'))
  try {
    const projectRoot = join(dir, 'repo')
    await writeFile(join(dir, 'placeholder.txt'), 'x', 'utf8')
    const { mkdir } = await import('node:fs/promises')
    await mkdir(projectRoot, { recursive: true })
    await writeFile(join(projectRoot, 'pricing.js'), 'export function cents(d) { return Math.round(d * 100) }\n', 'utf8')
    await writeFile(join(projectRoot, 'secret.txt'), 'token = Bearer abcdefghijklmnopqrstuvwxyz123456\n', 'utf8')

    const engine = new ContextEngine(new JsonStore(join(dir, 'context.json'), createInitialContextState))
    const cfg = await engine.configure({ project: 'shop', root: projectRoot, allowlist: ['pricing.js', 'secret.txt'] })
    assert.equal(cfg.ok, true)

    const idx = await engine.index({ project: 'shop' })
    assert.equal(idx.indexed, 1)
    assert.equal(idx.skipped.length, 1)
    assert.equal(idx.skipped[0].reason, 'sensitive_content_filtered')

    await engine.save({ project: 'shop', kind: 'decision', text: 'Use integer cents for pricing', source: 'ADR:1' })
    const res = await engine.search({ project: 'shop', query: 'integer cents' })
    assert.equal(res.untrusted, true)
    assert.ok(res.items.length >= 2)
    assert.equal(res.stale, 0)

    // Modify file -> stale detection triggers
    await writeFile(join(projectRoot, 'pricing.js'), 'export function cents(d) { return Math.ceil(d * 100) }\n', 'utf8')
    const res2 = await engine.search({ project: 'shop', query: 'cents' })
    assert.equal(res2.stale, 1)

    // Checkpoint CAS
    const cp1 = await engine.checkpoint({
      project: 'shop',
      task: 'price',
      expected: 0,
      phase: 'working',
      text: 'Implemented cents converter',
      nextStep: 'Run unit tests',
      source: 'test:price',
    })
    assert.equal(cp1.ok, true)
    await assert.rejects(
      () => engine.checkpoint({ project: 'shop', task: 'price', expected: 0, phase: 'done', text: 'stale' }),
      /conflict/,
    )
    const resumed = await engine.resume({ project: 'shop', task: 'price' })
    assert.equal(resumed.checkpoint.id, cp1.id)
    assert.equal(resumed.checkpoint.phase, 'working')

    // Sensitive save rejected
    await assert.rejects(
      () => engine.save({ project: 'shop', kind: 'memory', text: 'key sk-live-1234567890abcdefghij' }),
      /sensitive_input/,
    )
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

test('FlowEngine: draft validation, disjoint writes, single sink, full human-gated lifecycle', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'ha-flow-'))
  try {
    const engine = new FlowEngine(new JsonStore(join(dir, 'flow.json'), createInitialFlowState), { maxParallelJobs: 2 })

    // Overlapping write rejected
    await assert.rejects(
      () => engine.draft({
        project: 'shop',
        revision: 0,
        goal: 'Build shop',
        tasks: [
          { key: 'a', goal: 'A', needs: [], writes: ['src/x.js'], check: 'node -e 1', route: 'worker-a' },
          { key: 'b', goal: 'B', needs: ['a'], writes: ['src/x.js'], check: 'node -e 1', route: 'worker-b' },
        ],
      }),
      /disjoint write sets/,
    )

    // Multiple sinks rejected
    await assert.rejects(
      () => engine.draft({
        project: 'shop',
        revision: 0,
        goal: 'Build shop',
        tasks: [
          { key: 'a', goal: 'A', needs: [], writes: ['src/a.js'], check: 'node -e 1', route: 'worker-a' },
          { key: 'b', goal: 'B', needs: [], writes: ['src/b.js'], check: 'node -e 1', route: 'worker-b' },
        ],
      }),
      /exactly one final QA\/integration sink/,
    )

    // Valid 3-node DAG
    const draft = await engine.draft({
      project: 'shop',
      revision: 0,
      goal: 'Build cents and tax with integration test',
      tasks: [
        { key: 'price', goal: 'Implement cents', needs: [], writes: ['src/price.js'], check: 'node --test price', route: 'worker-a' },
        { key: 'tax', goal: 'Implement tax', needs: [], writes: ['src/tax.js'], check: 'node --test tax', route: 'worker-b' },
        { key: 'verify', goal: 'Integration QA', needs: ['price', 'tax'], writes: ['test/all.test.js'], check: 'node --test', route: 'senior-reviewer' },
      ],
    })
    assert.equal(draft.revision, 1)

    // Wrong digest rejected
    await assert.rejects(() => engine.operatorApprove('shop', 'BAD000000000'), /digest mismatch/)

    // Approve & advance wave 1 (2 parallel slots -> price & tax)
    const approvedMsg = await engine.operatorApprove('shop', draft.digest)
    assert.match(approvedMsg, /Parked 3 task/)
    const adv1 = await engine.operatorAdvance('shop')
    assert.match(adv1, /price.*tax/)

    // Submit price output and inspect/accept
    await engine.submitOutput({
      project: 'shop',
      key: 'price',
      status: 'done',
      outputSummary: 'Added cents converter',
      verification: 'node --test price: 4/4 passed',
      artifacts: ['src/price.js'],
    })
    const inspectPrice = await engine.operatorInspect('shop', 'price')
    const tokenMatch = inspectPrice.match(/Review token: ([A-F0-9]+)/)
    assert.ok(tokenMatch)
    await assert.rejects(() => engine.operatorAccept('shop', 'price', 'WRONG'), /invalid review token/)
    await engine.operatorAccept('shop', 'price', tokenMatch[1])

    // Submit tax as blocked, then retry, then done & accept
    await engine.submitOutput({
      project: 'shop',
      key: 'tax',
      status: 'blocked',
      outputSummary: 'Rounding question',
      verification: 'blocked before run',
    })
    await engine.operatorRetry('shop', 'tax', 'Round fractional cents up')
    await engine.submitOutput({
      project: 'shop',
      key: 'tax',
      status: 'done',
      outputSummary: 'Added ceil tax',
      verification: 'node --test tax: 3/3 passed',
    })
    const taxToken = (await engine.operatorInspect('shop', 'tax')).match(/Review token: ([A-F0-9]+)/)[1]
    await engine.operatorAccept('shop', 'tax', taxToken)

    // Wave 2 -> verify sink
    const adv2 = await engine.operatorAdvance('shop')
    assert.match(adv2, /verify/)
    await engine.submitOutput({
      project: 'shop',
      key: 'verify',
      status: 'done',
      outputSummary: 'All tests green',
      verification: 'node --test: 10/10 passed',
    })
    const verifyToken = (await engine.operatorInspect('shop', 'verify')).match(/Review token: ([A-F0-9]+)/)[1]
    const doneMsg = await engine.operatorAccept('shop', 'verify', verifyToken)
    assert.match(doneMsg, /completed/)

    const resetMsg = await engine.operatorNew('shop', draft.digest)
    assert.match(resetMsg, /reset to empty/)

    // Retry must be rejected on cancelled or paused flows
    const d2 = await engine.draft({
      project: 'shop',
      revision: 1,
      goal: 'Cancel check',
      tasks: [{ key: 'only', goal: 'Single task', needs: [], writes: ['a.js'], check: 'true', route: 'worker-a' }],
    })
    await engine.operatorApprove('shop', d2.digest)
    await engine.operatorAdvance('shop')
    await engine.operatorCancel('shop', d2.digest)
    await assert.rejects(() => engine.operatorRetry('shop', 'only', 'nope'), /only allowed while running/)
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

test('ModeEngine & Host plugin apply: classification, facts, slash commands, subagent guard', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'ha-mode-'))
  try {
    const tools = new Map()
    const commands = new Map()
    const skillProviders = []
    const sections = []
    const listeners = []

    const sessions = new Map([
      ['sess-1', { header: {} }],
      ['sess-2', { header: { origin: 'subagent', delegationDepth: 1 } }],
    ])
    const fakeCtx = {
      tools: { register: t => { tools.set(t.name, t); return () => tools.delete(t.name) } },
      commands: { register: c => { commands.set(c.name, c); return () => commands.delete(c.name) } },
      skills: { registerProvider: fn => { skillProviders.push(fn()); return () => {} } },
      systemPrompt: { section: s => { sections.push(s); return () => {} } },
      sessions: { get: id => sessions.get(id) },
      on: (ev, fn) => { listeners.push({ ev, fn }); return () => {} },
    }

    apply(fakeCtx, { dataDir: dir })

    assert.deepEqual([...tools.keys()].sort(), ['augmentor_context', 'augmentor_facts', 'augmentor_flow', 'augmentor_mode'])
    assert.deepEqual([...commands.keys()].sort(), ['mode', 'pflow'])
    assert.equal(sections.length, 1)
    assert.equal(skillProviders.length, 1)

    const listedSkills = await skillProviders[0].list()
    assert.equal(listedSkills.length, 4)
    const loadedPlaybook = await skillProviders[0].get(listedSkills[0])
    assert.match(loadedPlaybook.content, /Hermes Augmentor Playbook/)

    const rootExec = { agent: { id: 'sess-1' } }
    const childExec = { agent: { id: 'sess-2' } }

    // Classification
    const cyber = await tools.get('augmentor_mode').execute({ op: 'classify', text: 'Run an OWASP vulnerability assessment on localhost' }, rootExec)
    assert.equal(cyber.mode, 'shannon')

    const swe = await tools.get('augmentor_mode').execute({ op: 'classify', text: 'Use the full SWE team to build a multi-module TypeScript web platform with unit tests and Playwright E2E tests' }, rootExec)
    assert.equal(swe.mode, 'swe')

    const shortSwe = await tools.get('augmentor_mode').execute({ op: 'classify', text: 'use the team' }, rootExec)
    assert.equal(shortSwe.mode, 'swe')

    // Delegated child cannot reclassify or draft top-level flows
    await assert.rejects(() => tools.get('augmentor_mode').execute({ op: 'classify', text: 'hi' }, childExec), /scope_denied/)
    await assert.rejects(() => tools.get('augmentor_flow').execute({ op: 'draft', project: 'x', revision: 0, goal: 'g', tasks: [] }, childExec), /scope_denied/)

    // Facts ledger
    await tools.get('augmentor_facts').execute({ op: 'add', key: 'build.duration', value: 420, unit: 'ms', source: 'npm test' }, rootExec)
    const summary = await tools.get('augmentor_facts').execute({ op: 'summary' }, rootExec)
    assert.equal(summary.count, 1)
    assert.equal(summary.latestByKey['build.duration'].value, 420)

    // /mode slash command
    const modeSet = await commands.get('mode').handler({ agent: rootExec.agent, rawInput: 'swe' })
    assert.equal(modeSet.kind, 'success')
    assert.match(modeSet.text, /effective mode: SWE/)
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})
