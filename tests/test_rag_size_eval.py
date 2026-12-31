import json
from pathlib import Path

import pytest
from scripts.evaluate_rag_sizes import (
    JUDGE_SCHEMA,
    generate_grounded_answer,
    judge_answer,
    llm,
    metrics,
    save,
    validate_report,
)


def test_metrics_separate_positive_retrieval_and_negative_rejection():
    rows = [dict(expected=['A'], retrieved=['A','B'], recall=1, precision=1/3, rr=1, latency_s=.1),
            dict(expected=[], retrieved=[], recall=None, precision=None, rr=None, latency_s=.1)]
    result=metrics(rows)
    assert result['recall_at_3']==1
    assert result['precision_at_3']==1/3
    assert result['negative_rejection']==1
    assert result['false_acceptance']==0
    assert result['queries_per_second']==10


def test_empty_results_do_not_claim_zero_or_perfect_scores():
    assert metrics([])['recall_at_3'] is None
    assert metrics([])['queries_per_second'] is None


def complete_report():
    sweep = {'selected_on_calibration': .3, 'results': {
        str(round(x / 100, 2)): {'calibration': {'cases': 1}, 'test': {'cases': 1}}
        for x in range(15, 51, 5)}}
    return {'thresholds': {f'{cap}_{mode}': sweep for cap in (3000, 5000)
                          for mode in ('scoped', 'unscoped_ablation')},
            'answer_eval': [{'cap': cap, 'id': 'T', 'status': 'judged',
                             'judge': {'correctness': 0, 'relevance': 1, 'faithfulness': 2}}
                            for cap in (3000, 5000)]}


CASES = [{'id': 'C', 'split': 'calibration'}, {'id': 'T', 'split': 'test'}]


def test_completeness_does_not_require_perfect_quality_scores():
    assert validate_report(complete_report(), CASES)


@pytest.mark.parametrize('failure', ['missing', 'error', 'invalid_score', 'missing_threshold'])
def test_report_gate_rejects_missing_or_failed_judgements(failure):
    report = complete_report()
    if failure == 'missing':
        report['answer_eval'].pop()
    elif failure == 'error':
        report['answer_eval'][0]['status'] = 'error'
    elif failure == 'invalid_score':
        report['answer_eval'][0]['judge']['correctness'] = True
    else:
        report['thresholds']['3000_scoped']['results'].pop('0.15')
    with pytest.raises(ValueError):
        validate_report(report, CASES)


def test_atomic_report_save_keeps_previous_report_on_failed_publication(tmp_path, monkeypatch):
    target = tmp_path / 'report.json'
    target.write_text('{"previous": true}', encoding='utf-8')
    def blocked_replace(self, destination):
        raise OSError(22, 'Windows bind mount file temporarily unavailable')
    monkeypatch.setattr(Path, 'replace', blocked_replace)
    monkeypatch.setattr('scripts.evaluate_rag_sizes.time.sleep', lambda _: None)
    with pytest.raises(OSError):
        save(target, {'next': True})
    assert json.loads(target.read_text()) == {'previous': True}


def test_judge_uses_constrained_schema_without_forcing_perfect_scores(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return {'message': {'content': '{"correctness":0,"relevance":1,"faithfulness":0,"reason":"incorrect"}'}}
    def post(url, json, timeout):
        assert json['format'] == JUDGE_SCHEMA
        assert json['format']['properties']['correctness']['enum'] == [0, 1, 2]
        return Response()
    monkeypatch.setattr('scripts.evaluate_rag_sizes.requests.post', post)
    verdict, _ = llm('data', 'judge', JUDGE_SCHEMA)
    assert json.loads(verdict)['correctness'] == 0


def test_generation_rejects_fabricated_source_ids(monkeypatch):
    monkeypatch.setattr('scripts.evaluate_rag_sizes.llm',
                        lambda *args: ('{"answer":"unsupported","source_ids":["OTHER"]}', .1))
    with pytest.raises(ValueError):
        generate_grounded_answer('question', [{'id': 'A', 'content': 'facts'}])


def test_generation_without_citations_falls_back_to_abstention(monkeypatch):
    monkeypatch.setattr('scripts.evaluate_rag_sizes.llm',
                        lambda *args: ('{"answer":"unsupported","source_ids":[]}', .1))
    answer, _, cited, _ = generate_grounded_answer('question', [{'id': 'A', 'content': 'facts'}])
    assert answer == 'Không có bằng chứng trong kho để trả lời.'
    assert cited == []


def test_exact_negative_abstention_needs_no_llm(monkeypatch):
    def unexpected_llm(*args):
        raise AssertionError('Deterministic abstention must not invoke an LLM')
    monkeypatch.setattr('scripts.evaluate_rag_sizes.llm', unexpected_llm)
    case = dict(question='q', expected_document_ids=[], expected_answer='Không có bằng chứng trong kho để trả lời.')
    scores, seconds, _, method = judge_answer(case, case['expected_answer'], '')
    assert scores['correctness'] == 2 and seconds == 0
    assert method == 'deterministic_abstention'


def test_wrong_negative_answer_is_not_automatically_scored_correct(monkeypatch):
    monkeypatch.setattr('scripts.evaluate_rag_sizes.llm',
                        lambda *args: ('{"correctness":0,"relevance":0,"faithfulness":0,"reason":"fabricated"}', .1))
    case = dict(question='q', expected_document_ids=[], expected_answer='Không có bằng chứng trong kho để trả lời.')
    scores, _, _, method = judge_answer(case, 'invented facts', '')
    assert scores['correctness'] == 0 and method == 'llm'
