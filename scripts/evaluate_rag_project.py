"""Acceptance against the real authenticated API, on an explicitly disposable DB.

Requires migrated DATABASE_URL named p145_rag_accept_* and ACCEPTANCE_API_URL.
Never runs against the operational demo database. Reuses verified benchmark vectors.
"""
import asyncio
import argparse
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4, uuid5, NAMESPACE_URL

import numpy as np
import psycopg
import requests
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from scripts.evaluate_rag_sizes import EMBEDDING_MODEL, OUT, SIM, embed, metrics, save, judge_answer
from backend.auth import hash_password
from backend.services.pipeline.chunk import token_count as count_tokens
from backend.services.pipeline.chunk import split_text
from backend.repositories.knowledge import retrieve_chunks_in_scope
from backend.config import get_settings
from backend.services.shared.prompts import JUDGE_SYSTEM_PROMPT
from scripts.evaluate_rag_sizes import JUDGE_SCHEMA


def judge_with_retry(case, answer, context):
    """Retry serialization failures with a larger output budget, never repair scores."""
    started = time.perf_counter()
    try:
        verdict, seconds, raw, method = judge_answer(case,answer,context)
        return verdict, seconds, raw, method, []
    except json.JSONDecodeError as exc:
        attempts = [exc.doc]
    prompt = json.dumps({'question':case['question'],'reference':case['expected_answer'],
                         'answer':answer,'context':context},ensure_ascii=False)
    for budget in (768,1536):
        response = requests.post(os.getenv('OLLAMA_URL','http://localhost:11434')+'/api/chat',json={
            'model':'llama3.1:latest','stream':False,
            'messages':[{'role':'system','content':JUDGE_SYSTEM_PROMPT},{'role':'user','content':prompt}],
            'options':{'temperature':0,'seed':42,'num_predict':budget,'num_ctx':8192},
            'keep_alive':'10m','format':JUDGE_SCHEMA},timeout=120)
        response.raise_for_status()
        raw = response.json()['message']['content']
        try:
            verdict = json.loads(raw)
            return verdict,time.perf_counter()-started,raw,'llm_serialization_retry',attempts
        except json.JSONDecodeError:
            attempts.append(raw)
    raise ValueError('Judge returned incomplete JSON after bounded retries')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--same-organization-stress',action='store_true')
    parser.add_argument('--include-stress',action='store_true')
    parser.add_argument('--output-label',default='')
    parser.add_argument('--stream-smoke',action='store_true')
    args = parser.parse_args()
    if args.output_label and not all(c.isalnum() or c=='_' for c in args.output_label):
        parser.error('Output label must contain only letters, numbers, and underscores')
    url = os.environ['DATABASE_URL']
    api = os.environ['ACCEPTANCE_API_URL'].rstrip('/')
    destination = Path('eval/results/rag-acceptance-2026-10-06')
    destination.mkdir(parents=True, exist_ok=True)
    connection = psycopg.connect(url)
    database = connection.execute('SELECT current_database()').fetchone()[0]
    if not database.startswith('p145_rag_accept_'):
        raise RuntimeError('Refusing to seed any non-disposable database')
    cases = json.loads((OUT/'golden.json').read_text(encoding='utf-8'))
    profiles = {p['id']: p for p in json.loads((SIM/'profiles.json').read_text(encoding='utf-8'))}
    original = {d['id']: d for d in map(json.loads, (SIM/'rag_documents.jsonl').read_text(encoding='utf-8').splitlines())}
    snapshots = {cap: json.loads((OUT/f'corpus_under_{cap}.json').read_text(encoding='utf-8')) for cap in (3000,5000)}
    unique = {}
    split = {}
    for cap, snapshot in snapshots.items():
        split[cap] = []
        for document in snapshot:
            for order, part in enumerate(split_text(document['content'],400,60,count_tokens)):
                key = hashlib.sha256((document['id']+part).encode()).hexdigest()
                unique[key] = (document,order,part)
                split[cap].append(key)
    fingerprint = hashlib.sha256((''.join(unique)+EMBEDDING_MODEL).encode()).hexdigest()
    if (OUT/'vectors_fingerprint.txt').read_text() != fingerprint:
        raise RuntimeError('Vector cache does not match frozen corpora; rerun offline benchmark first')
    vectors = np.load(OUT/'vectors.npz')['vectors']
    position = {key:i for i,key in enumerate(unique)}
    queries = embed(c['question'] for c in cases)
    identities = {}
    password = 'Acceptance-only-2026!'
    for profile_id, profile in profiles.items():
        staff_id, user_id, employee_id = uuid4(),uuid4(),uuid4()
        email = profile_id.lower()+'-'+uuid4().hex[:8]+'@acceptance.example'
        connection.execute('INSERT INTO staff(id,full_name,email,department) VALUES (%s,%s,%s,%s)',
                           (staff_id,profile_id,email,profile['department']))
        connection.execute('INSERT INTO users(id,staff_id,email,password_hash,role) VALUES (%s,%s,%s,%s,\'employee\')',
                           (user_id,staff_id,email,hash_password(password)))
        connection.execute('INSERT INTO employees(id,staff_id,position,department,branch,contract_type,start_date,status) VALUES (%s,%s,%s,%s,\'CS1\',\'probation\',\'2026-09-28\',\'active\')',
                           (employee_id,staff_id,profile['role'],profile['department']))
        identities[profile_id] = email
    connection.commit()
    sessions = {}
    for profile_id, email in identities.items():
        session = requests.Session()
        response = session.post(api+'/api/v1/auth/login',json={'email':email,'password':password},timeout=30)
        response.raise_for_status()
        sessions[profile_id] = session
    unauth = requests.post(api+'/api/v1/chat',json={'message':'Ngày đầu đến đâu?'},timeout=30)
    report = {'run_started_at':datetime.now(timezone.utc).isoformat(),'database_disposable':True,
              'auth_without_cookie_status':unauth.status_code,
              'same_organization_stress':args.same_organization_stress,'live_settings':{
                  'model':get_settings().operational_embedding_name,
                  'threshold':get_settings().rag_similarity_threshold,
                  'top_k':get_settings().retrieval_top_k}, 'sizes':{}, 'limits':[
                  'Temporary DB projection: audience is mapped to operational scope.position; department is preserved.',
                  'Operational repository uses dense PostgreSQL cosine, not research hybrid RRF.',
                  'Operational as-of is today; offline benchmark froze 2026-09-30.',
                  'Golden answers are synthetic and have been inspected during debugging; not untouched holdout accuracy.',
                  'Single sequential client throughput, not a concurrent load test; judge time excluded from API latency.',
                  'API timing is warmed up separately; API requests are collected before grading to avoid judge context changes perturbing Ollama timings.',
                  'References are seeded directly from cached vectors; this does not acceptance-test HR file ingestion or frontend upload.',
                  'Same LLM generates and grades positive answers; human review remains required.']}
    variants = [False, True] if args.include_stress else [args.same_organization_stress]
    reports = {stress:json.loads(json.dumps(report)) for stress in variants}
    for stress,variant in reports.items():
        variant['same_organization_stress'] = stress
        if stress:
            variant['limits'].append('Adversarial metadata projection ONLY in disposable DB: external distractors are assigned BX and synthetic=true, to measure retrieval noise within scope. Never approved operational knowledge.')
    engine = create_async_engine(url.replace('postgresql://','postgresql+psycopg://'),poolclass=NullPool)
    session_factory = async_sessionmaker(engine,expire_on_commit=False)
    async def scoped_chunks(profile, vector):
        async with session_factory() as session:
            return await retrieve_chunks_in_scope(session,embedding=vector.tolist(),position=profile['role'],
                department=profile['department'],branch='CS1',contract_type='probation',top_k=max(3,get_settings().retrieval_top_k))
    for stress, cap, snapshot in [(variant,cap,snapshot) for variant in variants for cap,snapshot in snapshots.items()]:
        report = reports[stress]
        filename = 'project_api_stress.json' if stress else 'project_api.json'
        if args.output_label:
            filename = filename.replace('.json','_'+args.output_label+'.json')
        connection.execute('TRUNCATE documents CASCADE')
        ids = {}
        for document in snapshot:
            identifier = uuid5(NAMESPACE_URL,'acceptance:'+document['id'])
            ids[str(identifier)] = document['id']
            topic = 'accept-'+str(identifier)
            connection.execute('INSERT INTO topics(key,name) VALUES (%s,%s) ON CONFLICT DO NOTHING',(topic,document['title']))
            scope = {**document.get('scope',{}),'position':document['audience']}
            metadata = original.get(document['id'],{})
            connection.execute('INSERT INTO documents(id,title,topic_key,source_organization,scope,status,effective_from,effective_to,source_uri,synthetic) VALUES (%s,%s,%s,%s,%s::jsonb,\'active\',%s,%s,%s,%s)',
                (identifier,document['title'],topic,
                 'BX' if stress and not document.get('synthetic') else document['organization'],json.dumps(scope),
                 metadata.get('effective_from','2026-09-01'),metadata.get('effective_to'),
                 document.get('source_uri',document.get('path')),
                 document.get('synthetic',False) or stress))
        for key in split[cap]:
            document,order,part = unique[key]
            vector = '['+','.join(str(float(v)) for v in vectors[position[key]])+']'
            connection.execute('INSERT INTO doc_chunks(document_id,ord,content,embedding,embedding_model) VALUES (%s,%s,%s,%s::vector,%s)',
                (uuid5(NAMESPACE_URL,'acceptance:'+document['id']),order,part,vector,get_settings().operational_embedding_name))
        connection.commit()
        print('Seeded',cap,len(split[cap]),'chunks',flush=True)
        sql_rows = []
        for index, case in enumerate(cases):
            chunks = asyncio.run(scoped_chunks(profiles[case['profile_id']],queries[index]))
            retrieved = [ids[str(c['document_id'])] for c in chunks[:3]]
            sql_rows.append({'id':case['id'],'split':case['split'],'expected':case['expected_document_ids'],
                             'retrieved':retrieved,'best':chunks[0]['similarity'] if chunks else 0,
                             'chunks':chunks})
        sweep = {}
        for threshold in [round(x/100,2) for x in range(15,51,5)]:
            rows = []
            for row in sql_rows:
                found = row['retrieved'] if row['best'] >= threshold else []
                expected = row['expected']
                rows.append(dict(id=row['id'],split=row['split'],expected=expected,retrieved=found,
                    recall=len(set(found)&set(expected))/len(expected) if expected else None,
                    precision=sum(i in expected for i in found)/3 if expected else None,
                    rr=next((1/(i+1) for i,doc in enumerate(found) if doc in expected),0) if expected else None,latency_s=1))
            sweep[str(threshold)] = {split_name:metrics([r for r in rows if r['split']==split_name]) for split_name in ('calibration','test')}
            # SQL sweep uses cached query vectors; latency/QPS placeholders are excluded.
            for result in sweep[str(threshold)].values():
                for field in ('queries_per_second','p50_ms','p95_ms'):result.pop(field)
        selected = max(sweep,key=lambda t:((sweep[t]['calibration']['recall_at_3']+sweep[t]['calibration']['negative_rejection'])/2,
                                          sweep[t]['calibration']['precision_at_3'],float(t)))
        warm_case = next(c for c in cases if c['id']=='E002')
        started = time.perf_counter()
        warm = sessions[warm_case['profile_id']].post(api+'/api/v1/chat',json={'message':warm_case['question']},timeout=240)
        warm.raise_for_status()
        warmup = {'case':warm_case['id'],'latency_s':time.perf_counter()-started,'status':warm.json()['status']}
        results = []
        for case in [c for c in cases if c['split']=='test']:
            started = time.perf_counter()
            response = sessions[case['profile_id']].post(api+'/api/v1/chat',json={'message':case['question']},timeout=240)
            elapsed = time.perf_counter()-started
            response.raise_for_status()
            answer = response.json()
            cited = [ids.get(c['document_id'],'UNKNOWN') for c in answer.get('citations',[])]
            context = '\n'.join(c['content'] for r in sql_rows if r['id']==case['id'] for c in r['chunks'])
            results.append({'id':case['id'],'question':case['question'],'reference':case['expected_answer'],
                            'http_status':response.status_code,'answer':answer,'source_ids':cited,
                            'latency_s':elapsed,'context':context if cited else ''})
            print('API',cap,case['id'],answer['status'],round(elapsed,2),flush=True)
        lookup = {c['id']:c for c in cases}
        save(destination/('checkpoint_'+filename),{'status':'api_collected_judge_pending','cap':cap,
             'live_settings':report['live_settings'],'api_results':results})
        for row in results:
            verdict,judge_seconds,raw,method,attempts = judge_with_retry(lookup[row['id']],row['answer']['response'],row['context'])
            row.update(judge=verdict,judge_s=judge_seconds,judge_method=method,raw_judge=raw,judge_invalid_attempts=attempts)
            if any(type(verdict.get(k)) is not int or verdict[k] not in (0,1,2)
                   for k in ('correctness','relevance','faithfulness')):
                raise ValueError('Invalid judge scores: '+row['id'])
            if 'UNKNOWN' in row['source_ids'] or row['answer']['status']=='service_unavailable':
                raise ValueError('API execution failed: '+row['id'])
        elapsed = [r['latency_s'] for r in results]
        report['sizes'][str(cap)] = {'lines':sum(len(d['content'].splitlines()) for d in snapshot),
            'documents':len(snapshot),'chunks':len(split[cap]),'selected_sql_threshold':float(selected),
            'measurement_protocol':'warm_api_then_judge_v2','warmup':warmup,
            'sql_threshold_sweep':sweep,'api_results':results,
            'sequential_qps':len(results)/sum(elapsed),'p50_ms':float(np.percentile(elapsed,50)*1000),
            'p95_ms':float(np.percentile(elapsed,95)*1000),
            'answer_rate':sum(r['answer']['status']=='answered' for r in results)/len(results)}
        if cap == 5000:
            if args.stream_smoke:
                stream = sessions[warm_case['profile_id']].post(api+'/api/v1/me/chat',json={'message':warm_case['question']},timeout=240)
                stream.raise_for_status()
                frames = [frame.splitlines() for frame in stream.text.strip().split('\n\n')]
                events = [dict(line.split(': ',1) for line in frame if ': ' in line) for frame in frames]
                complete = [json.loads(event['data']) for event in events if event.get('event')=='complete']
                if any(event.get('event')=='error' for event in events) or len(complete)!=1 or complete[0]['status']!='answered':
                    raise ValueError('Employee SSE did not complete successfully')
                if not complete[0].get('citations') or any(c['document_id'] not in ids for c in complete[0]['citations']):
                    raise ValueError('Employee SSE citations did not match the disposable corpus')
                report['sse_smoke'] = {'http_status':stream.status_code,'content_type':stream.headers.get('content-type'),
                                       'events':[event.get('event') for event in events], 'complete':complete[0]}
            report['run_completed_at'] = datetime.now(timezone.utc).isoformat()
            report['status'] = 'completed'
        save(destination/filename,report)
    report['run_completed_at'] = datetime.now(timezone.utc).isoformat()
    report['status'] = 'completed'
    save(destination/filename,report)
    connection.close()
    print('Project API evaluation completed',flush=True)


if __name__ == '__main__':
    main()
