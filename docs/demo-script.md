# Demo script, under 5 minutes

Before you record: complete steps 1 to 9 in [aws-steps.md](aws-steps.md), open CloudShell in the repository folder, and make the text larger.
Run each command once beforehand, because the first call to a sleeping serverless endpoint is slow. Do not show billing pages or keys. Enter the Gemini key (step 9 in the AWS steps) before you start recording.

| Time | Show | Say |
|---|---|---|
| 0:00 | The architecture picture in the README | What the card team needs, and what each of the two models does |
| 0:30 | [Workflow 2 summary](https://github.com/pas08/bank-dispute-triage/actions/runs/52982889033) | The pipeline trains, evaluates and registers only a model that passes the limits |
| 0:55 | [The degraded run](https://github.com/pas08/bank-dispute-triage/actions/runs/52988451374) | The bad model was rejected and never registered |
| 1:15 | `python3 scripts/releases.py list` | A person approved this version. The pipeline cannot approve its own model |
| 1:35 | [The blocked run](https://github.com/pas08/bank-dispute-triage/actions/runs/52989382563), then the [workflow 3 summary](https://github.com/pas08/bank-dispute-triage/actions/runs/52991263199) | Before approval, the deployment was refused. After approval, a separate workflow deployed that version and verified it |
| 1:55 | `python3 scripts/verify_endpoint.py` | A signed call works and returns the approved release. An unsigned call is refused |
| 2:25 | `PYTHONPATH=app python3 -m triage run events/card-fraud.json` | Point to `textSentToModels`: the personal details are masked. Then show the team and the case summary |
| 3:15 | `PYTHONPATH=app python3 -m triage run events/atm-cash.json --simulate unsafe-output` | The answer asks for a PIN, so it is withheld and a person reviews the dispute |
| 3:45 | `PYTHONPATH=app python3 -m triage run events/card-fraud.json --simulate model-outage` | The language model cannot be reached, so the dispute keeps its predicted team and gets a safe template note |
| 4:15 | [Workflow 4 summary](https://github.com/pas08/bank-dispute-triage/actions/runs/52995298569) | All scenarios. The last row shows the live guardrail blocking an attack and an unsafe answer, and passing a harmless one |
| 4:35 | The rollback section of the technical note | How to return to the previous approved version and verify it |
