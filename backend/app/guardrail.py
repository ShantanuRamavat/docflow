"""Final guardrail, applied in code after the agent: it can never approve a request that broke a hard rule."""

from app.checks import Check


def apply_guardrail(agent_decision: str, checks: list[Check]) -> tuple[str, bool, str | None]:
    fails = [c for c in checks if c.status == "fail"]
    if agent_decision != "approve" or not fails:
        return agent_decision, False, None
    target = "reject" if any(c.action_if_failed == "reject" for c in fails) else "needs_info"
    names = ", ".join(c.name for c in fails)
    return target, True, f"Agent said approve, but hard checks failed ({names}); changed to {target}."
