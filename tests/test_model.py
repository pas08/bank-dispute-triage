"""Local tests of the model, the registration gate and the serving contract."""

import json
import tarfile
import threading
import urllib.error
import urllib.request

import pytest

from dataset import load_split
from definition import CRITERIA, ROOT, build
from evaluate import evaluate
from gate import PLACEHOLDERS, decide
import serve
from train import train

DATA = ROOT / "data/disputes.csv"


def candidate(folder, profile):
    train(DATA, folder / "model", f"test-{profile}", profile)
    with tarfile.open(folder / "model.tar.gz", "w:gz") as archive:
        for file in (folder / "model").iterdir():
            archive.add(file, file.name)
    return evaluate(folder / "model.tar.gz", DATA, CRITERIA["autoRouteMinimumScore"])


@pytest.mark.parametrize("compute", ["lambda", "jobs"])
def test_good_model_is_registered_and_waits_for_approval(tmp_path, compute):
    definition = build(**PLACEHOLDERS, metadata={}, compute=compute)
    decision = decide(candidate(tmp_path, "standard"), definition)
    assert decision["registered"] and decision["nextStep"] == "RegisterCandidate"
    register = definition["Steps"][2]["Arguments"]["IfSteps"][0]
    assert register["Arguments"]["ModelApprovalStatus"] == "PendingManualApproval"


@pytest.mark.parametrize("compute", ["lambda", "jobs"])
def test_bad_model_is_rejected_and_never_registered(tmp_path, compute):
    definition = build(**PLACEHOLDERS, metadata={}, compute=compute)
    decision = decide(candidate(tmp_path, "degraded"), definition)
    assert not decision["registered"] and decision["nextStep"] == "RejectCandidate"


@pytest.mark.parametrize("metric", [c["metric"] for c in CRITERIA["criteria"]])
def test_one_failed_criterion_is_enough_to_reject(metric):
    metrics = {c["metric"]: {"value": c["minimum"]} for c in CRITERIA["criteria"]}
    report = {"multiclass_classification_metrics": metrics,
              "smallestTeamTestDisputes": CRITERIA["minimumTestDisputesPerTeam"]}
    assert decide(report)["registered"]
    metrics[metric]["value"] -= 0.01
    assert not decide(report)["registered"]


def test_splits_do_not_share_text():
    assert not set(load_split(DATA, "train")[0]) & set(load_split(DATA, "test")[0])


def test_serving_contract(tmp_path):
    import joblib
    train(DATA, tmp_path, "v-test")
    server = serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.InferenceHandler)
    server.model, server.model_version = joblib.load(tmp_path / "dispute_classifier.joblib"), "v-test"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def post(body):
        request = urllib.request.Request(f"{url}/invocations", body, {"Content-Type": "application/json"})
        return json.load(opener.open(request, timeout=5))

    try:
        assert opener.open(f"{url}/ping", timeout=5).status == 200
        result = post(b'{"text": "No cash came out of the ATM but I was debited"}')
        assert result["team"] == "atm_cash" and result["modelVersion"] == "v-test"
        for bad in (b"{}", b"nope", b'{"text": 5}'):
            with pytest.raises(urllib.error.HTTPError) as error:
                post(bad)
            assert error.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
