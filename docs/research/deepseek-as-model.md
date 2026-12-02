# DeepSeek as the model behind topic sessions

- **Date:** 2026-11-29. All sources were read that day; pages marked "undated" carry no date of their
  own. Prices, model names and open issues change often: check the sources before relying on them.
- **Question:** can Konvolut's topic sessions run on a DeepSeek model instead of Claude, what would
  Konvolut need for it, and is it worth doing?
- **Recommendation:** do not switch. At most, offer DeepSeek as an opt-in choice for single
  low-stakes topics, with the safety settings described under "Option A".

## Short answer

Technically it is little work, and a short live test worked. As a replacement it is still not worth
it, for four reasons:

- **Quality.** On the newest independent agentic coding benchmark, DeepSeek's current model scores
  about half of what current Claude models score (see "Quality").
- **Fragility.** A known, still open Claude Code bug can permanently break a long conversation on a
  custom model endpoint. Long conversations that go on for days are exactly how Konvolut topics work.
- **Losses.** Features that need a claude.ai sign-in turn off, and code and conversations go to a
  provider whose privacy policy says data is stored in China.
- **No support.** Anthropic states that it does not support Claude Code with non-Claude models, and
  Claude Code releases have broken DeepSeek users several times.

Whether it saves money depends on how a user pays for Claude today: on a flat-fee plan, DeepSeek is
extra spending. Per-token prices are below.

## How it would work

Claude Code stays the agent program; only its model address changes. DeepSeek documents an
Anthropic-compatible endpoint for exactly this. Everything Konvolut relies on runs inside Claude Code
on the user's machine, not on the model server: hooks, session ids and names, resume, the extra
system-prompt file, extra folders, and the session files Konvolut reads. The text limits Konvolut
respects (hook output under 10 000 characters, command output under 30 000 bytes shown inline) are
Claude Code's own, not the model's.

## Live test (2026-11-29)

One short test ran Claude Code 2.1.332 on `deepseek-flash` through DeepSeek's endpoint:

- text added by the start-of-session and per-message hooks reached the model;
- starting a session with a chosen id and name worked, and resuming it by id kept the context, with
  98% of the input served from DeepSeek's cache;
- the "turn finished", "before a tool call" and "permission requested" hooks all fired;
- Konvolut's conversation reader read the resulting session files correctly;
- the key did not end up in any file;
- Claude Code's own cost display priced the test about 28 times too high, because it prices the model
  as if it were Claude.

Not covered by the test: Konvolut's long hook texts (up to 9 000 characters), a compacted session, a
session that runs for days with tool servers connecting late, who runs the safety checks of auto
mode, resuming an imported (seeded) session, and keys given through the per-topic settings file.

## DeepSeek API facts

**Models** (DeepSeek's live model list, 2026-11-29):

| | `deepseek-flash` | `deepseek-v4-pro` |
|---|---|---|
| Model behind the name | DeepSeek-V4.1-Flash (build 1017) | DeepSeek-V4-Pro (build 0813) |
| Context window | 1 048 576 tokens | 1 048 576 tokens |
| Max output | 393 216 tokens | 393 216 tokens |
| Input | text and image | text only |
| Effort levels | low / high / max (default high) | low / high / max (default high) |
| In Anthropic format | system messages anywhere; tools may only be added | system messages and tool changes only at the start |

- The legacy names `deepseek-v4-flash` and `deepseek-v4-flash-vision-exp` are still accepted, but
  served by V4.1-Flash at the Flash price (pricing page, undated).
- The shutdown of `deepseek-v4-pro` announced for 2026-09-14 (news of 2026-09-10) was reversed the same
  day in the changelog: "we have decided to continue providing API services for DeepSeek V4 Pro after
  September 14, 2026". The news page was not corrected; the live model list and the pricing page still
  show V4 Pro at its own price.
- Other dated changes (changelog): 2026-04-24, `deepseek-chat` and `deepseek-reasoner` set to be
  discontinued on 2026-07-24; 2026-10-17, `deepseek-flash` moved to build 1017 at the same price;
  2026-11-13, web search, file input and URL reading opened for `deepseek-flash`.

**Prices per million tokens** (pricing page, undated, read 2026-11-29). Off-peak is half of peak;
peak is 01:00-04:00 and 06:00-10:00 UTC, Monday to Friday, except Chinese public holidays.

| | `deepseek-flash` off-peak / peak | `deepseek-v4-pro` off-peak / peak |
|---|---|---|
| Input, cache hit | $0.003 / $0.006 | $0.022 / $0.044 |
| Input, cache miss | $0.15 / $0.30 | $0.66 / $1.32 |
| Output | $0.60 / $1.20 | $1.98 / $3.96 |
| Concurrent requests per account | 2 500 | 500 |

Going over the concurrency limit returns HTTP 429 (rate-limit page, undated). Since 2026-11-18,
searches and page fetches made inside a model call are billed as ordinary tokens; the separate
search and fetch services cost $0.75 per 1 000 calls. Both models support thinking (on by default),
tool calls, JSON output and the Anthropic format; image input is `deepseek-flash` only.

## The Anthropic-compatible endpoint

The address is `https://api.deepseek.com/anthropic` (guide page, undated). What matters for Claude
Code:

- **Model names.** Names starting with `claude-opus` go to `deepseek-v4-pro`; every other `claude*`
  name goes to `deepseek-flash`; DeepSeek's own names work; any other name returns 400.
- **Sign-in.** Either `x-api-key` or `Authorization: Bearer`. The `anthropic-version` and (mostly)
  `anthropic-beta` headers are ignored.
- **Thinking.** "enabled" and "disabled" work, "adaptive" counts as enabled, the thinking budget is
  ignored, and temperature is fixed at 1.0 with thinking on. With thinking on, the full assistant
  content including thinking must be sent back with tool results, or the request returns 400 ("Do
  not rely on automatic recovery"). Redacted thinking blocks are not accepted.
- **Tool choice.** "none" and "auto" work. "any" and naming a specific tool work only with thinking off.
- **Ignored:** prompt-cache markers (DeepSeek caches on its own side), `top_k`, `container`,
  `mcp_servers`, `service_tier`. A client tool of type "custom" returns 422.
- **Output limit.** For some Claude Code main-agent requests in thinking mode DeepSeek may raise the
  output limit: "this parameter does not provide a strict output-token limit."
- **Server tools.** Anthropic's web search tool is run by DeepSeek. Code execution and MCP tool blocks
  are not supported.
- **Streaming.** Works; no final `[DONE]` line; totals come from the last usage record, and
  `input_tokens` excludes cache hits.
- **Token counting.** The counting endpoint is not mentioned in the documentation.

DeepSeek's current Claude Code guide (undated) sets exactly these variables:

```
ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic
ANTHROPIC_AUTH_TOKEN=<DeepSeek key>
ANTHROPIC_MODEL=deepseek-flash[1m]
ANTHROPIC_DEFAULT_OPUS_MODEL=deepseek-flash[1m]
ANTHROPIC_DEFAULT_SONNET_MODEL=deepseek-flash[1m]
ANTHROPIC_DEFAULT_HAIKU_MODEL=deepseek-flash
CLAUDE_CODE_SUBAGENT_MODEL=deepseek-flash
CLAUDE_CODE_EFFORT_LEVEL=max
CLAUDE_CODE_AUTO_COMPACT_WINDOW=786432
```

An older version of the guide in DeepSeek's GitHub repository (last changed 2026-05-02) still uses
`deepseek-v4-pro` and the retired flash name; it is out of date.

## The Claude Code side

From Anthropic's documentation (undated pages):

- **Support.** "Anthropic doesn't endorse, maintain, or audit third-party gateway products, and doesn't
  support routing Claude Code to non-Claude models through any gateway."
- **What keeps working.** "The Claude Code CLI and everything that runs locally work on every
  provider." With the address pointing at a host other than api.anthropic.com, features that need a
  claude.ai sign-in are unavailable: cloud sessions, the desktop app, scheduled tasks, Remote Control,
  the Chrome extension, computer use, Artifacts, voice dictation. In the live test the claude.ai
  connectors also turned off under key sign-in.
- **Credentials.** `ANTHROPIC_AUTH_TOKEN` is sent as a bearer token and takes over at once. Setting only
  `ANTHROPIC_BASE_URL` keeps the saved claude.ai login as the active credential, which would then be
  sent to the other host. The key must not go into a project's `.claude/settings.json`, which is
  committed.
- **Web tools.** WebSearch works through DeepSeek's implementation of the search tool. WebFetch reads
  pages with the background model and, before every fetch, sends the host name to api.anthropic.com
  for a safety check, whatever the provider (setting `skipWebFetchPreflight` turns that off).
- **Unknown model ids.** Claude Code sends what current Claude models accept, including adaptive
  reasoning and effort. Reminder text in the middle of a conversation goes as system messages; if
  rejected, Claude Code retries once with that text in user messages (relevant for `deepseek-v4-pro`).
  Without a token-counting endpoint it estimates by characters. Since v2.1.323 an unknown model is
  assumed to have a 1M-token window; `[1m]` after the name does the same explicitly. Since v2.1.330
  models it does not recognise get a shorter system prompt; `CLAUDE_CODE_SIMPLE_SYSTEM_PROMPT=0`
  restores the full one.
- **Terms.** The commercial terms (effective 2025-06-17) and consumer terms (effective 2025-10-08)
  restrict building competing products and reverse engineering; neither has a clause about using
  Claude Code with non-Anthropic models. The "doesn't support" line is a support position, not a ban.
  (These two documents were read through a summarising fetch, not as verbatim copies.)

## Risks

**1. Tool additions on a custom endpoint (the biggest risk).** Claude Code issue #95087 (opened
2026-09-17) is still open. A comment of 27 October shows it on DeepSeek's own endpoint with Flash.
Once a tool is added in the middle of a session (for example when a tool server connects late), every
later message, every compaction attempt and every resume fail with error 422: the conversation is
lost for good. The only known workaround is an undocumented setting, `CLAUDE_CODE_INLINE_TOOLS=false`.
No fix was found in the Claude Code changelog up to 2.1.332.

**2. Releases that broke DeepSeek users.** About five distinct breakages between May and September
2026, all closed since: mid-conversation system messages rejected (#63544, #63469), thinking content
that must be passed back (#62963), a subagent launch error with thinking options (#65863), adaptive
thinking sent to custom models (#68551), and every streaming request reset in one release (#84727,
with a similar report in #84404). #92964 hit another provider and was fixed in two days. Konvolut
does not pin the Claude Code version.

**3. Context size and compaction.** #94487 (closed): a session started with a 200K window until the
model was picked again. #103901 (open): auto-compaction fires too early when a server reports zero
input tokens at the end of a stream; its reporter used another host of the model, and DeepSeek's
documentation does not describe that pattern. #110303 (open): the desktop app forces gateway sessions
to 200K. Ollama #19249 (open): no auto-compaction with V4.1 Flash served through Ollama.

**4. Session files and resume.** #101637 (closed as not planned): since about 2026-10-09 DeepSeek
echoes the requested model name in its answers, so session files record the requested name, not the
model that answered. #104223 (open): behind a server that answers with a different model id, a new
process (for example after `--resume`) strips earlier thinking blocks and loses the prompt cache;
whether this still hits DeepSeek after its change is unverified.

**5. Identity.** #69067 (closed): the model introduced itself as a Claude model when DeepSeek was
behind it.

**6. Quality.** Independent results:

| Benchmark (vals.ai, same harness for all models) | Model | Score |
|---|---|---|
| Terminal-Bench 4.0, updated 2026-11-19 | Claude Fable 5.2 | 65.2% |
| | Claude Opus 5.5 | 65.2% |
| | DeepSeek Flash, current version | 31.8% |
| | DeepSeek V4 Pro | 14.1% |
| Terminal-Bench 2.1, 2026-10-01 | Claude Opus 5.5 | 87.6% |
| | DeepSeek Flash | 74.5% |

DeepSeek's own model card claims 90.6% on Terminal-Bench 2.1; the independent run does not bear that
out. V4 Pro scores lower than Flash on the newer benchmark, so the more expensive model is no way
out.

**7. Data.** DeepSeek's privacy policy says data is stored in China. No guarantee was found that data
sent through the API is not used for training.

## What Konvolut would need

### Option A: keep Claude Code, point chosen topics at DeepSeek

**Size:** about 35 lines for one switch per map, 60 to 100 for a choice per topic, plus 40 to 60
lines of tests; a few hours of work and one paid live test. Session reading, the marks on the map and
the card texts need no change, because Claude Code writes the same session files whichever model
answers.

1. **Settings.** In `config.py`: a map-wide `"provider": "claude"` default and a `"deepseek"` block
   with the model and the path of a key file.
2. **Choice per topic (optional).** A `provider` field on a topic, set with a new command. It may be
   changed only while the topic has no session yet: Claude Code restores a resumed session's model
   from the newest record that names one, so a topic switched back to Claude would try to restore a
   DeepSeek model name against Anthropic's API, and mixing thinking blocks of two providers in one
   file is untested. The even smaller alternative is a second map set to DeepSeek, at the price that
   topics of two maps cannot be linked.
3. **The per-topic settings file** (written by `claude.py` before every start) gets, for a DeepSeek
   topic, the model, the variables from DeepSeek's guide in its `env` block, and an `apiKeyHelper`
   command that prints the key from the key file. The overrides are needed because a user's global
   Claude Code settings (model, effort level, Remote Control at start) would otherwise apply to these
   topics too; DeepSeek knows only the effort levels low, high and max. Add the workaround for risk 1
   (`CLAUDE_CODE_INLINE_TOOLS=false`) and decide on `CLAUDE_CODE_SIMPLE_SYSTEM_PROMPT=0`.
4. **Where the key may live:** only in a file readable by the user alone (permissions 0600), outside
   the repository and outside the map folder, or in the system keychain (`security` on macOS,
   `secret-tool` on Linux) read by the helper command. Not in:
   - `state.json` or `config.json`: map files are written with default permissions;
   - the per-topic settings files, for the same reason;
   - the environment of a topic's tab: it ends up in the tmux pane's start command (readable for the
     pane's lifetime), briefly in the process list, in kitty's `--env` options and in the first tab's
     session file;
   - the global `~/.claude/settings.json`: that would move every Claude Code session on the machine to
     DeepSeek;
   - an exported `ANTHROPIC_AUTH_TOKEN` in the tab's shell: every command the agent runs would inherit
     the key and could print it into the conversation.
5. **Fail closed.** Because setting only the address keeps the saved claude.ai login as the
   credential, a missing key file could send that login to DeepSeek. The shell wrapper that starts a
   topic should refuse to start without a non-empty key file (one to three lines). The check belongs
   there and not in the Python code that builds the command: the launcher thread has no error handling
   around building a command, so any exception there stops all later session starts until the server
   restarts (an existing defect, independent of DeepSeek).
6. **Traps.**
   - Do not configure DeepSeek by exporting variables in the shell that runs `konvolut start`: the
     `ANTHROPIC_*` ones reach every topic and, under tmux, stay frozen in the tmux server for its whole
     life, while Konvolut drops `CLAUDE_CODE_*` variables when it starts tabs, which gives a half
     configured setup.
   - Do not give a topic its own `CLAUDE_CONFIG_DIR`: its sessions would go to another projects
     folder, while Konvolut looks for them in one folder per map.
   - Prefer `deepseek-flash`: `deepseek-v4-pro` accepts system text only at the start, so Claude
     Code's mid-conversation reminders are rejected once and retried; whether Konvolut's per-message
     hook text is affected is untested.

None of this depends on the operating system; only the keychain command differs (`security` on macOS,
`secret-tool` on Linux).

### Option B: switch to another agent program

**Best candidate: Qwen Code** (Apache-2.0, v0.29.0 of 2026-11-28). It has a built-in DeepSeek profile,
hooks closest to Claude Code's (start with added context, also after compaction; message submitted;
turn finished and turn failed; permission requested; waiting notifications), sessions as JSONL files,
`--resume`, `--append-system-prompt`, `--add-dir` and a `--session-id` flag (untested for creating a
new session under a chosen id). It has no per-run settings file, so Konvolut's hooks would have to go
into the user's global settings.

Runners-up: **Kimi Code CLI** (MIT; rich hooks including an interrupt event, JSONL files, no way found
to start a session with a chosen id) and **Codex CLI** (Apache-2.0; DeepSeek's official setup through
the Responses API; no chosen session id; hook context capped at 2 500 tokens by default; its
transcript format "isn't a stable interface"). Less suitable: OpenCode (sessions in SQLite, no
confirmed way to add text at session start), DeepSeek's own Harness (developer preview, no shipped
terminal interface, its Claude Code hook bridge lacks the permission and failure events), Crush
(start and turn hooks only observe), Goose (no DeepSeek provider, hooks cannot add context), Cline CLI
(hook coverage in the command-line program unconfirmed). None of them was installed or run; all of
this comes from their documentation and source code.

**What Konvolut would have to rebuild,** because it relies on Claude Code for: the start command
(chosen session id, label, resume, extra folder, system-prompt file, per-run settings file), hook
registration and hook input fields, the rules for hook output (plain text becomes context, exit code
2 blocks), permission rules for the session commands, the whole session-file parser, the count of
background tasks, reading helpers' files, detecting an answered question, sending the card again
after compaction, seeding imported sessions, and a few Claude-specific texts and settings.

**Size:** roughly 700 to 1 000 new lines of code, 400 to 600 lines of tests and sample files and 150 to
250 changed lines; two to three weeks, mostly spent working out undocumented session formats and hook
inputs from real runs. Topics on two programs at once would add a program interface per topic.

**Lost until rebuilt:** the background-task count, reading helpers, exact waiting detection, per-run
isolation of settings (hooks would go global), seeding of imported sessions, session labels, and the
user's own Claude Code setup inside those topics (plugins, global hooks, status line, skills, the
Monitor and Workflow tools). Konvolut would also carry a second code path.

**Gained:** no reliance on a setup Anthropic does not support, and an open-source agent program.
**Not gained:** model quality, since the model would still be DeepSeek; DeepSeek's own comparison table
puts Claude Code ahead of Codex and OpenCode as a harness for its model.

### Which parts of Konvolut are already program-neutral

The terminal layer, the launcher, the map state and layout, cards, visits, storage, the session
commands, the page, most of the server and of the desktop code, and the builders of the card texts
take any command and environment. The parts tied to Claude Code are `claude.py`, `sessions.py`,
`reader.py`, `migrate.py`, the hook plumbing and wording in `context.py`, and the migrate skill: a bit
less than half of the Python code.

## Still unverified

- whether an `apiKeyHelper` in the per-topic settings file is honoured and takes priority over the
  saved claude.ai login, and what happens when it prints nothing;
- whether the per-message hook text works on both models without a rejection and retry;
- whether an imported (seeded) session resumes on DeepSeek;
- the waiting, background and Esc marks, and the card coming back after compaction, on DeepSeek;
- whether DeepSeek offers token counting, and what it does with the effort levels "medium" and "xhigh";
- whether #104223 still affects DeepSeek;
- DeepSeek's outage history (its status page showed no events);
- any statement by Anthropic on account consequences of using non-Claude models (none found).

## Sources

DeepSeek (all undated unless noted, read 2026-11-29):

- Pricing: https://api-docs.deepseek.com/quick_start/pricing
- Changelog: https://api-docs.deepseek.com/updates
- News of 2026-09-10: https://api-docs.deepseek.com/news/news260910
- Rate limit: https://api-docs.deepseek.com/quick_start/rate_limit
- Anthropic API guide: https://api-docs.deepseek.com/guides/anthropic_api
- Claude Code guide: https://api-docs.deepseek.com/quick_start/agent_integrations/claude_code.md
- Older Claude Code guide (2026-05-02): https://raw.githubusercontent.com/deepseek-ai/awesome-deepseek-agent/main/docs/claude_code.md
- Codex setup: https://api-docs.deepseek.com/quick_start/agent_integrations/codex
- Privacy policy: https://cdn.deepseek.com/policies/en-US/deepseek-privacy-policy.html

Anthropic (undated pages unless noted):

- https://code.claude.com/docs/en/llm-gateway
- https://code.claude.com/docs/en/llm-gateway-connect
- https://code.claude.com/docs/en/llm-gateway-protocol
- https://code.claude.com/docs/en/feature-availability
- https://code.claude.com/docs/en/tools-reference
- https://code.claude.com/docs/en/data-usage
- https://code.claude.com/docs/en/model-config
- https://code.claude.com/docs/en/env-vars
- https://code.claude.com/docs/en/legal-and-compliance
- Commercial terms (effective 2025-06-17): https://www.anthropic.com/legal/commercial-terms
- Consumer terms (effective 2025-10-08): https://www.anthropic.com/legal/consumer-terms

Issues (date = opened): https://github.com/anthropics/claude-code/issues/ followed by the number:
63544 (2026-05-29), 63469 (2026-05-29), 62963 (2026-05-28), 65863 (2026-06-06), 68551 (2026-06-15), 69067
(2026-06-17), 84404 (2026-08-06), 84727 (2026-08-07), 92964 (2026-09-09), 94487 (2026-09-15), 95087
(2026-09-17), 101637 (2026-10-12), 103901 (2026-10-21), 104223 (2026-10-22), 110303 (2026-11-16).
Ollama: https://github.com/ollama/ollama/issues/19249 (2026-10-23).

Benchmarks:

- Terminal-Bench 4.0 (updated 2026-11-19): https://vals.ai/benchmarks/terminal-bench-4
- Terminal-Bench 2.1 (2026-10-01): https://vals.ai/benchmarks/terminal-bench-2-1
- DeepSeek V4.1 Flash model card (undated): https://deepinfra.com/deepseek-ai/DeepSeek-V4.1-Flash

Other agent programs (undated pages, read 2026-11-29):

- Qwen Code: https://github.com/QwenLM/qwen-code/blob/main/docs/users/features/hooks.md and
  https://github.com/QwenLM/qwen-code/blob/main/docs/users/configuration/model-providers.md
- Kimi Code CLI: https://github.com/MoonshotAI/kimi-code/blob/main/docs/en/customization/hooks.md
- Codex CLI hooks: https://developers.openai.com/codex/hooks
- OpenCode plugins: https://opencode.ai/docs/build/plugins/server.md
- DeepSeek Harness: https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/experimental/hooks-claude-code/README.md
- Crush: https://github.com/charmbracelet/crush/blob/main/docs/hooks/README.md
- Goose: https://github.com/aaif-goose/goose/blob/main/documentation/docs/guides/context-engineering/hooks.md
