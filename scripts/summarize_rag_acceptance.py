"""Validate completed real-API measurements and publish an advisory acceptance report."""
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'eval/results/rag-acceptance-2026-10-06'
GOLDEN = ROOT / 'eval/results/rag-size-2026-10-05/golden.json'


def summarize(report, cases):
    assert report['status'] == 'completed'
    assert report['auth_without_cookie_status'] == 401
    if 'sse_smoke' in report:
        stream=report['sse_smoke']
        assert stream['http_status']==200 and 'text/event-stream' in stream['content_type']
        assert stream['events'].count('complete')==1 and 'error' not in stream['events']
        assert stream['complete']['status']=='answered' and stream['complete']['citations']
        corpus=json.loads((GOLDEN.parent/'corpus_under_5000.json').read_text(encoding='utf-8'))
        known={str(uuid5(NAMESPACE_URL,'acceptance:'+d['id'])) for d in corpus}
        assert all(c['document_id'] in known for c in stream['complete']['citations'])
    expected = {c['id'] for c in cases if c['split'] == 'test'}
    positive = {c['id'] for c in cases if c['expected_document_ids']}
    expected_sources = {c['id']:set(c['expected_document_ids']) for c in cases}
    output = {'settings':report['live_settings'], 'sizes':{}}
    assert set(report['sizes']) == {'3000','5000'}
    for cap, result in report['sizes'].items():
        rows = result['api_results']
        assert result['lines'] < int(cap)
        assert len(rows) == len(expected) and {r['id'] for r in rows} == expected
        assert all(r['http_status']==200 and 'UNKNOWN' not in r['source_ids'] for r in rows)
        assert all(r['answer']['status'] != 'service_unavailable' for r in rows)
        assert all(type(r['judge'][k]) is int and r['judge'][k] in (0,1,2)
                   for r in rows for k in ('correctness','relevance','faithfulness'))
        positives = [r for r in rows if r['id'] in positive]
        negatives = [r for r in rows if r['id'] not in positive]
        threshold = str(result['selected_sql_threshold'])
        output['sizes'][cap] = {
            'cases':len(rows), 'unique_positive_cases':len(positives),
            'fully_correct_count':sum(r['judge']['correctness']==2 for r in rows),
            'fully_correct_rate':sum(r['judge']['correctness']==2 for r in rows)/len(rows),
            'positive_fully_correct_rate':sum(r['judge']['correctness']==2 for r in positives)/len(positives),
            'positive_answer_coverage':sum(r['answer']['status']=='answered' for r in positives)/len(positives),
            'expected_citation_source_coverage':sum(len(set(r['source_ids']) & expected_sources[r['id']])/len(expected_sources[r['id']]) for r in positives)/len(positives),
            'negative_api_rejection':sum(r['answer']['status'] in ('out_of_scope','insufficient_evidence') for r in negatives)/len(negatives),
            'normalized_rubric_scores':{k:sum(r['judge'][k] for r in rows)/(2*len(rows))
                                      for k in ('correctness','relevance','faithfulness')},
            'positive_normalized_rubric_scores':{k:sum(r['judge'][k] for r in positives)/(2*len(positives))
                                               for k in ('correctness','relevance','faithfulness')},
            **{k:result[k] for k in ('lines','documents','chunks','selected_sql_threshold','sequential_qps','p50_ms','p95_ms')},
            'retrieval_test_at_selected':result['sql_threshold_sweep'][threshold]['test'],
            'measurement_protocol':result.get('measurement_protocol','interleaved_judge_before_warmup'),
        }
    return output


def main():
    cases = json.loads(GOLDEN.read_text(encoding='utf-8'))
    sources = ['project_api_before_scope_fix','project_api_stress_before_scope_fix',
               'project_api','project_api_stress','project_api_deployed_defaults']
    summary = {name:summarize(json.loads((OUT/(name+'.json')).read_text(encoding='utf-8')),cases)
               for name in sources if (OUT/(name+'.json')).exists()}
    assert 'project_api' in summary and 'project_api_stress' in summary
    payload = {'verdict':'technical_checks_pass_quality_and_data_acceptance_conditional',
               'production_threshold_recommendation':None,'human_review_pending':True,
               'unique_test_questions':8,'runs':summary}
    (OUT/'summary.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    table = []
    failed_examples=[]
    labels={'project_api':'Lọc tổ chức — 0.30/top3','project_api_stress':'Nhiễu cùng BX — 0.30/top3',
            'project_api_deployed_defaults':'Mặc định vận hành — 0.35/top5'}
    for name in ('project_api','project_api_stress','project_api_deployed_defaults'):
        if name not in summary:continue
        for cap,row in summary[name]['sizes'].items():
            score=row['normalized_rubric_scores']
            table.append(f"| {labels[name]} | {row['lines']} | {row['fully_correct_count']}/8 | {row['positive_answer_coverage']:.0%} | {score['correctness']:.1%} | {score['relevance']:.1%} | {score['faithfulness']:.1%} | {row['sequential_qps']:.3f} | {row['p95_ms']/1000:.2f}s | {row['selected_sql_threshold']:.2f} |")
        raw=json.loads((OUT/(name+'.json')).read_text(encoding='utf-8'))
        for row in raw['sizes']['5000']['api_results']:
            if row['judge']['correctness'] < 2:
                failed_examples.append(f"- {labels[name]}, {row['id']}: **{row['question']}**\n  - Chuẩn: {row['reference']}\n  - API: {row['answer']['response']}\n  - Correctness: {row['judge']['correctness']}/2; nguồn: {', '.join(row['source_ids']) or 'không có'}.")
    text = '''# Nghiệm thu RAG — 06/10/2026

Kết luận: kiểm tra kỹ thuật đã chạy được trên project thật; chưa đủ bằng chứng để nghiệm thu độ chính xác sản xuất hoặc chốt một ngưỡng cho kho BX 3–5 nghìn dòng.

## Kết quả API thật

Đăng nhập bằng tài khoản fixture qua HTTP, cookie thật, DEV_BYPASS_AUTH=0; không có cookie trả 401. API chạy trên PostgreSQL tạm đã migrate, dùng repository và agent thật, embedding Vietnamese_Embedding_v2 1024 chiều và Ollama llama3.1:latest. Dữ liệu nạp bằng vector cache đã kiểm fingerprint; không kiểm chứng UI upload hay luồng ingest file trong phép đo này.

Kho vận hành hiện chỉ có **1 tài liệu active / 1 chunk**, còn **2 tài liệu staging / 6 chunks**; toàn bộ 7 vector cùng model local và 1024 chiều (`operational_inventory.json`, kiểm tra chỉ đọc). Kho này khác corpus benchmark trong DB tạm. Vì vậy điểm eval không đại diện cho khả năng trả lời của kho đang phục vụ web; cần HR rà soát rồi phát hành các tài liệu staging và bổ sung nguồn còn thiếu. Không tự phát hành tài liệu để nâng điểm.

| Phép đo | Dòng | Đúng đầy đủ theo judge | Trả lời câu dương | Điểm correctness /2 | Relevance /2 | Faithfulness /2 | Query/s | p95 | Ngưỡng chọn từ SQL calibration |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
'''+'\n'.join(table)+'''

`project_api`: metadata phạm vi gốc, cấu hình thử nghiệm 0.30, top_k=3. `project_api_stress`: tài liệu nhiễu ngoài tổ chức được gán BX chỉ trong DB tạm để kiểm tra nhiễu cùng phạm vi. Đây không phải tài liệu nghiệp vụ đã duyệt. `project_api_deployed_defaults` (nếu có): cấu hình vận hành 0.35, top_k=5. Ngưỡng SQL vẫn được đo trên top 3 và không phải cấu hình tự động áp dụng.

Hai cấu hình API thay cả ngưỡng và top_k, nên chưa cô lập tác động từng biến. Cần grid ngưỡng × top_k trên calibration hợp lệ rồi đánh giá holdout mới; không kết luận một cấu hình tốt hơn trong sản xuất từ 8 câu này.

“Đúng đầy đủ” là tỷ lệ judge cho correctness=2; “điểm correctness /2” là tổng điểm chia 2N, không phải tỷ lệ câu đúng. Chỉ có 8 câu test duy nhất, gồm 6 câu dương và 2 câu âm; lặp trên hai kích thước không tạo ra 16 câu độc lập. Query/s là một client tuần tự, p95 lấy từ 8 request đã warmup; chưa phải tải đồng thời hay SLO. Lượt trước sửa xen kẽ judge và API nên độ trễ trước/sau không so trực tiếp.

API có câu từ chối ngoài phạm vi khác chuỗi đáp án chuẩn “không có bằng chứng”; judge có thể chấm thấp relevance của câu từ chối hợp lệ. Giữ nguyên raw judge, không sửa điểm để đạt pass. `summary.json` tách điểm câu dương và tỷ lệ API từ chối câu âm; người duyệt phải kiểm tra bất nhất này trước khi dùng điểm tổng để so sánh chất lượng.

## Kiểm chứng hệ thống và sửa lỗi

- Toàn bộ suite trên working tree: **414 passed, 1 skipped**, gồm opt-in PostgreSQL. OCR thật chưa chạy vì thiếu môi trường/fixture. `pytest-workspace.log` là bằng chứng; không đồng nhất working tree có thay đổi khác với toàn bộ nhánh đã commit.
- Chỉ các thay đổi nghiệm thu trên checkout sạch: **406 passed, 1 skipped** (`pytest-scoped.log`), gồm hai test mới cho retry JSON bị cắt của judge. Lượt đầu lỗi DNS tải tokenizer; chạy lại với cache tokenizer có hash kiểm chứng, không bỏ test hay đổi assertion để vượt lỗi mạng.
- Schema SQL: **34 OK, 0 FAIL** (`schema.log`); DB nghiệm thu cũng chạy migrations.
- FE /hr, BE /health, đăng nhập HR qua proxy FE và đọc session: HTTP **200** (`live_smoke.json`).
- Sửa bộ lọc onboarding để câu về nội quy, sinh viên/thực tập, phần mềm và tài liệu, gồm dạng không dấu, đi tới retrieval; vẫn chặn câu không liên quan và prompt injection. Lưu nguyên báo cáo trước sửa để đối chiếu coverage.
- Sửa route dùng Role enum; cô lập worker OCR khỏi test manual rollback vì worker riêng không thấy fixture chưa commit. Test vẫn kiểm tra ảnh mới vô hiệu hóa quyết định cũ, đồng thời cho phép metadata auto-run hiện hành. Không tuyên bố OCR/issuer tự động đã được nghiệm thu.
- Docker hoạt động trở lại sau khôi phục runtime socket; lỗi cold-start tái diễn chưa có bằng chứng đã sửa bền vững. Không tắt bảo vệ Windows.
- Rebuild đầy đủ từ thư viện mới thất bại do DNS tên miền PyTorch; thử override DNS cho build cũng làm mất cache và vướng DNS Debian. Backend cuối cùng được rebuild source trên image local đã kiểm thử, giữ bộ thư viện cũ. Web chạy được; cài mới từ đầu chưa được nghiệm thu. `runtime_manifest.json` giữ image ID trước/sau và phương thức dựng.
- Runner lưu checkpoint câu trả lời API trước khi chấm. Nếu judge trả JSON bị cắt, thử lại cùng rubric với output budget 768/1536 token rồi dừng nếu vẫn lỗi; không sửa điểm hay tạo verdict giả. Báo cáo lưu raw judge và các attempt JSON lỗi khi có.

## Đánh giá chiến thuật dữ liệu và ngưỡng

Hai corpus có 2.999 / 4.999 dòng, 135 / 164 tài liệu, 200 / 315 chunks. Cả hai chỉ có **15 tài liệu, 15 dòng thuộc BX**; còn 1 dòng BY và 2.983 / 4.983 dòng nhiễu TuDu. Phạm vi tổ chức loại phần tăng thêm trước xếp hạng, nên Recall giống nhau chưa chứng minh khả năng chịu tăng tri thức BX. Phép stress là kiểm tra metadata có chủ đích, không thay thế một corpus BX thực tế đã duyệt.

SQL chọn ngưỡng trên 15 câu calibration, quét 0.15 đến 0.50 bước 0.05; giữ top 3 nếu best cosine qua ngưỡng, khớp cách repository vận hành gate cả danh sách. Một câu calibration BY không tương thích tenant BX cố định của vận hành: giới hạn Recall calibration 10/11. Phải sửa thiết kế tập calibration theo tenant trước khi quyết định ngưỡng sản xuất. Không thay đáp án chuẩn để nâng điểm.

Repository vận hành là dense cosine PostgreSQL; research_rag có hybrid/RRF riêng. Ngày hiệu lực API là ngày chạy, offline cố định 30/09/2026. Kết quả này không đo hybrid. Không tự đổi cấu hình vận hành sang ngưỡng thử nghiệm.

Golden có 23 câu tổng: 15 calibration, 8 test, 17 câu dương và 6 câu âm khá dễ. Tập test đã được đọc khi debug nên là regression set, không còn holdout độc lập. Cùng Llama tạo và chấm câu trả lời; kết quả judge chỉ tham khảo, cần người duyệt và judge độc lập. Faithfulness không kiểm chứng thực tế ngoài nguồn.

## Bàn giao và điều kiện nghiệm thu tiếp

1. Duyệt `golden.json`: thêm required_facts, acceptable_alternatives, forbidden_claims, source spans; rà câu E010 có yêu cầu người quản lý trong đáp án nhưng câu hỏi chỉ hỏi biểu mẫu.
2. Xây hai kho BX có dung lượng tri thức thực 3k/5k, bảo toàn vị trí/phòng ban/phiên bản/ngày hiệu lực; tách rõ dữ liệu giả lập với chính sách được duyệt.
3. Bổ sung hard negatives cùng chủ đề nhưng thiếu bằng chứng, sai phòng ban/role, hết hiệu lực, phiên bản xung đột, injection và câu không dấu.
4. Tách theo nhóm chủ đề/tài liệu để tránh leakage; chọn ngưỡng trên calibration, khóa ngưỡng rồi chạy holdout mới. Báo cáo positive coverage, Recall@3, MRR, false acceptance, fully-correct rate và điểm relevance/faithfulness riêng.
5. Dùng judge khác model, người duyệt kiểm tra các câu sai/chấm không chắc và một mẫu câu đúng; chạy load test với số client và mục tiêu độ trễ được thống nhất.

Đầu vào: [golden câu hỏi/đáp án](../rag-size-2026-10-05/golden.json), [nguồn đóng băng](../../datasets/rag-size/). Bằng chứng: `summary.json`, bốn báo cáo API trước/sau và stress, thêm báo cáo cấu hình mặc định nếu có. Mỗi báo cáo có câu hỏi, đáp án chuẩn, câu trả lời, citation, raw judge, sweep ngưỡng và thời gian chạy.

Chạy lại theo hướng dẫn đầu `scripts/evaluate_rag_project.py`: tạo DB **p145_rag_accept_*** riêng, migrate, chạy API trỏ đúng DB, truyền cùng ngưỡng/top_k cho runner và API. `--include-stress` đo hai biến thể; `--output-label deployed_defaults` giữ báo cáo cấu hình mặc định riêng. Sau đó chạy `python -m scripts.summarize_rag_acceptance`. Không chạy runner trên DB vận hành.
'''
    text+='\n## Câu chưa đạt đầy đủ trên bộ 4.999 dòng\n\n'+'\n\n'.join(failed_examples)+'\n'
    (OUT/'README.md').write_text(text,encoding='utf-8')
    print('Validated completed API reports; published summary.json and README.md')


if __name__=='__main__':main()
