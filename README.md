# Brave Connector

A local [MCP](https://modelcontextprotocol.io) server that lets Claude work in
**your own browser**: read job postings, fill application forms and attach your
CV, using the sessions you are already logged into. Built for job hunting with a
human in the loop: **nothing gets submitted without your explicit approval.**

It also keeps a tiny job tracker, so the agent can explore 20 or 30 postings,
score them, and show you a ranking before you decide where to apply.

## Why

Browser agents that drive a fresh, logged-out browser hit login walls, and
agents that drive your real browser with no limits are scary. Brave Connector
sits in between: it drives a separate browser profile where you log in once, and every risky
action is blocked **in code**, not just discouraged in a prompt.

## Guardrails

| Rule | Enforced by |
|---|---|
| Opens, reads, fills and closes tabs only on `allowed_domains` | every browser tool |
| Any other site needs a one time code that only **you** receive | `browser_request_site` |
| `blocked_domains` (banks, payments, identity providers) never open, not even with a code | every browser tool |
| Tabs on other sites (mail, bank, chats) show only their domain | `browser_status` |
| Never types passwords, one time codes or card data; logins, CAPTCHAs and 2FA stay with you | `browser_fill`, `browser_key` |
| Never reads CAPTCHA frames or frames of sites outside the list | every tab tool |
| Files can only be attached from `attach_dirs` | `browser_attach` |
| Submit, Apply, Accept, Pay... buttons, and Enter inside a form, require `confirmed_by_user=True` | `browser_click`, `browser_click_text`, `browser_key` |
| Refuses to submit while an unreviewed pre-filled cover letter is on the form | every tool that can submit |
| At most `max_tabs_per_chat` tabs per chat and `max_tabs_total` overall | `browser_open` |
| A chat cannot read, fill or close another chat's tabs | every tab tool |
| Per-site pace: gap between page loads and a daily cap (LinkedIn, Indeed defaults) | `browser_open` |
| Random delays between actions, human pace | all actions |

`confirmed_by_user` is a contract with the model: it must only set it after you
say yes in the chat. Your MCP client's own tool approval prompts add a second layer.

## How it works

```mermaid
flowchart LR
    U[You] <-->|chat, approvals| C[Claude]
    C <-->|MCP stdio| S[Brave Connector]
    S <-->|CDP :9222| B[Connector Brave profile]
    S -->|page.js| B
    S --> R[(tabs.json: owners)]
    S --> D[(SQLite job tracker)]
```

The server uses Playwright's `connect_over_cdp` against a Brave started with a
dedicated profile and the debugging port. If the port does not answer, the server
starts that browser itself (`auto_launch`) and waits for it, so a closed browser is no
longer a dead end. Every failure reaches the model with its cause, and
`browser_diagnose` explains what is wrong (browser closed, port taken, profile open
without the port, server code changed without a restart). On Windows the browser starts
outside the server's process tree, so closing the MCP client does not kill it.

Pages are read as text and form fields as a compact list (`f1`, `f2`...), which is far
cheaper in tokens than screenshots.

## Reading real forms

Job boards rarely use plain HTML controls. `page.js` runs inside the page and deals with
the patterns that made earlier versions miss things:

- **Yes/No questions.** Radios drawn as 0x0 pixels, with an empty label and the answer in
  a sibling element, are listed with their question and their option text.
  `browser_fill` answers them with `"Yes"` or `"No"`.
- **File uploads.** `browser_attach` takes the visible "Upload resume" button and finds
  the hidden input behind it, or catches the file chooser if the input is created on
  click. Then it checks the page: a rejected upload or a session that expired halfway is
  reported as a failure, not as "attached".
- **Widgets.** Open Shadow DOM, frames of allowed sites, elements that are clickable only
  through JavaScript, and icon buttons with no text.
- **Suggestion lists.** `browser_pick` types, waits for the list to settle and picks the
  only match; with several candidates it returns them instead of guessing.
- **Redraws.** A ref stays with its element. If the page rebuilds it, the server looks for
  the only element with the same type, label and question.
- **Side effects.** Filling a field reports the other fields the page changed on its own.

Tried on real applications on LinkedIn and Indeed. Sites change their markup, so when
something is missing, compare `browser_fields` with `browser_screenshot`.

## Any site, with your authorization

The allowed list covers job boards, but sometimes a company has its own careers
portal. For those the server uses a one time code, delivered **out of band**:

1. Claude calls `browser_request_site` with the domain and a one line reason.
2. A 6 digit code reaches you on Telegram (or in a Windows message box if
   Telegram is not configured). **The code is never returned to Claude**, so it
   cannot authorize itself, and a malicious page cannot either.
3. If you agree, type the code in the chat. Claude calls `browser_authorize_site`.
4. The domain and its subdomains open for 2 hours by default (8 at most), or
   until you revoke it.

| Property | Value |
|---|---|
| Code lifetime | 5 minutes |
| Attempts | 3, then the request is cancelled |
| Stored | only a salted SHA-256 hash, never the code |
| Grant lifetime | 120 min default, 480 max, shared by every chat through `data/grants.json` |
| Audit log | `data/authorizations.log`: request, grant, wrong code, revoke (no codes) |
| Never authorizable | `blocked_domains` in `config.yaml` |

Every other guardrail still applies on authorized sites: no passwords, and
submit buttons need your explicit yes.

## Several chats at once

Each MCP client process runs its own server, and they all share one browser. To
keep parallel chats (or the threads a project splits into) from stepping on each
other, and to keep RAM in check:

- Every tab gets an owner, the `chat` name the model passes, stored in
  `data/tabs.json` with a lock file. Other chats get a clear refusal instead of
  silently navigating someone else's tab, and a chat gets its own tabs back after
  the server restarts. Use a different name per chat.
- Only one process starts the browser; the others wait for it.
- Tabs have a stable 6 character id (`browser_open` returns it), because indexes
  shift when other chats open or close tabs.
- An owner that stops using a tab for `release_tab_min` minutes loses it; tabs the
  server opened are then closed.
- `max_tabs_per_chat` and `max_tabs_total` cap memory. A half filled form is never
  closed to make room. Also, the whole connector
  browser closes after `close_browser_idle_min` idle minutes. It starts again on
  the next call, with the same logins.
- Site grants and per-site pace counters are shared too, so a code typed in one
  chat works in all of them and parallel chats do not hammer LinkedIn together.

## Handing over to you

CAPTCHAs, passwords and 2FA codes stay with you. `browser_ask_human` reserves the
tab (nobody closes it, the browser is not shut down), sends you a Telegram notice
with the link and queues it in `browser_handoffs`. Once you say you are done, the
model resolves it and carries on in the same tab.

## Tools

**Browser**

| Tool | What it does |
|---|---|
| `browser_status` | Check the connection (starts the browser if needed) and list tabs with id and owner |
| `browser_diagnose` | Explain why the connector fails, without touching anything |
| `browser_open` | Open a URL, optionally reusing a tab |
| `browser_read` | Visible text of a tab, optionally with the value of every field |
| `browser_fields` | Form fields, buttons and links with short refs; can filter and paginate |
| `browser_fill` | Type into a field, pick a dropdown option, answer a Yes/No question or set a checkbox |
| `browser_pick` | Pick from a list that opens on typing or clicking (skills, city, calendar) |
| `browser_attach` | Attach a CV or cover letter and check that the page took it |
| `browser_click` | Click, with a lock on submit buttons; can return the next page's fields |
| `browser_click_text` | Click by visible text, same lock |
| `browser_key` | Press Enter, Tab, Escape or arrows, same lock |
| `browser_scroll` | Scroll the page, a list or a dialog, or go straight to a text |
| `browser_wait` | Wait for a text to appear or go away |
| `browser_screenshot` | Screenshot of a tab |
| `browser_close` | Close one of your tabs, or all of them |
| `browser_quit` | Close your tabs and, optionally, the connector browser |
| `browser_sessions` | Which allowed sites are logged in (cookie names only) |
| `browser_ask_human` | Hand a tab to you for a CAPTCHA or login, with a Telegram notice |
| `browser_handoffs` | List pending handoffs or mark one done |
| `browser_sites` | Allowed, temporarily authorized and blocked domains |
| `browser_request_site` | Ask for access to a domain outside the list (sends you a code) |
| `browser_authorize_site` | Unlock that domain with the code you typed in the chat |
| `browser_revoke_site` | Remove a temporary authorization, or all of them |

**Job tracker**

| Tool | What it does |
|---|---|
| `job_save` | Save a posting card with a 0 to 100 fit score and a one line reason |
| `job_ranking` | Compact ranking by score, per session or overall |
| `job_detail` | Full card with URL, requirements and skill gaps |
| `job_status` | `candidate`, `shortlisted`, `queued`, `discarded` or `applied` |

A typical session: *"Explore data science roles on Indeed and LinkedIn, save 20
cards and show me the top 5."* Then: *"Apply to 2 and 4."* The agent fills the
forms, shows you what it entered, and waits for your yes before submitting.

## Setup

Requires Python 3.11+, a Chromium browser (Brave, Chrome, Edge) and an MCP
client such as Claude Desktop.

```bash
git clone https://github.com/JalilSynth/brave-connector-mcp.git
cd brave-connector-mcp
python -m venv venv
venv\Scripts\activate          # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
copy config.example.yaml config.yaml   # macOS/Linux: cp
copy .env.example .env                 # optional, for Telegram codes
```

1. Edit `config.yaml`: allowed and blocked domains (add your bank) and the folder
   with your CVs. Optionally put a Telegram bot token and your chat id in `.env`
   (create the bot with @BotFather, get your id from @userinfobot).
2. Nothing to start by hand: the first tool call opens a separate Brave with the
   profile in `profile_dir` and the debugging port. Log in to your job boards once
   in that window. (`start-brave.bat` does the same by hand.)
3. Add the server to your client. For Claude Desktop on Windows, merge
   `claude_desktop_config.example.json` (with your paths) into
   `%APPDATA%\Claude\claude_desktop_config.json`, then fully quit and reopen Claude.
4. Ask Claude: *"Check browser_status."* If something fails: *"Run browser_diagnose."*

## Tests

```bash
python -m unittest test_authorization test_server   # rules, no browser
python test_browser.py                              # local pages in a throwaway browser
python test_processes.py                            # several servers at once, and a killed client
```

The last two open their own Brave on another port with a temporary profile, so they never
touch the connector browser.

## Security notes

- The debugging port gives full control of that browser profile to anything
  running on your machine. Only open it while you use the tool, and never expose
  it to your network.
- The connector uses its own browser profile: keep only your job board logins there.
- Some job boards forbid automation in their terms. Keep a human pace and review
  every application; use is your responsibility.

## Part of JobCopilot

This server came out of JobCopilot, my personal job search system (Telegram bot,
AI-tailored CVs and an application log). The connector works on its own.

## License

MIT
