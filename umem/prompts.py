"""One policy-independent prompt, containing only public numerical data."""

from dataclasses import dataclass
import hashlib

from .contracts import MemoryBank, Query, Selection, integer
from .retrieval import canonical_selection

PROMPT_VERSION = "regagent-prompt-v1"


@dataclass(frozen=True, slots=True)
class RenderedPrompt:
    text: str
    selection: Selection
    version: str = PROMPT_VERSION

    @property
    def sha256(self):
        return hashlib.sha256(self.text.encode()).hexdigest()


def render_prompt(query: Query, bank: MemoryBank, selection: Selection, *, input_decimals: int,
                  retrieval_count: int = 6, allow_no_memory: bool = False) -> RenderedPrompt:
    integer(input_decimals)
    integer(retrieval_count, 1)
    if input_decimals > 12:
        raise ValueError("Unsupported input precision")
    if len(selection.entries) != retrieval_count and not (allow_no_memory and not selection.entries):
        raise ValueError("Unexpected demonstration count")
    ordered = canonical_selection(query, bank, selection)
    examples = {memory.memory_id: memory for memory in bank.entries}

    def display(values):
        if any(float(f"{v:.{input_decimals}f}") != v for v in values):
            raise ValueError("Prompt precision would change numerical inputs")
        return "[" + ", ".join(f"{v:.{input_decimals}f}" for v in values) + "]"

    lines = ["Predict the output of a fixed linear mapping from the numerical examples below.",
             "Some example outputs may be inaccurate. Infer the mapping as well as you can.",
             "Return exactly one finite number, with no explanation or formatting.", "", "Examples:"]
    for item in ordered.entries:
        memory = examples[item.memory_id]
        lines.append(f"input={display(memory.features)} output={memory.stored_output:.17g}")
    if not ordered.entries:
        lines.append("(none)")
    lines.extend(["", f"Query input={display(query.features)}", "Output:"])
    return RenderedPrompt("\n".join(lines), ordered)
