# Browser & Desktop Automation (Playwright MCP + Native CUA)

Choose the cleanest, least-disruptive automation surface for the task:

## 1. Web apps & browser testing -> Playwright MCP (`playwright`)
- The bundle registers `@playwright/mcp` on demand (`toolLoading: on-demand`) using local Chrome.
- Load only the tools you need via `mcp__playwright__load_tools` (e.g., `browser_navigate`, `browser_snapshot`, `browser_click`, `browser_type`, `browser_take_screenshot`, `browser_console_messages`, `browser_network_requests`).
- Prefer `browser_snapshot` (accessibility tree) over blind coordinate clicks.
- Never enter personal passwords, 2FA codes, or payment credentials; hand off login/sensitive flows to the user.
- Close browser pages you opened when done (`browser_close`).

## 2. Native Windows desktop apps -> `cua_run_code`
- **Mandatory:** load the `computer-use` skill before ANY `cua` call.
- Follow the 4 disruption levels (Level 4 background accessibility `invoke` -> Level 3 `window.show()` -> Level 2 `app.activate()` -> Level 1 `useSystemInput: true` only when necessary).
- Never bypass access refusals or act on a locked session.
- Always take a fresh `getAccessibilityTree()` or `getScreenshot()` before acting and verify state afterward.

## 3. Combining with Augmentor state
- Record measured UI/network timings, status codes, and test assertions in `augmentor_facts`.
- Save browser/desktop test checklists and failure reproductions as `augmentor_context` checkpoints so a later session can resume cleanly.
