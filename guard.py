"""Synthetic shift handover auditor. Only the built-in fixtures are supported."""

import json, time, urllib.request, os, sys, getpass, webbrowser
from pathlib import Path
import sentry_sdk as sdk

ROOT = Path(__file__).resolve().parent
MODEL = "qwen2.5:1.5b"
CASES = [
    dict(
        shift="AM-07",
        owner=None,
        accepted=True,
        signature=False,
        open_items=3,
        assigned=1,
    ),
    dict(
        shift="PM-08",
        owner="Desk B",
        accepted=True,
        signature=True,
        open_items=2,
        assigned=2,
    ),
    dict(
        shift="AM-09",
        owner="Desk A",
        accepted=False,
        signature=False,
        open_items=1,
        assigned=0,
    ),
]
RULES = {
    "ownership": (
        "Missing shift owner",
        "Assign a desk lead before handover.",
        lambda x: not x["owner"],
    ),
    "receipt": (
        "Acceptance without signature",
        "Ask the receiving desk to confirm or reopen the handover.",
        lambda x: x["accepted"] and not x["signature"],
    ),
    "backlog": (
        "Unassigned follow-ups",
        "Assign each open item to a desk.",
        lambda x: x["assigned"] < x["open_items"],
    ),
}


def payload(row, mode):
    # The full export includes unrelated historical stock receipts.
    record = dict(
        row,
        archive=[
            dict(batch=i, desk="Archive", event="Stationery received", status="closed")
            for i in range(20)
        ],
    )
    return json.dumps(record if mode == "full" else row, separators=(",", ":"))


def chat(prompt, choices):
    data = dict(
        model=MODEL,
        stream=False,
        options=dict(temperature=0, seed=7, num_ctx=4096),
        messages=[dict(role="user", content=prompt)],
        format=dict(
            type="object",
            properties=dict(choice=dict(type="string", enum=choices)),
            required=["choice"],
            additionalProperties=False,
        ),
    )
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        json.dumps(data).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
        req, timeout=180
    ) as f:
        result = json.load(f)
    choice = json.loads(result["message"]["content"])["choice"]
    if choice not in choices:
        raise ValueError("Unexpected tool or priority")
    usage = [result["prompt_eval_count"], result["eval_count"]]
    if any(type(n) != int or n < 0 for n in usage):
        raise ValueError("Missing token usage")
    return choice, *usage


def attrs(span, kind, extra):
    for k, v in {
        "operation.name": kind,
        "agent.name": "ClinicGuard",
        "provider.name": "ollama",
        **extra,
    }.items():
        span.set_data("gen_ai." + k, v)


def audit(row, mode, call=chat):
    record = payload(row, mode)
    events = []
    start = time.perf_counter()
    with sdk.start_transaction(name="shift.review", op="task") as tx:
        tx.set_tag("variant", mode)
        tx.set_tag("fixture", row["shift"])
        with tx.start_child(
            op="gen_ai.invoke_agent", name="invoke_agent ClinicGuard"
        ) as agent:
            attrs(agent, "invoke_agent", {})
            agent.set_data("audit.record_bytes", len(record.encode()))

            def ask(task, options):
                t = time.perf_counter()
                with agent.start_child(op="gen_ai.chat", name="chat " + MODEL) as span:
                    attrs(span, "chat", {"request.model": MODEL})
                    choice, inp, out = call(
                        task + " Return JSON with choice from " + json.dumps(options),
                        options,
                    )
                    attrs(
                        span,
                        "chat",
                        {
                            "response.model": MODEL,
                            "usage.input_tokens": inp,
                            "usage.output_tokens": out,
                            "usage.total_tokens": inp + out,
                        },
                    )
                    events.append(
                        dict(
                            name="chat",
                            ms=round((time.perf_counter() - t) * 1000, 3),
                            input=inp,
                            output=out,
                            choice=choice,
                        )
                    )
                    return choice

            first = ask(
                "Select the first check most likely to fail. Ownership checks owner, receipt checks accepted without signature, backlog checks assigned below open_items. Current shift: "
                + record,
                list(RULES),
            )
            failed = []
            for key in [first] + [k for k in RULES if k != first]:
                t = time.perf_counter()
                with agent.start_child(
                    op="gen_ai.execute_tool", name="execute_tool " + key
                ) as tool:
                    attrs(
                        tool,
                        "execute_tool",
                        {"tool.name": key, "tool.type": "function"},
                    )
                    gap = RULES[key][2](row)
                    tool.set_data("audit.gap", gap)
                    events.append(
                        dict(
                            name=key,
                            ms=round((time.perf_counter() - t) * 1000, 3),
                            gap=gap,
                        )
                    )
                    if gap:
                        failed.append(key)
            failed.sort()
            priority = ask(
                "Pick the most urgent confirmed administrative gap. Prefer ownership when missing. Findings: "
                + json.dumps(failed),
                failed or ["clear"],
            )
            agent.set_data("audit.gaps", len(failed))
            agent.set_data("audit.priority", priority)
    return dict(
        shift=row["shift"],
        mode=mode,
        trace=tx.trace_id,
        events=events,
        failed=failed,
        priority=priority,
        ms=round((time.perf_counter() - start) * 1000, 2),
        input=sum(e.get("input", 0) for e in events),
        output=sum(e.get("output", 0) for e in events),
    )


def build(runs, enabled):
    data = dict(
        cases=CASES,
        rules={k: v[:2] for k, v in RULES.items()},
        runs=runs,
        enabled=enabled,
        sizes=[
            [len(payload(x, m).encode()) for m in ["full", "compact"]] for x in CASES
        ],
    )
    page = (
        (ROOT / "template.html")
        .read_text(encoding="utf8")
        .replace("__DATA__", json.dumps(data).replace("<", r"\u003c"))
    )
    path = ROOT / ("Results.html" if runs else "ClinicGuard.html")
    path.write_text(page, encoding="utf8")
    return path


def main():
    if "--preview" in sys.argv:
        print(build([], False))
        return
    enabled = "--sentry" in sys.argv
    dsn = (
        getpass.getpass("Paste your Sentry project DSN here (hidden): ").strip()
        if enabled
        else ""
    )
    if enabled and not dsn.startswith("https://"):
        raise ValueError("Use an HTTPS project DSN")
    sdk.init(
        dsn=dsn,
        default_integrations=False,
        send_default_pii=False,
        traces_sample_rate=1.0,
        environment="synthetic",
        server_name="clinicguard",
        send_client_reports=False,
    )
    print("Warming local model...")
    chat("Return choice ready.", ["ready"])
    runs = []
    for i, row in enumerate(CASES):
        for mode in (["full", "compact"] if i % 2 == 0 else ["compact", "full"]):
            print(row["shift"], mode, flush=True)
            runs.append(audit(row, mode))
            (ROOT / "runs.json").write_text(json.dumps(runs, indent=2))
            print(runs[-1]["trace"])
    sdk.flush(timeout=15)
    path = build(runs, enabled)
    print(path)
    webbrowser.open(path.as_uri())


if __name__ == "__main__":
    main()
