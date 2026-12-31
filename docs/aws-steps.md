# AWS steps from zero

Do these in order. Everything runs in your browser, in the Region **Asia Pacific (Mumbai), ap-south-1**.
Button names can differ slightly on your screen.

## 1. Sign in and open CloudShell

1. Go to https://console.aws.amazon.com and sign in.
2. At the top right, open the Region list and choose **Asia Pacific (Mumbai) ap-south-1**.
3. At the bottom left of the page, click **CloudShell**. Wait for a line that ends with `$`.
4. Paste this and press Enter. It should print a 12-digit account number.

   ```bash
   aws sts get-caller-identity --query Account --output text
   ```

## 2. Get a Gemini API key

1. Open https://aistudio.google.com/apikey and sign in with a Google account.
2. Click **Create API key** and copy the key. Do not turn on billing.
3. Do not paste the key in a chat, a file, a screenshot or a command.

## 3. Create the AWS resources

1. Paste these lines:

   ```bash
   git clone https://github.com/pas08/bank-dispute-triage.git
   cd bank-dispute-triage
   bash scripts/setup_aws.sh pas08/bank-dispute-triage
   ```

2. Wait about 2 to 4 minutes for **Setup finished**.
3. Copy the 12-digit value that it prints.

## 4. Connect GitHub

1. Open your repository on GitHub.
2. Click **Settings**, then **Secrets and variables**, then **Actions**.
3. Open the **Variables** tab and click **New repository variable**.
4. Enter the name `AWS_ACCOUNT_ID` and paste the 12-digit value. Click **Add variable**.
5. Open the **Secrets** tab and click **New repository secret**.
6. Enter the name `GEMINI_API_KEY`, paste the Gemini key as the secret, and click **Add secret**.

GitHub hides the secret in its logs. No AWS key is needed, because GitHub signs in to AWS with a short-lived token.

## 5. Train the first model

1. Click the **Actions** tab, then **2. Train and register a candidate**.
2. Click **Run workflow**, leave the choices as they are, and click the green **Run workflow** button.
3. Wait for the green tick, usually 5 to 10 minutes. Click the run to see the scores and the registered version number.

**Evidence:** take a screenshot of the summary.

## 6. Show the cloud gate rejecting a bad model

Run workflow 2 again, but set the candidate to **degraded**. The green tick here means that the gate rejected the model, as it should.
The summary must say **Rejected by the release gate**.

**Evidence:** take a screenshot of the summary.

## 7. Show that an unapproved model cannot be deployed

1. Click **Actions**, then **3. Deploy an approved model**, then **Run workflow**.
2. Enter version `1` and run it before you approve anything.
3. It must fail with **Deployment blocked: version 1 is PendingManualApproval**.

**Evidence:** take a screenshot of the message.

## 8. Approve and deploy

1. In CloudShell, inside the repository folder, look at the model and then approve it:

   ```bash
   python3 scripts/releases.py show 1
   python3 scripts/releases.py approve 1 --reason "All release criteria passed"
   python3 scripts/releases.py list
   ```

2. On GitHub, run **3. Deploy an approved model** again with version `1`.
3. Wait for the green tick, usually 5 to 10 minutes. All checks in the summary must say **PASS**.

**Evidence:** take screenshots of the list in CloudShell and of the summary.

## 9. Run the application

1. On GitHub, run **4. Run the application scenarios**. All rows must say **PASS**.
2. In CloudShell, enter the Gemini key. Paste this line, press Enter, then paste the key and press Enter again.
   The key does not appear on the screen or in the command history, and it is forgotten when CloudShell closes.

   ```bash
   read -rsp "Gemini key: " GEMINI_API_KEY; export GEMINI_API_KEY; echo
   ```

3. Try one dispute:

   ```bash
   cd ~/bank-dispute-triage
   PYTHONPATH=app python3 -m triage run events/card-fraud.json
   ```

**Evidence:** take a screenshot of the scenario table.

## 10. Record the demo

Follow [demo-script.md](demo-script.md).

## 11. Delete everything

Do this only after the video and screenshots are saved.

```bash
bash scripts/cleanup.sh all
```

Type `dispute-triage` when it asks. If you see an error, run it again after a minute.

## If something fails

| Message | What to do |
|---|---|
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` | Check `AWS_ACCOUNT_ID`, and that you ran step 3 with the exact repository name. Workflows must run from `main` |
| `ROLLBACK_COMPLETE` during step 3 | Run `aws cloudformation delete-stack --stack-name dispute-triage-foundation`, wait a minute, and repeat step 3 |
| `An earlier first deployment failed` | Run the delete command that the message shows, wait a minute, and deploy again |
| `ResourceLimitExceeded` | Use `lambda` in workflow 2 and `serverless` in workflow 3 |
| `foundation_model_unavailable` in a normal run | Look at `error` in the output. `GeminiHTTP429` or `GeminiHTTP503`: wait a minute and run it again. `GeminiHTTP400` or `GeminiHTTP403`: enter the key again. `Guardrail...`: Bedrock Guardrails is not available yet |
| `GEMINI_API_KEY is not set` | Enter the key again, as in step 9 |
