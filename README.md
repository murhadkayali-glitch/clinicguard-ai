# ClinicGuard AI

Can a smaller handover record save tokens while keeping every administrative check? I tested three fictional shifts with Qwen2.5 1.5B running locally on Ollama and measured the runs with Sentry Agent Tracing.

**[Watch the 36-second demo](https://raw.githubusercontent.com/murhadkayali-glitch/clinicguard-ai/main/ClinicGuard_Demo.mp4)** · [Full trace](ClinicGuard_Full_AM07.jpg) · [Compact trace](ClinicGuard_Compact_AM07.jpg)

## Try the demo

Download the repository ZIP, extract it and open ClinicGuard.html in a browser. No sign-in is needed. Try “Simulate corrections” on AM-07 and switch shifts. This offline preview runs rules and shows record bytes. The video also shows the live Sentry results.

## Run the agent

Use Python 3.12 in a fresh virtual environment and start [Ollama](https://ollama.com/download). Run these commands from the extracted folder.

```sh
python -m pip install -r requirements.txt
python -m unittest -v
ollama pull qwen2.5:1.5b
python guard.py
```

The tests use a stub model and in-memory transport. The live runner warms the local model and writes runs.json and Results.html. Archive those files before repeating.

To send six synthetic traces to **your own** Sentry project, run `python guard.py --sentry` and enter the HTTPS project DSN at the hidden prompt. The runner omits prompts and records timings, usage, check results and fixture labels. Verify the trace IDs under Agents. Keep credentials and generated reports private. Use only fictional records. This prototype does not provide medical advice.

## What the traces showed

One model call chooses the first tool. Python always checks ownership, receipt consistency and follow-up coverage. A second call ranks confirmed findings. The compact version excludes 20 closed stationery receipts before the first call.

| Shift | Input tokens, full → compact | Sentry agent duration, ms |
| --- | ---: | ---: |
| AM-07 | 545 → 172 | 353.26 → 313.82 |
| PM-08 | 530 → 157 | 299.42 → 229.54 |
| AM-09 | 534 → 161 | 326.94 → 252.84 |

Six observations on one machine. Run order was reversed for PM-08. Caching and system load can affect latency. The three pairs do not establish accuracy or general performance. Local inference incurred no metered API charge. Energy costs were unmeasured.

![Six runs in Sentry](ClinicGuard_Sentry_6.jpg)

Built by Ahmad Kayali with AI assistance for coding, tests, analysis and writing. Uses [Sentry Python SDK](https://github.com/getsentry/sentry-python), [Ollama](https://github.com/ollama/ollama) and [Qwen2.5](https://ollama.com/library/qwen2.5:1.5b). No weights are bundled.
