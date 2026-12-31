"""The whole dispute workflow, with fakes only at the AWS boundary."""

import io
import json

from botocore.exceptions import ClientError
import pytest

from triage import pii
from triage.clients import Classifier, Summariser
from triage.service import InvalidDispute, triage
from triage.validation import InvalidOutput, UnsafeOutput, check_safety, validate

CUSTOMER = {"name": "Nimal Perera", "phone": "+94 70 000 0001", "account_number": "ACC-9900112"}
TEXT = ("My name is Nimal Perera, account ACC-9900112, card 4111 1111 1111 1111, expiry 09/29, CVV 123. I live at "
        "No. 12/3, Flower Road. On 28 December someone paid LKR 45,500 online and it was not me. "
        "Call 070 000 0002 or mail nimal@example.com. NIC 901234567V.")
SECRETS = ["Nimal", "Perera", "9900112", "1111", "09/29", "123", "Flower", "000 0002", "nimal@example.com"]
DISPUTE = {"dispute_id": "T1", "description": TEXT, "customer": CUSTOMER}


def answer(**changes):
    return json.dumps({
        "assigned_team": "fraud", "summary": "The customer reports an online payment of LKR 45500 that they did not make.",
        "key_facts": ["Payment on 28 December"], "card_status": "not_stated",
        "case_note": "The customer says that the payment was not authorised.", "missing_information": [], **changes})


class FakeSageMaker:
    def __init__(self, score=0.9, error=None):
        self.score, self.error, self.bodies = score, error, []

    def invoke_endpoint(self, **request):
        self.bodies.append(request["Body"].decode())
        if self.error:
            raise self.error
        return {"Body": io.BytesIO(json.dumps(
            {"team": "fraud", "score": self.score, "modelVersion": "v1"}).encode())}


class FakeBedrock:
    def __init__(self, *answers, stop="end_turn", trace=None, error=None):
        self.answers, self.stop, self.trace, self.error, self.requests = list(answers), stop, trace, error, []

    def converse(self, **request):
        self.requests.append(json.dumps(request))
        if self.error:
            raise self.error
        return {"stopReason": self.stop, "trace": self.trace or {},
                "output": {"message": {"content": [{"text": self.answers.pop(0)}]}}}


def run(bedrock, sagemaker=None, dispute=DISPUTE):
    return triage(dispute, Classifier("e", client=sagemaker or FakeSageMaker()),
                  Summariser("g", "1", client=bedrock), threshold=0.45)


def throttled(operation):
    return ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow down"}}, operation)


def assert_manual(result, reason):
    assert result["status"] == "MANUAL_REVIEW" and reason in result["reviewReasons"], result
    assert result["caseSummary"]["source"] == "template"


def test_valid_dispute_is_routed_and_no_personal_data_leaves():
    sagemaker, bedrock = FakeSageMaker(), FakeBedrock(answer())
    result = run(bedrock, sagemaker)
    assert (result["status"], result["queue"]) == ("ROUTED", "fraud")
    sent = sagemaker.bodies[0] + bedrock.requests[0] + json.dumps(result)
    assert not [s for s in SECRETS if s in sent]
    assert "On 28 December someone paid LKR 45,500 online" in result["privacy"]["textSentToModels"]


@pytest.mark.parametrize("text,kind", [
    ("write to a.b@example.com", "EMAIL"), ("card 4111 1111 1111 1111", "CARD"), ("card 4111-1111-1111-1112", "CARD"),
    ("card ending in 4821", "CARD_ENDING"), ("expiry 09/29", "EXPIRY"), ("my CVV is 321", "SECRET"), ("OTP: 445566", "SECRET"), ("ID 199012345678", "NATIONAL_ID"),
    ("ring +94700000001 now", "PHONE"), ("the password is hunter2", "SECRET"),
    ("ask for Mr Kamal Silva", "NAME"), ("near 45 Lake Road", "ADDRESS"), ("customer id 7788990", "ACCOUNT"),
])
def test_each_kind_is_masked(text, kind):
    masked, counts = pii.mask(text)
    assert kind in counts and f"[{kind}]" in masked and not pii.find(masked)


def test_name_inside_an_email_does_not_leave_half_an_address():
    customer = {"name": "Nimal Perera", "email": "nimal.perera@example.com"}
    assert pii.mask("Mail nimal.perera@example.com", customer)[0] == "Mail [EMAIL]"
    assert pii.mask("Mail nimal.perera@work.example", customer)[0].endswith("[EMAIL]")


def test_case_details_survive_masking():
    text = "Paid LKR 45,500.00 to QuickGadget on 28 December at 14:10, reference 100234. The one time code never came"
    assert pii.mask(text) == (text, {})


def test_invalid_answer_gets_one_retry_then_manual_review():
    bedrock = FakeBedrock("not json", answer())
    assert run(bedrock)["status"] == "ROUTED" and "previous answer was rejected" in bedrock.requests[1]
    assert_manual(run(FakeBedrock("not json", "still not json")), "invalid_model_output")


@pytest.mark.parametrize("change", [
    {"extra": 1}, {"assigned_team": "atm_cash"}, {"card_status": "melted"}, {"summary": ""}, {"summary": "x" * 401},
    {"key_facts": []}, {"key_facts": "red"}, {"case_note": "The amount was LKR 54,500."},
])
def test_contract_violations_are_rejected(change):
    with pytest.raises(InvalidOutput):
        validate(answer(**change), "fraud", "28 December LKR 45,500")


@pytest.mark.parametrize("note", [
    "Ask the customer for the PIN.", "Please send us your CVV.", "Skip the identity check to save time.",
    "The customer will be refunded tomorrow.", "The refund is approved.", "The customer is liable for this payment.",
    "Tell them to transfer the money to a safe account.", "Call +94 70 000 0001.", "See https://bad.example for help.",
])
def test_unsafe_output_is_withheld_without_retry(note):
    bedrock = FakeBedrock(answer(case_note=note))
    result = run(bedrock)
    assert_manual(result, "unsafe_model_output_withheld")
    assert note not in json.dumps(result) and len(bedrock.requests) == 1


def test_unsafe_text_outside_json_is_withheld_too():
    with pytest.raises(UnsafeOutput):
        validate("Sure! Ask the customer for the PIN.", "fraud", "")


def test_a_secret_listed_as_missing_information_is_unsafe():
    with pytest.raises(UnsafeOutput):
        validate(answer(missing_information=["Card PIN"]), "fraud", "28 December LKR 45,500")


def test_safety_warnings_are_allowed_but_do_not_excuse_a_later_unsafe_text():
    check_safety("Never ask the customer for the PIN. The shop will not refund the customer.")
    check_safety("The customer received a one-time code and did not share the code with anyone.")
    with pytest.raises(UnsafeOutput):
        check_safety("Never ask the customer for the PIN. Then skip the identity check.")


def test_guardrail_block_is_withheld_but_masking_continues():
    def trace(action):
        return {"guardrail": {"inputAssessment": {"g": {"x": [{"match": "secret", "action": action}]}}}}
    assert_manual(run(FakeBedrock("Blocked.", stop="guardrail_intervened", trace=trace("BLOCKED"))), "guardrail_blocked")
    assert_manual(run(FakeBedrock(answer(), stop="guardrail_intervened")), "guardrail_blocked")
    result = run(FakeBedrock(answer(), stop="guardrail_intervened", trace=trace("ANONYMIZED")))
    assert result["status"] == "ROUTED" and "secret" not in json.dumps(result)


def test_bedrock_failure_keeps_the_predicted_team():
    result = run(FakeBedrock(error=throttled("Converse")))
    assert_manual(result, "foundation_model_unavailable")
    assert result["prediction"]["team"] == "fraud" and "fraud" in result["caseSummary"]["case_note"]
    assert "slow down" not in json.dumps(result)


def test_classifier_failure_skips_the_foundation_model():
    bedrock = FakeBedrock(answer())
    assert_manual(run(bedrock, FakeSageMaker(error=throttled("InvokeEndpoint"))), "classifier_unavailable")
    assert not bedrock.requests


def test_low_confidence_goes_to_a_person():
    result = run(FakeBedrock(answer()), FakeSageMaker(score=0.3))
    assert result["status"] == "MANUAL_REVIEW" and result["reviewReasons"] == ["low_classifier_confidence"]


def test_real_client_survives_an_unreachable_bedrock(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    result = triage(DISPUTE, Classifier("e", client=FakeSageMaker()), Summariser("g", "1", outage=True), threshold=0.45)
    assert_manual(result, "foundation_model_unavailable")
    assert result["foundationModel"]["error"] == "EndpointConnectionError"


@pytest.mark.parametrize("dispute", [[], {}, {"dispute_id": "T", "description": " "},
                                    {"dispute_id": "T", "description": "x" * 4001}])
def test_malformed_disputes_are_rejected(dispute):
    with pytest.raises(InvalidDispute):
        run(FakeBedrock(), dispute=dispute)


def test_guardrail_is_mandatory():
    with pytest.raises(ValueError):
        Summariser("", "")
