"""What one run of one case leaves behind: the only thing the judge and the report ever look at."""
from dataclasses import asdict, dataclass, field

from lab.pricing import run_cost, usage_by_model


@dataclass
class Trace:
    case: dict                 # the case as it was run, placeholders such as {JOB_URL} filled in
    steps: list                # one entry per model call: {"tool_calls": [{"name", "input", "result", "is_error"}], ...}
    answer: str                # the final text the user would read
    before: str = ""           # the app's data before the run (job-agent: the tracker), for rules that compare
    after: str = ""            # ... and after it
    requests: list = field(default_factory=list)  # every model request: {"model", "input_tokens", "output_tokens"}
    extra: dict = field(default_factory=dict)     # target-specific facts a rule may need (baseline score, ...)

    @property
    def usage(self):
        return usage_by_model(self.requests)

    @property
    def cost(self):
        return run_cost(self.requests)

    def calls(self, name=None):
        """Every tool call in the run, in order, optionally only those of one tool."""
        return [c for s in self.steps for c in s.get("tool_calls", []) if name is None or c["name"] == name]

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**d)
