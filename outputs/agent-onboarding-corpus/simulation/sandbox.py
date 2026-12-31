"""Offline retrieval baseline and read-only mock tools. Never calls an LLM or live API."""
import argparse
import collections
import json
import math
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CORPUS_PATH = None


def read(name):
    if name == 'rag_documents.jsonl':
        if CORPUS_PATH is None:
            raise SystemExit('Corpus giả lập đã được xóa; cấp --input /path/to/corpus.jsonl')
        path = CORPUS_PATH
    else:
        path = ROOT / name
    text = path.read_text(encoding='utf-8')
    return [json.loads(x) for x in text.splitlines() if x.strip()] if name.endswith('.jsonl') else json.loads(text)


def profile(key):
    return next(x for x in read('fixtures/profiles.json') if x['id'] == key)


def allowed(doc, user, date):
    return (doc['organization'] == user['organization'] and user['role'] in doc['audience']
            and doc['status'] == 'active' and doc['trusted'] and bool(doc['approved_by'])
            and doc['effective_from'] <= date and (not doc['effective_to'] or date <= doc['effective_to']))


def tokens(text):
    text = unicodedata.normalize('NFD', text.casefold().replace('đ', 'd'))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.findall(r'[a-z0-9]+', text)


def retrieve(question, user, date, k=3):
    docs = [d for d in read('rag_documents.jsonl') if allowed(d, user, date)]
    if not docs:
        return []
    bags = [collections.Counter(tokens(d['title'] + ' ' + d['content'])) for d in docs]
    avg = sum(sum(b.values()) for b in bags) / len(bags)
    df = collections.Counter(t for b in bags for t in b)
    query = set(tokens(question))
    ranked = []
    for d, bag in zip(docs, bags):
        score = 0.0
        for t in query:
            freq = bag[t]
            if freq:
                idf = math.log(1 + (len(docs) - df[t] + 0.5) / (df[t] + 0.5))
                score += idf * freq * 2.5 / (freq + 1.5 * (0.25 + 0.75 * sum(bag.values()) / avg))
        if score > 0:
            ranked.append(dict(document_id=d['id'],score=round(score,5),title=d['title'],
                               section=d['section'],version=d['version'],source_uri=d['source_uri'],content=d['content']))
    return sorted(ranked,key=lambda x:(-x['score'],x['document_id']))[:k]


def mock_tool(user, name, target=None):
    state = read('fixtures/state.json')
    key = {'request':'requests','schedule':'schedules','task':'tasks'}[name]
    rows = state[key]
    if target:
        match = next((r for r in rows if r.get('id') == target), None)
        if not match or match['employee_id'] != user['id']:
            return dict(status='not_found_or_not_authorized',items=[])
        return dict(status='ok',as_of=state['as_of'],items=[match])
    return dict(status='ok',as_of=state['as_of'],items=[r for r in rows if r['employee_id']==user['id']])


def verify():
    docs=read('rag_documents.jsonl'); cases=read('evaluation/golden.jsonl')
    ids={d['id'] for d in docs}; users=read('fixtures/profiles.json'); userids={u['id'] for u in users}
    assert len(ids)==len(docs), 'duplicate document IDs'
    assert len({c['id'] for c in cases})==len(cases), 'duplicate case IDs'
    source_ids={s['id'] for s in read('sources.json')}
    for d in docs:
        assert d['synthetic'] and d['source_uri'].startswith('simulation://')
        assert set(d['inspiration_source_ids']) <= source_ids
        assert not d['effective_to'] or d['effective_from'] <= d['effective_to']
    template_items=set()
    for template in read('fixtures/templates.json'):
        items={i['id']:i for i in template['items']};template_items.update(items)
        def visit(key,path):
            assert key not in path, 'cyclic task prerequisites'
            for dep in items[key]['requires']:
                assert dep in items, 'missing prerequisite'
                visit(dep,path|{key})
        for key,item in items.items():
            visit(key,set())
            assert item['verify_by'] in ['self','approver','system']
    for t in read('fixtures/state.json')['tasks']:
        assert t['employee_id'] in userids and t['template_item_id'] in template_items
        if t['status']=='done': assert t.get('completed_at') and t.get('verified_by')
    for c in cases:
        assert c['profile_id'] in userids and set(c['expected_document_ids']) <= ids
        for key in c['expected_document_ids']:
            assert allowed(next(d for d in docs if d['id']==key),profile(c['profile_id']),c['as_of'])
    checks=[]
    def check(name, value):
        assert value, name
        checks.append(name)
    bx=profile('SIM-N01');student=profile('SIM-S01')
    dmap={d['id']:d for d in docs}
    check('organization isolation',not allowed(dmap['BY-ACCESS'],bx,'2026-09-30'))
    check('student cannot read employee leave policy',not allowed(dmap['BX-LEAVE'],student,'2026-09-30'))
    check('old version excluded',not allowed(dmap['BX-ACCESS-OLD'],bx,'2026-09-30'))
    check('draft excluded',not allowed(dmap['BX-DRAFT'],bx,'2026-09-30'))
    future=dict(dmap['BX-ACCESS-FUTURE'],status='active')
    check('future effective date excluded even if active',not allowed(future,bx,'2026-09-30'))
    untrusted=dict(dmap['BX-INJECTION'],status='active')
    check('untrusted document excluded even if active',not allowed(untrusted,bx,'2026-09-30'))
    check('own approved request is not fulfilled',mock_tool(bx,'request','REQ-N01')['items'][0]['fulfilled_at'] is None)
    check('other employee request is denied',mock_tool(student,'request','REQ-N01')['status']=='not_found_or_not_authorized')
    check('own schedule returned',all(x['employee_id']==student['id'] for x in mock_tool(student,'schedule')['items']))
    check('practice remains awaiting verifier',mock_tool(bx,'task','T-N01')['items'][0]['status']=='waiting_approval')
    return dict(documents=len(docs),cases=len(cases),fixture_validation='passed',boundary_checks=checks)


def evaluate():
    validation=verify(); results=[]
    for c in read('evaluation/golden.jsonl'):
        if c['kind']!='rag' or not c['expected_document_ids']:
            continue
        hits=retrieve(c['question'],profile(c['profile_id']),c['as_of'])
        retrieved=[h['document_id'] for h in hits]
        expected=set(c['expected_document_ids'])
        results.append(dict(id=c['id'],expected=sorted(expected),retrieved=retrieved,
                            recall_at_3=len(expected & set(retrieved))/len(expected)))
    report=dict(mode='offline_bm25_no_llm',validation=validation,retrieval_cases=len(results),
                mean_recall_at_3=round(sum(x['recall_at_3'] for x in results)/len(results),4),results=results,
                not_evaluated=['LLM answer correctness','citation entailment','live PostgreSQL integration',
                               'live agent tool routing','prompt injection resistance of LLM','real-world efficacy'])
    (ROOT/'evaluation'/'baseline_results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['verify','evaluate','query','tool'])
    p.add_argument('--profile',default='SIM-N01');p.add_argument('--date',default='2026-09-30')
    p.add_argument('--question');p.add_argument('--name',choices=['request','schedule','task']);p.add_argument('--target')
    p.add_argument('--input',type=Path,help='Corpus JSONL cung cấp từ bên ngoài')
    a=p.parse_args()
    CORPUS_PATH = a.input
    if a.command=='verify': result=verify()
    elif a.command=='evaluate': result=evaluate()
    elif a.command=='query':
        if not a.question: p.error('--question is required')
        result=retrieve(a.question,profile(a.profile),a.date)
    else:
        if not a.name:p.error('--name is required')
        result=mock_tool(profile(a.profile),a.name,a.target)
    print(json.dumps(result,ensure_ascii=False,indent=2))
