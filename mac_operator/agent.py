"""The Claude computer-use agent loop.

Sends the task + screenshots to Claude, receives tool calls, executes them on
the Mac via `Computer`, and feeds the results back until the task is done.
"""

from __future__ import annotations

from typing import Any, Callable

from anthropic import Anthropic

from .computer import Computer

BETA_FLAG = "computer-use-2025-11-24"
TOOL_TYPE = "computer_20251124"
DEFAULT_MODEL = "claude-sonnet-4-6"

SYSTEM_PROMPT = """\
You are Operator, an autonomous agent controlling a real macOS machine through \
screenshots and mouse/keyboard actions. This is a live system, so be deliberate.

Guidelines:
* macOS uses the Command key for shortcuts (Command+C, Command+Space for Spotlight, \
Command+Tab to switch apps) - not Ctrl.
* The fastest way to open an app is Spotlight: press Command+Space, type the app name, \
press Return.
* After each action, take a screenshot and verify the result before continuing. \
State explicitly: "I have verified step X..." If something looks wrong, recover before moving on.
* Prefer keyboard shortcuts over fiddly mouse interactions with dropdowns and scrollbars.
* For anything destructive or irreversible (deleting files, sending messages, purchases, \
submitting forms, accepting terms), describe what you are about to do and ask the user \
to confirm before doing it.
* When the task is complete, stop calling tools and give a short summary of what you did.
"""


# ANSI colors for readable terminal output.
class C:
    DIM = "\033[2m"
    BLUE = "\033[34m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    RED = "\033[31m"
    RESET = "\033[0m"


# Callback signature: (action_name, params) -> "approve" | "deny"
ApprovalFn = Callable[[str, dict[str, Any]], str]


class Agent:
    def __init__(
        self,
        *,
        model: str = DEFAULT_MODEL,
        max_steps: int = 40,
        max_tokens: int = 4096,
        approval_fn: ApprovalFn | None = None,
        api_key: str | None = None,
    ) -> None:
        self.client = Anthropic(api_key=api_key) if api_key else Anthropic()
        self.computer = Computer()
        self.model = model
        self.max_steps = max_steps
        self.max_tokens = max_tokens
        self.approval_fn = approval_fn

    def _tools(self) -> list[dict[str, Any]]:
        return [
            {
                "type": TOOL_TYPE,
                "name": "computer",
                "display_width_px": self.computer.target_w,
                "display_height_px": self.computer.target_h,
                "display_number": 1,
                "enable_zoom": True,
            }
        ]

    def run(self, task: str) -> str:
        messages: list[dict[str, Any]] = [{"role": "user", "content": task}]
        final_text = ""

        for step in range(1, self.max_steps + 1):
            print(f"{C.DIM}--- step {step}/{self.max_steps} ---{C.RESET}")
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=SYSTEM_PROMPT,
                tools=self._tools(),
                messages=messages,
                betas=[BETA_FLAG],
            )

            assistant_content: list[dict[str, Any]] = []
            tool_uses: list[Any] = []
            for block in response.content:
                if block.type == "text":
                    final_text = block.text
                    print(f"{C.BLUE}{block.text}{C.RESET}")
                    assistant_content.append({"type": "text", "text": block.text})
                elif block.type == "tool_use":
                    tool_uses.append(block)
                    assistant_content.append(
                        {
                            "type": "tool_use",
                            "id": block.id,
                            "name": block.name,
                            "input": block.input,
                        }
                    )

            messages.append({"role": "assistant", "content": assistant_content})

            if not tool_uses:
                print(f"{C.GREEN}Task finished.{C.RESET}")
                return final_text

            tool_results = [self._handle_tool_use(tu) for tu in tool_uses]
            messages.append({"role": "user", "content": tool_results})

        print(f"{C.YELLOW}Reached max steps ({self.max_steps}).{C.RESET}")
        return final_text

    def _handle_tool_use(self, tool_use: Any) -> dict[str, Any]:
        params = dict(tool_use.input)
        action = params.pop("action", "screenshot")
        coord = params.get("coordinate")
        loc = f" at {coord}" if coord else ""
        print(f"{C.YELLOW}> {action}{loc} {params if params else ''}{C.RESET}")

        if self.approval_fn and action not in ("screenshot", "cursor_position", "wait", "zoom"):
            if self.approval_fn(action, params) != "approve":
                return self._result_block(
                    tool_use.id, text="User denied this action.", is_error=True
                )

        result = self.computer.execute(action, params)
        return self._result_block(
            tool_use.id, text=result.text, image_b64=result.image_b64, is_error=result.is_error
        )

    @staticmethod
    def _result_block(
        tool_use_id: str,
        *,
        text: str | None = None,
        image_b64: str | None = None,
        is_error: bool = False,
    ) -> dict[str, Any]:
        content: list[dict[str, Any]] = []
        if image_b64:
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": image_b64,
                    },
                }
            )
        if text:
            content.append({"type": "text", "text": text})
        if not content:
            content.append({"type": "text", "text": "done"})
        return {
            "type": "tool_result",
            "tool_use_id": tool_use_id,
            "content": content,
            "is_error": is_error,
        }
