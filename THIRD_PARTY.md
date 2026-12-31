# Reused code and contributions

Two MIT-licensed workshop repositories were the starting point:

- **SageMaker workshop:** https://github.com/rav94/sagemaker-ai-signal-to-action-workshop, copyright (c) 2026 Ravindu Fernando
- **Bedrock workshop:** https://github.com/Emojot-Inc/ai-signal-insight-action-workshop, copyright (c) 2026 Emojot Inc.

| File | Origin |
|---|---|
| `ml/serve.py`, `ml/requirements.txt` | Copied from the SageMaker workshop, with field and file names changed |
| `ml/train.py`, `ml/evaluate.py`, `Dockerfile`, `scripts/smoke_containers.sh` | Adapted from the SageMaker workshop |
| `pipeline/definition.py` | Job, condition and registration step structure adapted. The gate rules, Lambda mode and metadata are new |
| `infra/foundation.yaml`, `infra/serving.yaml` | Role policies and the endpoint tagging approach adapted. The combined stack, guardrail policy, app role and serverless mode are new |
| `scripts/deploy_approved.py`, `scripts/publish_images.sh`, `scripts/setup_aws.sh` | Approval checks, image push options and GitHub sign-in setup adapted and rewritten |
| `app/triage/clients.py` | The idea of a guarded Bedrock Converse call comes from the Bedrock workshop. The code, including the Gemini provider, is new |
| Everything else | New for this project |

New for this project: the card dispute use case, the synthetic disputes and scenario-level split, the release
criteria, the shared local and cloud gate, the bad-model drill, Lambda pipeline steps, serverless
serving, the masking, validation and fallback logic, the refusal checks for unauthenticated calls,
the scenario workflow, and the tests.

The code and documents were written with help from Claude, an AI assistant.

## Licence of both workshop repositories

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
