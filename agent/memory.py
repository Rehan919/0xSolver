"""
agent/memory.py
Manages the agent's conversation context.
Keeps a sliding window so we never exceed the model's context limit.
"""

from typing import List, Dict
from dataclasses import dataclass, field


@dataclass
class MemoryEntry:
    role: str         # "thought", "action", "observation", "system"
    content: str
    iteration: int


class AgentMemory:
    """
    Sliding-window context manager for the ReAct agent loop.
    Keeps the full history for logging but only sends the last N steps to the LLM.
    """

    def __init__(self, window_size: int = 8):
        self.window_size = window_size
        self._full_history: List[MemoryEntry] = []
        self.iteration: int = 0

    def add_thought(self, thought: str):
        self._full_history.append(MemoryEntry("thought", thought, self.iteration))

    def add_action(self, action: str, action_input: dict):
        import json
        content = f"ACTION: {action}\nACTION_INPUT: {json.dumps(action_input, indent=2)}"
        self._full_history.append(MemoryEntry("action", content, self.iteration))

    def add_observation(self, observation: str):
        # Cap observation length to avoid context bloat
        capped = observation[:4000] + "\n...[truncated]" if len(observation) > 4000 else observation
        self._full_history.append(MemoryEntry("observation", capped, self.iteration))
        self.iteration += 1

    def add_system(self, content: str):
        self._full_history.append(MemoryEntry("system", content, 0))

    def build_prompt_suffix(self) -> str:
        """
        Build the context string appended to the system prompt for each LLM call.
        Only includes the last window_size iterations to stay within token limits.
        """
        # Get entries from the last N iterations
        min_iter = max(0, self.iteration - self.window_size)
        recent = [e for e in self._full_history if e.iteration >= min_iter or e.role == "system"]

        parts = []
        for entry in recent:
            if entry.role == "thought":
                parts.append(f"THOUGHT: {entry.content}")
            elif entry.role == "action":
                parts.append(entry.content)
            elif entry.role == "observation":
                parts.append(f"OBSERVATION: {entry.content}")
            elif entry.role == "system":
                parts.append(f"[SYSTEM] {entry.content}")

        return "\n\n".join(parts)

    def get_full_trace(self) -> List[Dict]:
        """Return full history as list of dicts — used for logging/UI."""
        return [
            {"role": e.role, "content": e.content, "iteration": e.iteration}
            for e in self._full_history
        ]

    def token_estimate(self) -> int:
        """Rough token estimate (4 chars ≈ 1 token)."""
        total = sum(len(e.content) for e in self._full_history)
        return total // 4

    def reset(self):
        self._full_history.clear()
        self.iteration = 0
