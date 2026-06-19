# Operator

A **macOS computer-use AI agent**. It takes a natural-language task, looks at your
screen via screenshots, and drives the mouse and keyboard to get it done — powered
by [Claude's computer-use tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).

```
your task ──▶ screenshot ──▶ Claude decides an action ──▶ Operator clicks/types ──▶ repeat
```

> ⚠️ **This controls your real Mac.** The agent can click, type, and open apps on
> your behalf. Run it with confirmations on (the default), watch what it does, and
> keep a hand near the mouse — moving the pointer to any screen corner aborts
> instantly (PyAutoGUI fail-safe).

## How it works

| Piece | File | Role |
|-------|------|------|
| Brain | Anthropic API | Claude `claude-sonnet-4-6` with the `computer_20251124` tool decides each action |
| Eyes | `mac_operator/computer.py` | `screencapture` grabs the screen, downscaled to ≤1280×800 for the model |
| Hands | `mac_operator/computer.py` | PyAutoGUI synthesizes clicks, typing, scrolls, key combos |
| Loop | `mac_operator/agent.py` | Sends screenshots, runs returned actions, feeds results back |
| CLI | `mac_operator/__main__.py` | Arg parsing, per-action approval prompts, fail-safe countdown |

Coordinates are scaled between the screenshot Claude sees and your display's
logical points, so it works correctly on Retina screens.

## Setup

1. **Install dependencies** (Python 3.10+):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. **Add your API key:**

```bash
cp .env.example .env
# edit .env and set ANTHROPIC_API_KEY=sk-ant-...
```

3. **Grant macOS permissions** (required, one-time). Open
   **System Settings → Privacy & Security** and add your terminal app (Terminal,
   iTerm, or the Cursor app) under **both**:
   - **Screen Recording** — so it can take screenshots
   - **Accessibility** — so it can control the mouse and keyboard

   Quit and reopen the terminal after granting these.

## Usage

```bash
# Interactive approval before each action (recommended)
python -m mac_operator "open Safari and search for today's weather"

# Prompt for the task instead of passing it on the command line
python -m mac_operator

# Run unattended (auto-approves every action — riskier)
python -m mac_operator -y "create a new note titled Groceries"
# Or set OPERATOR_AUTO_APPROVE=true in .env to skip prompts by default

# Options
python -m mac_operator --model claude-opus-4-8 --max-steps 60 "..."
```

When a task starts you get a 3-second countdown to switch to the screen you want
controlled. With approvals on, each non-trivial action waits for you to press
Enter (or `n` to deny, `q` to quit).

## Safety notes

- Keep approvals **on** until you trust a given workflow.
- Claude is told to ask before destructive/irreversible actions (deleting files,
  sending messages, purchases, submitting forms).
- Beware **prompt injection**: text on a webpage or in an image can try to hijack
  the agent. Don't point it at untrusted content while logged into sensitive accounts.
- For real safety, run the agent inside a **macOS VM** (e.g. [Tart](https://tart.run)
  on Apple Silicon) so it can't touch your primary environment. The code is
  unchanged — just run it inside the VM.

## Extending

- **Swap the model/provider:** the agent only depends on the computer-use tool
  contract. Point `--model` at any computer-use-capable Claude model, or adapt
  `agent.py` to OpenAI's `computer-use-preview`.
- **Add tools:** Claude also supports `bash` and `text_editor` tools in the same
  loop. They're omitted here because running shell commands on the host is risky;
  add them in `Agent._tools()` if you sandbox first.
