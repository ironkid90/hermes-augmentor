/**
 * Deterministic operating mode classifier and role roster adapted from Hermes+++
 * and tuned to the running DeepSeek Harness subagent model catalog.
 */

export const MODES = ['moa', 'shannon', 'swe']
export const OVERRIDES = ['auto', ...MODES]

const CYBER_PATTERNS = [
  [/\bpentest(?:ing)?\b/i, 3],
  [/\bpenetration[- ]test(?:ing)?\b/i, 3],
  [/\bred[- ]?team(?:ing|ed)?\b/i, 3],
  [/\boffensive security\b/i, 3],
  [/\bsecurity (?:audit|assessment|research|testing|review)\b/i, 2],
  [/\bvulnerabilit(?:y|ies)\b/i, 2],
  [/\bexploit(?:s|ed|ing|ation)?\b/i, 2],
  [/\bcve-\d{4}-\d{3,7}\b/i, 3],
  [/\bowasp\b/i, 3],
  [/\bctf\b/i, 3],
  [/\bmalware\b/i, 3],
  [/\breverse[- ]engineer(?:ing)?\b/i, 3],
  [/\bdigital forensics\b/i, 3],
  [/\bsql injection\b/i, 3],
  [/\bsqli\b/i, 3],
  [/\bxss\b/i, 3],
  [/\bcsrf\b/i, 3],
  [/\bssrf\b/i, 3],
  [/\brce\b/i, 3],
  [/\bauth(?:entication)? bypass\b/i, 3],
  [/\battack surface\b/i, 2],
  [/\bthreat model(?:ing)?\b/i, 2],
  [/\bport scan(?:ning)?\b/i, 2],
  [/\bnmap\b/i, 3],
  [/\bburp(?:suite| suite)?\b/i, 3],
  [/\bcyber(?:security)?\b/i, 2],
  [/\bsecurity headers?\b/i, 1],
  [/\bshannon\b/i, 2],
]

const SWE_PATTERNS = [
  [/\bswe team\b/i, 6],
  [/\bfull (?:swe|engineering|development) team\b/i, 6],
  [/\blong[- ]horizon\b/i, 4],
  [/\bmulti[- ](?:file|module|service|agent|week)\b/i, 3],
  [/\bcodebase\b/i, 2],
  [/\bmonorepo\b/i, 3],
  [/\brefactor(?:ing)?\b/i, 2],
  [/\barchitect(?:ure|ing)?\b/i, 2],
  [/\bfull[- ]stack\b/i, 3],
  [/\bsoftware (?:project|platform|product|system|application)\b/i, 3],
  [/\b(?:build|create|develop|ship|implement) (?:a |an |me a )?(?:game|app|application|platform|framework|website|service|engine|saas|plugin|tool)\b/i, 3],
  [/\bfrom scratch\b/i, 2],
  [/\bpull request\b/i, 2],
  [/\bfeature branch\b/i, 2],
  [/\btest suite\b/i, 2],
  [/\bmigrat(?:e|ion|ing)\b/i, 2],
  [/\bdebug(?:ging)?\b/i, 2],
  [/\bimplement(?:ation|ing)?\b/i, 2],
  [/\bdevelop(?:ment|ing)?\b/i, 2],
  [/\bbackend\b/i, 1],
  [/\bfrontend\b/i, 1],
  [/\bapi\b/i, 1],
  [/\bdatabase (?:schema|migration|design)\b/i, 2],
  [/\bunit tests?\b/i, 1],
  [/\bintegration tests?\b/i, 1],
  [/\bend[- ]to[- ]end\b/i, 1],
  [/\bplaywright\b/i, 2],
  [/\btypescript\b/i, 1],
  [/\bjavascript\b/i, 1],
  [/\bpython\b/i, 1],
  [/\brust\b/i, 1],
  [/\brepository\b/i, 1],
]

const CONTINUATION = /^\s*(?:continue|proceed|go on|keep going|carry on|next(?: step)?|do it|fix it|retry|try again|what next|resume|status|yes,? (?:proceed|continue|do it))\b/i
const RESET = /\b(?:back to (?:normal|default)|exit (?:shannon|swe) mode|that'?s all|all done|we are done|we'?re done|task (?:is )?complete|wrap (?:it )?up)\b/i
const EXPLICIT_SWE = /\b(?:swe team|full (?:swe|engineering|development) team|use the team|team mode)\b/i

export const DEFAULT_SWE_ROLES = [
  {
    route: 'architect-lead',
    title: 'Chief Architect',
    tool: 'subagent',
    provider: 'gemini',
    model: 'gemini-4-neon-xhigh',
    duty: 'High-stakes system architecture, invariants, security/risk tradeoffs, and design sign-off.',
  },
  {
    route: 'manager-planner',
    title: 'Engineering Manager / Planner',
    tool: 'subagent',
    provider: 'gemini',
    model: 'gemini-4-neon-high',
    duty: 'DAG task decomposition, disjoint write-set ownership, context curation, and integration review.',
  },
  {
    route: 'research-spec',
    title: 'Research & API Spec Lead',
    tool: 'subagent',
    provider: 'gemini',
    model: 'gemini-helium-tiered-high',
    duty: 'Docs/API inspection, external specification lookup, and contract verification.',
  },
  {
    route: 'senior-reviewer',
    title: 'Senior Engineer / Reviewer',
    tool: 'subagent',
    provider: 'gemini',
    model: 'gemini-4-hydrogen-high',
    duty: 'Hard cross-cutting implementation, cold artifact review, and fixing subtle defects.',
  },
  {
    route: 'worker-a',
    title: 'Implementation Worker A',
    tool: 'subagent',
    provider: 'gemini',
    model: 'gemini-4-hydrogen-medium',
    duty: 'Parallel implementation, focused edits, and unit tests on disjoint paths.',
  },
  {
    route: 'worker-b',
    title: 'Implementation Worker B',
    tool: 'subagent',
    provider: 'gemini',
    model: 'gemini-4-neon-medium',
    duty: 'Parallel test authoring, browser/CUA verification, and regression checks.',
  },
  {
    route: 'codex-proposal',
    title: 'Codex Independent Implementer',
    tool: 'subagent_codex',
    provider: 'codex',
    model: 'codex',
    duty: 'Independent one-shot code proposal or verification via Codex CLI app-server.',
  },
]

export const DEFAULT_MOA_PANEL = [
  {
    label: 'strategist',
    provider: 'gemini',
    model: 'gemini-4-neon-high',
    role: 'Generalist strategist and primary solution framing',
  },
  {
    label: 'verifier',
    provider: 'gemini',
    model: 'gemini-4-hydrogen-high',
    role: 'Edge-case hunter, skeptic, and independent fact-checker',
  },
  {
    label: 'architect',
    provider: 'gemini',
    model: 'gemini-helium-high',
    role: 'Alternative architecture and systems-level cross-check',
  },
]

function scoreText(text, patterns) {
  let score = 0
  const hits = []
  for (const [re, weight] of patterns) {
    if (re.test(text)) {
      score += weight
      hits.push(re.source)
    }
  }
  return { score, hits }
}

export function classifyPrompt(text, { previous = 'moa', override = 'auto', minChars = 40 } = {}) {
  const clean = String(text ?? '').trim()
  if (MODES.includes(override)) {
    return {
      mode: override,
      reason: 'explicit_override',
      explicit: true,
      cyberScore: 0,
      sweScore: 0,
      hits: [],
      shouldRunPanel: override === 'moa' && (clean.length >= minChars || clean.includes('?')),
    }
  }
  if (!clean || clean.startsWith('/')) {
    return {
      mode: 'moa',
      reason: 'command_or_empty',
      explicit: false,
      cyberScore: 0,
      sweScore: 0,
      hits: [],
      shouldRunPanel: false,
    }
  }
  if (MODES.includes(previous) && RESET.test(clean)) {
    return {
      mode: 'moa',
      reason: 'reset_to_default',
      explicit: false,
      cyberScore: 0,
      sweScore: 0,
      hits: [],
      shouldRunPanel: false,
    }
  }
  const cyber = scoreText(clean, CYBER_PATTERNS)
  if (cyber.score >= 2) {
    return {
      mode: 'shannon',
      reason: 'cybersecurity_signal',
      explicit: false,
      cyberScore: cyber.score,
      sweScore: 0,
      hits: cyber.hits.slice(0, 8),
      shouldRunPanel: false,
    }
  }
  const swe = scoreText(clean, SWE_PATTERNS)
  const explicitSwe = EXPLICIT_SWE.test(clean)
  if ((previous === 'shannon' || previous === 'swe') && clean.length <= 100 && CONTINUATION.test(clean)) {
    return {
      mode: previous,
      reason: 'continuation',
      explicit: false,
      cyberScore: cyber.score,
      sweScore: swe.score,
      hits: swe.hits.slice(0, 8),
      shouldRunPanel: false,
    }
  }
  const longHorizon = explicitSwe || (clean.length >= 180 && swe.score >= 3) || swe.score >= 5
  if (explicitSwe || (longHorizon && clean.length >= 50)) {
    return {
      mode: 'swe',
      reason: 'long_horizon_development_signal',
      explicit: explicitSwe,
      cyberScore: cyber.score,
      sweScore: swe.score,
      hits: swe.hits.slice(0, 8),
      shouldRunPanel: false,
    }
  }
  if (clean.length < Math.max(1, Number(minChars) || 40)) {
    return {
      mode: 'moa',
      reason: 'short_request_default',
      explicit: false,
      cyberScore: cyber.score,
      sweScore: swe.score,
      hits: [],
      shouldRunPanel: clean.includes('?'),
    }
  }
  return {
    mode: 'moa',
    reason: 'default_multi_model_review',
    explicit: false,
    cyberScore: cyber.score,
    sweScore: swe.score,
    hits: swe.hits.slice(0, 8),
    shouldRunPanel: true,
  }
}

export function modeGuidance(mode) {
  switch (mode) {
    case 'swe':
      return 'SWE Team mode: decompose into a verified DAG with disjoint file ownership (augmentor_flow or Timeline), delegate bounded slices via subagent/subagent_codex using the role roster, save checkpoints via augmentor_context, and verify tests independently before acceptance.'
    case 'shannon':
      return 'Shannon Cyber Director mode: enforce strict authorization scope, record measured findings in augmentor_facts, use non-destructive checks first, and never perform out-of-scope, destructive, credential-brute-force, exfiltration, or evasive actions.'
    default:
      return 'MoA mode: for substantive ambiguous questions, synthesize independent perspectives (optionally spawning bounded parallel subagents from the MoA panel), resolve disagreements with live verification, and state confirmed facts vs assumptions.'
  }
}
