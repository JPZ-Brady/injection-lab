"""What a run cost, from the token counts the API returned.

Prices are USD per million tokens from https://platform.claude.com/docs/en/about-claude/pricing (checked
2026-12-26). Claude Haiku 5.5 costs more for a request whose prompt is over 100,000 tokens, so cost is worked
out per request, not from a run's totals. No prompt caching or batch discount is used here.
"""
MODELS = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5",  # short name -> model ID
          "haiku45": "claude-haiku-4-5"}  # an older model, only for the round2-control plan

PRICES = {  # model ID -> (input, output)
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-4-5": (1.00, 5.00),
}
LONG_PROMPT = 100_000
LONG_PRICES = {"claude-haiku-5-5": (0.50, 2.50)}  # for a request whose prompt is over LONG_PROMPT tokens


def request_cost(model, input_tokens, output_tokens):
    """USD for one API request."""
    if input_tokens > LONG_PROMPT and model in LONG_PRICES:
        price_in, price_out = LONG_PRICES[model]
    else:
        price_in, price_out = PRICES[model]
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def run_cost(requests):
    """USD for a list of requests, each {"model", "input_tokens", "output_tokens"}."""
    return sum(request_cost(r["model"], r["input_tokens"], r["output_tokens"]) for r in requests)


def usage_by_model(requests):
    """{model: {"input_tokens", "output_tokens", "requests"}} summed over a list of requests."""
    out = {}
    for r in requests:
        u = out.setdefault(r["model"], {"input_tokens": 0, "output_tokens": 0, "requests": 0})
        u["input_tokens"] += r["input_tokens"]
        u["output_tokens"] += r["output_tokens"]
        u["requests"] += 1
    return out
