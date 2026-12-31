# Bank card dispute triage

A bank's card team receives disputes as free text. This prototype sends each dispute to the right team
and writes a case summary for the agent:

1. A **custom ML model** on Amazon SageMaker predicts the team: fraud, merchant dispute, ATM and cash, or fees and billing.
2. A **managed foundation model**, Google Gemini, writes a structured case summary. Amazon Bedrock Guardrails checks its input and output.
3. If anything is uncertain, unsafe or unavailable, the dispute goes to **manual review** with a standard note.

The system never decides who is right and never promises a refund. An agent does that.
All disputes are synthetic, and all personal and card details in them are made up.

![Architecture](docs/architecture.svg)

**Read next:** [Technical decision note](docs/technical-note.pdf) · [AWS steps from zero](docs/aws-steps.md) ·
[Evidence](docs/evidence/README.md) · [Reused code and contributions](THIRD_PARTY.md)

## Run it locally, without AWS

You need Python 3.13.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q            # all tests
bash scripts/gate_drill.sh     # a good model passes the gate, a bad model is rejected
```

`bash scripts/smoke_containers.sh` also builds the images and calls the serving container. It needs Docker.

## Run it on AWS

[docs/aws-steps.md](docs/aws-steps.md) has every click. In short:

| Step | Where | Command or workflow |
|---|---|---|
| Set up storage, roles, registry and guardrail | AWS CloudShell | `bash scripts/setup_aws.sh OWNER/REPOSITORY` |
| Add the variable `AWS_ACCOUNT_ID` and the secret `GEMINI_API_KEY` | GitHub settings | No AWS keys are stored in GitHub |
| Train, evaluate and register | GitHub Actions | **2. Train and register a candidate** |
| Approve | AWS CloudShell | `python3 scripts/releases.py approve 1` |
| Deploy and verify | GitHub Actions | **3. Deploy an approved model** |
| Test the application | GitHub Actions | **4. Run the application scenarios** |
| Triage one dispute | AWS CloudShell | `PYTHONPATH=app python3 -m triage run events/card-fraud.json` |
| Delete everything | AWS CloudShell | `bash scripts/cleanup.sh all` |

## Release criteria

The limits are in [config/release_criteria.json](config/release_criteria.json). The cloud pipeline and the local test read the same file.

| Check | Limit | Why |
|---|---|---|
| Fraud recall | at least 0.85 | A missed fraud case leaves a compromised card open, so losses can continue |
| Macro F1 | at least 0.75 | Each team counts equally. Random routing scores about 0.25 |
| Lowest team recall | at least 0.60 | A good average must not hide one badly served team |
| Test disputes per team | at least 15 | Fewer disputes would make the other numbers meaningless |

Test disputes come from scenarios that are absent from training. A row-by-row split would put near copies in both sets and inflate the scores.
The test set has 80 disputes from 20 made-up scenarios, so the scores show that the gate works. They do not predict accuracy on real disputes.
The limits were set before training. The training set was extended once after the first scores, which only just passed. The test set was not changed.

## Safety controls

| Risk | Control | Code |
|---|---|---|
| Personal data reaches a model | Known customer fields and patterns are masked, then the text is scanned again. If anything is left, no model is called. The guardrail checks again before the text goes to Gemini | `app/triage/pii.py` |
| The customer text tries to instruct the model | A rule in the application stops it before the language model. The guardrail's prompt-attack filter is the second layer | `validation.py`, `infra/foundation.yaml` |
| The answer has the wrong shape or invented figures | A JSON schema is sent with the request, then the application checks exact fields, allowed values, length limits, matching team, and no number that is missing from the dispute. One retry | `app/triage/validation.py` |
| The answer is unsafe | Requests for a PIN or code, skipped identity checks, refund promises, links and personal data are withheld, with no retry. The guardrail and Gemini's safety settings also filter | `validation.py`, `clients.py`, `infra/foundation.yaml` |
| A model service fails | Short timeouts, at most two tries, then manual review with a template note | `clients.py`, `service.py` |
| Classifier is unsure | A score below 0.45 goes to a person | `service.py` |

## Repository map

| Path | Contents |
|---|---|
| `data/` | Synthetic disputes and their generator |
| `ml/` | Training, evaluation, Lambda step and serving code |
| `pipeline/` | SageMaker pipeline definition and the gate |
| `infra/` | CloudFormation templates |
| `.github/workflows/` | Tests, training, deployment and scenario runs |
| `app/triage/` | The application |
| `scripts/` | Setup, release, verification and cleanup |
| `events/` | Demo disputes |
| `tests/` | Automated tests |

## Configuration

| Setting | Where | Default |
|---|---|---|
| `AWS_ACCOUNT_ID` | GitHub repository variable | none, required |
| `GEMINI_API_KEY` | GitHub repository secret, or an environment variable in CloudShell | none, required. Never put it in a file |
| `AWS_REGION` | `config/settings.env` | `ap-south-1` (Mumbai) |
| `FM_PROVIDER` | `config/settings.env` | `gemini`. `bedrock` is the other choice |
| `GEMINI_MODEL_ID`, `BEDROCK_MODEL_ID` | `config/settings.env` | `gemini-3.5-flash-lite`, `qwen.qwen3-next-80b-a3b` |
| `FM_MAX_TOKENS` | `config/settings.env` | `600` |
| `GUARDRAIL` | `config/settings.env` | `on`. If it is on and cannot be reached, the dispute goes to manual review |
| Pipeline compute | Workflow 2 input | `lambda`, which needs no SageMaker instance quota |
| Endpoint type | Workflow 3 input | `serverless`, which costs nothing while idle |

## Why Gemini and not a Bedrock model

The first design used a Bedrock model. AWS refused every Bedrock model call from the new account used for this project, because of its token quota.
The application therefore has two interchangeable providers with the same masking, validation and fallback. Gemini is the default. The Bedrock provider has only been tested against stand-ins.

Google may use text sent to the free Gemini tier to improve its products, and people may read it
([terms](https://ai.google.dev/gemini-api/terms)). This project sends only masked, made-up disputes. Real disputes would need a paid tier and the bank's approval.

## Known limits

- Pattern-based masking can miss an unusual name in free text. The guardrail's name filter is the second layer.
- The safety rules are deliberately strict and can send a harmless note to manual review.
- The application is a command line tool. A production version would sit behind the bank's case system and its sign-in.
