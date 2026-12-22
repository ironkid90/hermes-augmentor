/**
 * @local/hermes-augmentor — Host plugin for DeepSeek Harness.
 * Registers:
 *  - Tools: augmentor_context, augmentor_flow, augmentor_mode, augmentor_facts
 *  - Slash commands: /mode, /pflow
 *  - Bundled skills: augmentor-playbook, augmentor-flow, augmentor-modes, augmentor-cua-browser
 *  - System prompt section & root-agent mode classification hook
 */

import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { JsonStore, resolveDataDir } from './src/storage.js'
import { ContextEngine, createInitialContextState } from './src/context-engine.js'
import { FlowEngine, createInitialFlowState } from './src/flow-engine.js'
import { ModeEngine, createInitialModeState } from './src/mode-engine.js'
import { modeGuidance, OVERRIDES } from './src/router.js'

export const name = 'hermes-augmentor'
export const inject = ['tools', 'commands', 'skills', 'systemPrompt', 'sessions']

const SKILLS_DIR = fileURLToPath(new URL('./skills/', import.meta.url))
const PROVIDER_NAME = 'hermes-augmentor'

const SKILL_SPECS = [
  {
    name: 'augmentor-playbook',
    file: 'augmentor-playbook.md',
    description: 'Hermes Augmentor operating playbook for DeepSeek Harness: trust boundaries, multi-agent delegation rules, disjoint write sets, verification standards, and choosing between subagents, DAG flow, and context checkpoints.',
  },
  {
    name: 'augmentor-flow',
    file: 'augmentor-flow.md',
    description: 'Plan, draft, and execute human-gated multi-agent DAG workflows with augmentor_flow and /pflow (review, approve, advance, inspect, accept, pause, retry, cancel).',
  },
  {
    name: 'augmentor-modes',
    file: 'augmentor-modes.md',
    description: 'Operate MoA (Mixture of Agents), SWE Team role routing, and Shannon cybersecurity director modes with augmentor_mode, augmentor_facts, and /mode.',
  },
  {
    name: 'augmentor-cua-browser',
    file: 'augmentor-cua-browser.md',
    description: 'Coordinate Playwright MCP browser automation and native Windows CUA desktop automation safely alongside Augmentor fact ledgers and checkpoints.',
  },
]

const JSON_OBJECT_OUTPUT = {
  schema: {
    type: 'object',
    additionalProperties: true,
  },
  render(_args, value) {
    return [{ type: 'text', text: JSON.stringify(value) }]
  },
}

function isDelegatedAgent(ctx, agent) {
  const session = agent?.id ? ctx.sessions?.get?.(agent.id) : undefined
  const header = session?.header ?? agent?.session?.header
  if (!header) return false
  if (header.origin === 'subagent') return true
  if (typeof header.delegationDepth === 'number' && header.delegationDepth > 0) return true
  return false
}

function sessionKeyOf(execOrInvocation) {
  return String(execOrInvocation?.agent?.id || 'global')
}

function extractUserText(messages) {
  if (!Array.isArray(messages) || messages.length === 0) return ''
  const parts = []
  for (const msg of messages) {
    if (!msg || !Array.isArray(msg.content)) continue
    for (const block of msg.content) {
      if (block && block.type === 'text' && typeof block.text === 'string') {
        parts.push(block.text)
      }
    }
  }
  return parts.join('\n').trim()
}

function parsePflowArgs(rawInput) {
  const trimmed = String(rawInput ?? '').trim()
  if (!trimmed) return { action: 'help' }
  const parts = trimmed.split(/\s+/)
  if (parts.length === 1) {
    if (parts[0].toLowerCase() === 'help') return { action: 'help' }
    return { project: parts[0], action: 'brief', rest: [] }
  }
  return {
    project: parts[0],
    action: parts[1].toLowerCase(),
    rest: parts.slice(2),
  }
}

const PFLOW_USAGE = [
  'Usage: /pflow <project> <action> [args...]',
  'Actions:',
  '  review                     Inspect full draft/plan, routes, writes, checks, and digest',
  '  approve <DIGEST>           Approve draft and park all tasks (no wave released yet)',
  '  advance                    Release next eligible wave up to parallel slot limit',
  '  brief                      Concise status of accepted/released/parked/blocked tasks',
  '  inspect <KEY>              View submitted output, verification evidence, and review token',
  '  accept <KEY> <TOKEN>       Accept verified task output with its exact review token',
  '  pause | resume             Freeze or reopen new wave admissions',
  '  retry <KEY> <REASON...>    Re-release a blocked task with a correction note',
  '  cancel <DIGEST>            Cancel active flow (leaves open tasks blocked for audit)',
  '  new <DIGEST>               Archive a completed/cancelled run and reset project to empty',
  '  audit                      Show recent controller audit log',
].join('\n')

export function apply(ctx, config = {}) {
  const dataDir = resolveDataDir(config?.dataDir)
  const defaultMode = ['moa', 'shannon', 'swe'].includes(config?.defaultMode) ? config.defaultMode : 'moa'
  const minPanelChars = Number.isFinite(Number(config?.minPanelChars)) ? Math.max(10, Number(config.minPanelChars)) : 40
  const maxContextBudgetBytes = Number.isFinite(Number(config?.maxContextBudgetBytes))
    ? Math.max(1024, Math.min(65536, Number(config.maxContextBudgetBytes)))
    : 8192
  const maxParallelJobs = Number.isFinite(Number(config?.maxParallelJobs))
    ? Math.max(1, Math.min(4, Number(config.maxParallelJobs)))
    : 2

  const contextEngine = new ContextEngine(
    new JsonStore(join(dataDir, 'context.json'), createInitialContextState),
    { maxBudgetBytes: maxContextBudgetBytes },
  )
  const flowEngine = new FlowEngine(
    new JsonStore(join(dataDir, 'flow.json'), createInitialFlowState),
    { maxParallelJobs },
  )
  const modeEngine = new ModeEngine(
    new JsonStore(join(dataDir, 'modes.json'), createInitialModeState),
    { defaultMode, minPanelChars },
  )

  // 1. Register bundled skills
  const candidates = SKILL_SPECS.map(spec => ({
    name: spec.name,
    description: spec.description,
    invocation: { modelInvocable: true, userInvocable: true },
    provider: PROVIDER_NAME,
    source: 'bundled',
    resourceBase: { kind: 'directory', path: SKILLS_DIR },
    rank: 200,
    locator: new URL(`./skills/${spec.file}`, import.meta.url),
  }))

  ctx.skills.registerProvider(() => ({
    name: PROVIDER_NAME,
    list: () => Promise.resolve(candidates),
    async get(candidate) {
      const match = candidates.find(c => c.name === candidate.name)
      if (!match) return undefined
      return {
        name: match.name,
        description: match.description,
        invocation: match.invocation,
        provider: match.provider,
        source: match.source,
        resourceBase: match.resourceBase,
        content: await readFile(match.locator, 'utf8'),
      }
    },
  }))

  // 2. Register concise system prompt guidance
  ctx.systemPrompt.section({
    name: 'plugin:hermes-augmentor',
    order: 2850,
    text: [
      'Hermes Augmentor is active in this profile.',
      '- Use `augmentor_mode` (status/classify/roles/history) and `augmentor_facts` (quantified fact ledger) for MoA, SWE Team, and Shannon Cyber operating modes; load `augmentor-modes` when operating across modes.',
      '- Use `augmentor_context` (configure/index/search/save/checkpoint/resume/inspect) for allowlisted file search and compare-and-set task checkpoints across turns or subagents.',
      '- Use `augmentor_flow` (plan/draft/status/submit_output) for human-gated multi-agent DAG workflows; only the human operator may approve, advance, or accept via `/pflow`.',
      '- Load `augmentor-playbook` before complex multi-agent orchestration, and `augmentor-cua-browser` when coordinating Playwright MCP (`playwright`, on-demand) or native CUA.',
    ].join('\n'),
    retirement: 'Hermes Augmentor tools and commands are no longer active.',
  })

  // 3. Register Tool: augmentor_context
  ctx.tools.register({
    name: 'augmentor_context',
    host: 'independent',
    description:
      'Scoped project context store: configure allowlisted files, index them with SHA-256 staleness detection, search bounded excerpts/journal notes, save decisions/memories/progress, and manage compare-and-set task checkpoints.',
    parameters: {
      type: 'object',
      properties: {
        op: {
          type: 'string',
          enum: ['status', 'configure', 'index', 'search', 'save', 'checkpoint', 'resume', 'inspect'],
          description: 'Operation to perform.',
        },
        project: {
          type: 'string',
          description: 'Short lowercase project identifier matching /^[a-z][a-z0-9_-]{0,31}$/.',
        },
        task: {
          type: 'string',
          description: 'Optional lowercase task identifier; required for checkpoint and resume.',
        },
        root: {
          type: 'string',
          description: 'Absolute directory path of the project root (for op="configure").',
        },
        allowlist: {
          type: 'array',
          items: { type: 'string' },
          description: 'Relative paths within root to allowlist for indexing (for op="configure").',
        },
        query: {
          type: 'string',
          description: 'Search terms, 1..256 UTF-8 bytes (for op="search").',
        },
        limit: {
          type: 'integer',
          description: 'Max search hits 1..10 (default 6).',
        },
        budget: {
          type: 'integer',
          description: 'UTF-8 byte budget for search or configure (512..maxContextBudgetBytes).',
        },
        kind: {
          type: 'string',
          enum: ['memory', 'decision', 'progress'],
          description: 'Journal entry kind (for op="save").',
        },
        expected: {
          type: 'integer',
          description: 'Current checkpoint head id or 0 if none exists (for op="checkpoint").',
        },
        phase: {
          type: 'string',
          enum: ['plan', 'working', 'blocked', 'review', 'done'],
          description: 'Checkpoint phase (for op="checkpoint").',
        },
        text: {
          type: 'string',
          description: 'Entry or checkpoint summary text (no secrets).',
        },
        next_step: {
          type: 'string',
          description: 'Concrete next step for resumption (for op="checkpoint").',
        },
        source: {
          type: 'string',
          description: 'Short evidence or document reference (<=128 bytes).',
        },
      },
      required: ['op', 'project'],
      additionalProperties: false,
    },
    output: JSON_OBJECT_OUTPUT,
    isConcurrencySafe(args) {
      return args?.op === 'status' || args?.op === 'search' || args?.op === 'resume' || args?.op === 'inspect'
    },
    presentCall(args) {
      return {
        card: 'generic',
        title: `Augmentor context: ${args?.op || 'op'} (${args?.project || ''})`,
        kind: args?.op === 'search' || args?.op === 'status' || args?.op === 'resume' || args?.op === 'inspect' ? 'read' : 'other',
        rawInput: args,
      }
    },
    async execute(args) {
      switch (args.op) {
        case 'status':
          return contextEngine.status(args)
        case 'configure':
          return contextEngine.configure(args)
        case 'index':
          return contextEngine.index(args)
        case 'search':
          return contextEngine.search(args)
        case 'save':
          return contextEngine.save(args)
        case 'checkpoint':
          return contextEngine.checkpoint({
            project: args.project,
            task: args.task,
            expected: args.expected,
            phase: args.phase,
            text: args.text,
            nextStep: args.next_step,
            source: args.source,
          })
        case 'resume':
          return contextEngine.resume(args)
        case 'inspect':
          return contextEngine.inspect(args)
        default:
          throw new Error(`unsupported augmentor_context op: ${args.op}`)
      }
    },
  })

  // 4. Register Tool: augmentor_flow (model proposes; human approves/advances/accepts via /pflow)
  ctx.tools.register({
    name: 'augmentor_flow',
    host: 'independent',
    description:
      'Human-gated multi-agent DAG workflow controller. Models may read plan/status, propose a topological draft with disjoint write sets and a single final QA sink, and submit verified output for released tasks. Only the human operator may approve, advance, or accept via /pflow.',
    parameters: {
      type: 'object',
      properties: {
        op: {
          type: 'string',
          enum: ['plan', 'draft', 'status', 'submit_output'],
          description: 'Model-permitted flow operation.',
        },
        project: {
          type: 'string',
          description: 'Short lowercase project identifier.',
        },
        revision: {
          type: 'integer',
          description: 'Expected current plan revision (required for op="draft", 0 for a new project).',
        },
        goal: {
          type: 'string',
          description: 'Overall project outcome (for op="draft").',
        },
        tasks: {
          type: 'array',
          description: 'Topologically ordered task objects with key, goal, needs, writes, check, route (for op="draft").',
          items: {
            type: 'object',
            properties: {
              key: { type: 'string' },
              goal: { type: 'string' },
              needs: { type: 'array', items: { type: 'string' } },
              writes: { type: 'array', items: { type: 'string' } },
              check: { type: 'string' },
              route: { type: 'string' },
            },
            required: ['key', 'goal', 'writes', 'check', 'route'],
            additionalProperties: false,
          },
        },
        key: {
          type: 'string',
          description: 'Released task key (for op="submit_output").',
        },
        status: {
          type: 'string',
          enum: ['done', 'blocked'],
          description: 'Outcome status for op="submit_output" (default "done").',
        },
        output_summary: {
          type: 'string',
          description: 'Concise summary of produced changes/results (for op="submit_output").',
        },
        verification: {
          type: 'string',
          description: 'Concrete verification command and observed pass/fail result (required when status="done").',
        },
        artifacts: {
          type: 'array',
          items: { type: 'string' },
          description: 'Relative paths or artifact identifiers produced by the task.',
        },
      },
      required: ['op', 'project'],
      additionalProperties: false,
    },
    output: JSON_OBJECT_OUTPUT,
    isConcurrencySafe(args) {
      return args?.op === 'plan' || args?.op === 'status'
    },
    presentCall(args) {
      return {
        card: 'generic',
        title: `Augmentor flow: ${args?.op || 'op'} (${args?.project || ''})`,
        kind: args?.op === 'plan' || args?.op === 'status' ? 'read' : 'other',
        rawInput: args,
      }
    },
    async execute(args, exec) {
      if (args.op === 'draft' && isDelegatedAgent(ctx, exec?.agent)) {
        throw new Error('scope_denied: delegated subagents cannot draft top-level project flows')
      }
      switch (args.op) {
        case 'plan':
          return flowEngine.plan(args)
        case 'draft':
          return flowEngine.draft(args)
        case 'status':
          return flowEngine.status(args)
        case 'submit_output':
          return flowEngine.submitOutput({
            project: args.project,
            key: args.key,
            status: args.status,
            outputSummary: args.output_summary,
            verification: args.verification,
            artifacts: args.artifacts,
          })
        default:
          throw new Error(`unsupported augmentor_flow op: ${args.op}`)
      }
    },
  })

  // 5. Register Tool: augmentor_mode (local operator root session only for mutating/routing ops)
  ctx.tools.register({
    name: 'augmentor_mode',
    host: 'independent',
    description:
      'Inspect Hermes Augmentor operating mode (moa, swe, shannon), classify a prompt, view the DSH-tuned SWE role roster and MoA panel models, or read recent mode history.',
    parameters: {
      type: 'object',
      properties: {
        op: {
          type: 'string',
          enum: ['status', 'classify', 'roles', 'history'],
          description: 'Mode operation.',
        },
        text: {
          type: 'string',
          description: 'Prompt text to classify (for op="classify").',
        },
        limit: {
          type: 'integer',
          description: 'Maximum history items 1..50 (for op="history").',
        },
      },
      required: ['op'],
      additionalProperties: false,
    },
    output: JSON_OBJECT_OUTPUT,
    isConcurrencySafe() {
      return true
    },
    presentCall(args) {
      return {
        card: 'generic',
        title: `Augmentor mode: ${args?.op || 'status'}`,
        kind: 'read',
        rawInput: args,
      }
    },
    async execute(args, exec) {
      if (isDelegatedAgent(ctx, exec?.agent) && args.op === 'classify') {
        throw new Error('scope_denied: delegated subagents cannot reclassify root session mode')
      }
      const key = sessionKeyOf(exec)
      switch (args.op) {
        case 'status':
          return modeEngine.status(key)
        case 'classify':
          return modeEngine.classify(key, args.text || '', { record: true })
        case 'roles':
          return modeEngine.roles()
        case 'history':
          return modeEngine.history(key, args.limit)
        default:
          throw new Error(`unsupported augmentor_mode op: ${args.op}`)
      }
    },
  })

  // 6. Register Tool: augmentor_facts (quantified fact ledger)
  ctx.tools.register({
    name: 'augmentor_facts',
    host: 'independent',
    description:
      'Quantified session fact ledger (adapted from xurcroh_state): record measured engineering, benchmark, CUA, browser, or authorized security observations with units and source provenance.',
    parameters: {
      type: 'object',
      properties: {
        op: {
          type: 'string',
          enum: ['add', 'list', 'summary', 'clear'],
          description: 'Fact ledger operation.',
        },
        key: {
          type: 'string',
          description: 'Metric/fact key matching /^[A-Za-z][A-Za-z0-9_.:-]{0,63}$/ (for op="add").',
        },
        value: {
          description: 'JSON scalar/object/array measurement value (for op="add").',
        },
        unit: {
          type: 'string',
          description: 'Optional measurement unit such as ms, bytes, count, status_code.',
        },
        source: {
          type: 'string',
          description: 'Short provenance reference (command, test name, URL, or file:line).',
        },
        engagement: {
          type: 'string',
          description: 'Optional engagement or milestone tag to filter/group facts.',
        },
        key_prefix: {
          type: 'string',
          description: 'Optional key prefix filter (for op="list").',
        },
        limit: {
          type: 'integer',
          description: 'Max records 1..100 (for op="list").',
        },
      },
      required: ['op'],
      additionalProperties: false,
    },
    output: JSON_OBJECT_OUTPUT,
    isConcurrencySafe(args) {
      return args?.op === 'list' || args?.op === 'summary'
    },
    presentCall(args) {
      return {
        card: 'generic',
        title: `Augmentor facts: ${args?.op || 'list'}${args?.key ? ` (${args.key})` : ''}`,
        kind: args?.op === 'list' || args?.op === 'summary' ? 'read' : 'other',
        rawInput: args,
      }
    },
    async execute(args, exec) {
      const key = sessionKeyOf(exec)
      switch (args.op) {
        case 'add':
          return modeEngine.addFact(key, {
            key: args.key,
            value: args.value,
            unit: args.unit,
            source: args.source,
            engagement: args.engagement,
          })
        case 'list':
          return modeEngine.listFacts(key, {
            engagement: args.engagement,
            keyPrefix: args.key_prefix,
            limit: args.limit,
          })
        case 'summary':
          return modeEngine.summaryFacts(key, { engagement: args.engagement })
        case 'clear':
          return modeEngine.clearFacts(key, { engagement: args.engagement })
        default:
          throw new Error(`unsupported augmentor_facts op: ${args.op}`)
      }
    },
  })

  // 7. Register Slash Command: /mode
  ctx.commands.register({
    name: 'mode',
    description: 'View or switch Hermes Augmentor operating mode (auto, moa, swe, shannon)',
    input: { hint: '[auto|moa|swe|shannon|roles|history]' },
    async handler(invocation) {
      const key = sessionKeyOf(invocation)
      const arg = String(invocation.rawInput ?? '').trim().toLowerCase()
      try {
        if (!arg || arg === 'status') {
          const st = await modeEngine.status(key)
          return {
            kind: 'success',
            text: [
              `Hermes Augmentor Mode: ${st.session.lastMode.toUpperCase()} (override: ${st.session.overrideMode})`,
              `Guidance: ${st.guidance}`,
              `Recorded facts in session: ${st.factCount}`,
              'Switch with: /mode auto | /mode moa | /mode swe | /mode shannon | /mode roles | /mode history',
            ].join('\n'),
          }
        }
        if (arg === 'roles') {
          const { sweRoles, moaPanel } = modeEngine.roles()
          const lines = [
            'SWE Team Role Roster:',
            ...sweRoles.map(r => `- ${r.route} (${r.title}) -> ${r.tool} [${r.provider}/${r.model}]: ${r.duty}`),
            '',
            'MoA Reference Panel:',
            ...moaPanel.map(p => `- ${p.label} [${p.provider}/${p.model}]: ${p.role}`),
          ]
          return { kind: 'success', text: lines.join('\n') }
        }
        if (arg === 'history') {
          const { items } = await modeEngine.history(key, 12)
          if (items.length === 0) return { kind: 'success', text: 'No mode transitions recorded yet for this session.' }
          return {
            kind: 'success',
            text: items.map(e => `${e.at} -> ${e.mode} (${e.reason})`).join('\n'),
          }
        }
        if (OVERRIDES.includes(arg)) {
          const updated = await modeEngine.setOverride(key, arg)
          return {
            kind: 'success',
            text: [
              `Mode override set to: ${updated.overrideMode} (effective mode: ${updated.lastMode.toUpperCase()})`,
              modeGuidance(updated.lastMode),
            ].join('\n'),
          }
        }
        return {
          kind: 'error',
          text: `Unknown /mode argument "${arg}". Use: /mode [auto|moa|swe|shannon|roles|history]`,
        }
      } catch (err) {
        return { kind: 'error', text: err?.message || String(err) }
      }
    },
  })

  // 8. Register Slash Command: /pflow (human operator gate)
  ctx.commands.register({
    name: 'pflow',
    description: 'Human operator controls for Hermes Augmentor DAG workflows (review, approve, advance, inspect, accept)',
    input: { hint: '<project> <review|approve|advance|brief|inspect|accept|pause|resume|retry|cancel|new|audit> [...]' },
    async handler(invocation) {
      const parsed = parsePflowArgs(invocation.rawInput)
      if (parsed.action === 'help') {
        return { kind: 'success', text: PFLOW_USAGE }
      }
      const { project, action, rest } = parsed
      try {
        switch (action) {
          case 'review':
            return { kind: 'success', text: await flowEngine.operatorReview(project) }
          case 'approve':
            return { kind: 'success', text: await flowEngine.operatorApprove(project, rest[0]) }
          case 'advance':
            return { kind: 'success', text: await flowEngine.operatorAdvance(project) }
          case 'brief':
          case 'status':
            return { kind: 'success', text: await flowEngine.operatorBrief(project) }
          case 'inspect':
            return { kind: 'success', text: await flowEngine.operatorInspect(project, rest[0]) }
          case 'accept':
            return { kind: 'success', text: await flowEngine.operatorAccept(project, rest[0], rest[1]) }
          case 'pause':
            return { kind: 'success', text: await flowEngine.operatorPause(project, true) }
          case 'resume':
            return { kind: 'success', text: await flowEngine.operatorPause(project, false) }
          case 'retry':
            return { kind: 'success', text: await flowEngine.operatorRetry(project, rest[0], rest.slice(1).join(' ')) }
          case 'cancel':
            return { kind: 'success', text: await flowEngine.operatorCancel(project, rest[0]) }
          case 'new':
            return { kind: 'success', text: await flowEngine.operatorNew(project, rest[0]) }
          case 'audit':
            return { kind: 'success', text: await flowEngine.operatorAudit(project) }
          default:
            return { kind: 'error', text: `Unknown /pflow action "${action}".\n${PFLOW_USAGE}` }
        }
      } catch (err) {
        return { kind: 'error', text: err?.message || String(err) }
      }
    },
  })

  // 9. Lightweight pre-step classifier on root agents (never blocks, never runs in subagents)
  ctx.on('agent/pre-step', async (payload, next) => {
    try {
      if (payload?.step === 1 && payload?.agent && !isDelegatedAgent(ctx, payload.agent)) {
        const text = extractUserText(payload.messages)
        if (text) {
          await modeEngine.classify(String(payload.agent.id), text, { record: true })
        }
      }
    } catch {
      // Non-fatal: classification must never block a model turn
    }
    return next()
  })
}
