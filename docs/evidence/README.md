# Evidence

| Rubric item | Evidence |
|---|---|
| Automated cloud ML pipeline | [Workflow 2 run](https://github.com/pas08/bank-dispute-triage/actions/runs/52982889033): the SageMaker pipeline trained, evaluated and registered version 1 |
| Registration gate and failure test | [Local test output](local-gate-test.txt), [cloud run with a degraded model](https://github.com/pas08/bank-dispute-triage/actions/runs/52988451374): rejected by the gate, nothing registered |
| Registry, versioning and approval | [approval of version 1](registry-approved.png), [deployment of the unapproved version](https://github.com/pas08/bank-dispute-triage/actions/runs/52989382563): blocked, so this run fails on purpose |
| Separate CI/CD deployment | [Workflow 3 run](https://github.com/pas08/bank-dispute-triage/actions/runs/52991263199): approved version 1 deployed by a separate workflow |
| Authenticated inference and verification | [The same run](https://github.com/pas08/bank-dispute-triage/actions/runs/52991263199): a signed call returned release v1, unsigned and made-up credentials got HTTP 403 |
| Rollback strategy | [Technical note](../technical-note.pdf) |
| Foundation model, validation, privacy, safety and failures | [Final workflow 4 run](https://github.com/pas08/bank-dispute-triage/actions/runs/52995298569): 10 of 10 checks passed with live Gemini, SageMaker and Bedrock Guardrails. [The first run](https://github.com/pas08/bank-dispute-triage/actions/runs/52992794649) passed 9 of 10 checks: a guardrail topic blocked a harmless fraud summary. Narrower wording did not help, so fixed patterns replaced the topic |
| Demonstration | `demo.mp4`, uploaded to Moodle |
