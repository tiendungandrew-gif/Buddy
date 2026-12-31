import json
from unittest.mock import Mock

import pytest
from scripts import evaluate_rag_project as runner


def test_judge_retries_truncated_json_without_upgrading_scores(monkeypatch):
    def truncated(*args):
        raise json.JSONDecodeError('truncated','{"correctness":1,',16)
    monkeypatch.setattr(runner,'judge_answer',truncated)
    verdict={'correctness':1,'relevance':2,'faithfulness':1,'reason':'Missing required detail.'}
    response=Mock()
    response.json.return_value={'message':{'content':json.dumps(verdict)}}
    post=Mock(return_value=response)
    monkeypatch.setattr(runner.requests,'post',post)
    result=runner.judge_with_retry({'question':'q','expected_answer':'reference'},'answer','source')
    assert result[0]==verdict
    assert result[3]=='llm_serialization_retry'
    assert result[4]==['{"correctness":1,']
    assert post.call_args.kwargs['json']['options']['num_predict']==768
    assert json.loads(post.call_args.kwargs['json']['messages'][1]['content'])['answer']=='answer'


def test_exhausted_judge_retries_fail_instead_of_inventing_a_verdict(monkeypatch):
    def truncated(*args):
        raise json.JSONDecodeError('truncated','{',1)
    monkeypatch.setattr(runner,'judge_answer',truncated)
    response=Mock()
    response.json.return_value={'message':{'content':'{'}}
    post=Mock(return_value=response)
    monkeypatch.setattr(runner.requests,'post',post)
    with pytest.raises(ValueError,match='bounded retries'):
        runner.judge_with_retry({'question':'q','expected_answer':'reference'},'answer','source')
    assert post.call_count==2
