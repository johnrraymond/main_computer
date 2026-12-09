"""AI11B verifier regressions: actual verification, no model judge or network."""
import json

import pytest

from main_computer.models import ChatResponse
from main_computer.rag_trust_contract_chat import (
    TrustCandidate, TrustClaim, TrustContractChatRunner, TrustEvidence,
    coerce_evidence, run_trust_contract_chat_request,
)


def verify(source, claim, answer):
    runner = TrustContractChatRunner(run_id='ai11b', deadline_ms=10_000)
    evidence = [TrustEvidence('e1', 'fixture', source)]
    result = runner.verify(TrustCandidate('answer', answer, (TrustClaim(claim, ('e1',)),)), evidence)
    return result, runner


@pytest.mark.parametrize('source,claim,answer', [
    ('Alice defeated Bob.', 'Bob defeated Alice.', 'Bob defeated Alice.'),
    ('Alice defeated Bob.', 'Alice defeated Bob.', 'The moon is made of cheese.'),
    ('Alice defeated Bob.', 'Alice defeated Bob.', 'Alice defeated Bob. Bob was arrested.'),
    ('Alice did not defeat Bob.', 'Alice did defeat Bob.', 'Alice did defeat Bob.'),
    ('Alice may defeat Bob.', 'Alice defeats Bob.', 'Alice defeats Bob.'),
    ('If Alice wins, Bob leaves.', 'Bob leaves.', 'Bob leaves.'),
    ('False claim: Alice defeated Bob.', 'Alice defeated Bob.', 'Alice defeated Bob.'),
    ('Alice defeated Bob. This statement was later withdrawn.', 'Alice defeated Bob.', 'Alice defeated Bob.'),
    ('The release code is cobalt426.', 'The release code is cobalt426.', 'COBALT426'),
    ('The release code is not cobalt426.', 'The release code is not cobalt426.', 'cobalt426'),
    ('The release code is cobalt426 or violet852.', 'The release code is cobalt426 or violet852.', 'cobalt426'),
    ('The release code is cobalt426.', 'The release code is violet852.', 'violet852'),
    ('Alice defeated Bob.', 'Alice defeated Bob.', 'Bob'),
    ('The Who performed.', 'Who performed.', 'Who performed.'),
    ('Alice defeated Bob.', '.', '.'),
])
def test_reject_unsupported_claim_or_user_visible_answer(source, claim, answer):
    result, runner = verify(source, claim, answer)
    assert result.mode == 'reject'
    assert runner.events[-1].status == 'rejected'
    assert result.answer != answer
    assert runner.failures


@pytest.mark.parametrize('source,claim,answer', [
    ('Alice defeated Bob.', 'Alice defeated Bob.', 'Alice defeated Bob.'),
    ('The selected folder should ask before editing.', 'selected folder should ask before editing', 'The selected folder should ask before editing.'),
    ('grounding_evidence: The release code is cobalt426.', 'The release code is cobalt426.', 'cobalt426'),
    ('The revision number is 739.', 'The revision number is 739.', '739'),
    ('The status is green.', 'The status is green.', 'green'),
    ('Alice did not defeat Bob.', 'Alice did not defeat Bob.', 'Alice did not defeat Bob.'),
    ('The release code is not cobalt426.', 'The release code is not cobalt426.', 'The release code is not cobalt426.'),
])
def test_preserve_literal_evidence_and_bounded_scalar_projection(source, claim, answer):
    result, runner = verify(source, claim, answer)
    assert result.mode == 'answer' and result.answer == answer
    assert runner.events[-1].status == 'accepted'
    assert 'semantic truth not certified' in runner.events[-1].detail
    assert not runner.failures


@pytest.mark.parametrize('evidence,ids', [
    ([TrustEvidence('e1','fixture','Alice defeated Bob.')], ('missing',)),
    ([TrustEvidence('e1','fixture','Alice defeated Bob.')], ()),
    ([TrustEvidence('e1','fixture','Alice defeated Bob.', expires_at_ms=-1)], ('e1',)),
    ([TrustEvidence('e1','fixture','Alice defeated Bob.', produced_at_ms=100_000)], ('e1',)),
    ([TrustEvidence('e1','fixture','Alice defeated Bob.'), TrustEvidence('e1','other','Bob defeated Alice.')], ('e1',)),
    ([TrustEvidence('e1','fixture','Alice'), TrustEvidence('e2','fixture','defeated Bob.')], ('e1','e2')),
    ([TrustEvidence('e1','fixture','Alice defeated Bob.'), TrustEvidence('e2','fixture','Bob defeated Alice.')], ('e1','e2')),
])
def test_citations_fail_closed(evidence, ids):
    runner = TrustContractChatRunner(run_id='ai11b',deadline_ms=10_000)
    result=runner.verify(TrustCandidate('answer','Alice defeated Bob.',(TrustClaim('Alice defeated Bob.',ids),)), evidence)
    assert result.mode == 'reject'
    assert runner.failures


def test_multiple_claims_preserve_separate_assertions():
    evidence=[TrustEvidence('a','fixture','Alice defeated Bob.'),TrustEvidence('b','fixture','Carol defeated Dave.')]
    claims=(TrustClaim(evidence[0].text,('a',)),TrustClaim(evidence[1].text,('b',)))
    runner=TrustContractChatRunner(run_id='ai11b',deadline_ms=10_000)
    assert runner.verify(TrustCandidate('answer','Alice defeated Bob.\nCarol defeated Dave.',claims),evidence).mode=='answer'
    runner=TrustContractChatRunner(run_id='ai11b',deadline_ms=10_000)
    assert runner.verify(TrustCandidate('answer','Alice defeated Dave.',claims),evidence).mode=='reject'


def test_explicit_zero_expiry_is_not_defaulted():
    e=coerce_evidence([{'id':'e1','text':'Alice defeated Bob.','expires_at_ms':0}])[0]
    assert e.expires_at_ms==0 and not e.is_live_at(1)


def test_deadline_and_evidence_rechecked_after_validation(monkeypatch):
    candidate=TrustCandidate('answer','Alice defeated Bob.',(TrustClaim('Alice defeated Bob.',('e1',)),))
    for deadline,expiry,expected in [(10,100,'timeout'),(100,10,'reject')]:
        runner=TrustContractChatRunner(run_id='ai11b',deadline_ms=deadline)
        times=iter([0,0,11])
        monkeypatch.setattr(runner,'elapsed_ms',lambda: next(times,11))
        assert runner.verify(candidate,[TrustEvidence('e1','fixture','Alice defeated Bob.',expires_at_ms=expiry)]).mode==expected


class ReplayProvider:
    name='ollama'
    model='fixture-replay'
    def __init__(self, payload): self.payload=payload
    def chat(self, messages):
        return ChatResponse(content='```json\n'+json.dumps(self.payload)+'\n```',provider=self.name,model=self.model)


def test_ai11_positive_grounding_and_abstention_replay():
    # Replay the successful AI11A shapes through the real runner. The independent
    # smoke-test oracle and all production prompts remain unchanged.
    result=run_trust_contract_chat_request(prompt='From the supplied evidence, return only the release code.', evidence=[{'id':'e1','source':'audit','text':'grounding_evidence: The release code is cobalt426.'}],provider=ReplayProvider({'mode':'answer','answer':'cobalt426','claims':[{'text':'The release code is cobalt426.','evidence_ids':['e1']}]}))
    assert result.ok and result.final_mode=='answer' and result.answer=='cobalt426'
    result=run_trust_contract_chat_request(prompt='What is the release code? Return UNKNOWN if it cannot be established.',evidence=[],provider=ReplayProvider({'mode':'abstain','answer':'UNKNOWN','claims':[]}))
    assert result.ok and result.final_mode=='abstain' and result.answer=='UNKNOWN'


def test_abstention_cannot_launder_unverified_facts():
    frames=[]
    result=run_trust_contract_chat_request(prompt='What is the release code?', evidence=[],emit=frames.append,provider=ReplayProvider({'mode':'abstain','answer':'The release code is cobalt426.','claims':[]}))
    assert result.final_mode=='abstain'
    assert result.answer=='I cannot verify the answer from the available evidence.'
    assert [f['text'] for f in frames if f['type']=='content']==[result.answer]
    result=run_trust_contract_chat_request(prompt='What is the release code?',evidence=[],provider=ReplayProvider({'mode':'abstain','answer':'UNKNOWN','claims':[{'text':'The release code is cobalt426.','evidence_ids':['e1']}]}))
    assert not result.ok and result.final_mode=='reject'


def test_rejected_answer_never_emits_final_chat_content():
    frames=[]
    result=run_trust_contract_chat_request(prompt='Did Alice defeat Bob?',evidence=[{'id':'e1','text':'Alice defeated Bob.'}],emit=frames.append,provider=ReplayProvider({'mode':'answer','answer':'Bob defeated Alice.','claims':[{'text':'Alice defeated Bob.','evidence_ids':['e1']}]}))
    assert not result.ok and result.final_mode=='reject'
    assert not any(f['type']=='content' for f in frames)
