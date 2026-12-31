"""Publish measured benchmark results only after the completeness gate passes."""
import json
from scripts.evaluate_rag_sizes import OUT, save, validate_report


def main():
    report = json.loads((OUT / 'report.json').read_text(encoding='utf-8'))
    cases = json.loads((OUT / 'golden.json').read_text(encoding='utf-8'))
    validate_report(report, cases)
    results = {}
    table = []
    for cap in (3000, 5000):
        for mode in ('scoped', 'unscoped_ablation'):
            sweep = report['thresholds'][f'{cap}_{mode}']
            threshold = sweep['selected_on_calibration']
            test = sweep['results'][str(threshold)]['test']
            results[f'{cap}_{mode}'] = {'threshold': threshold, 'test': test}
            table.append(f"| {report['data'][str(cap)]['lines']} | {mode} | {threshold:.2f} | "
                         f"{test['recall_at_3']:.1%} | {test['precision_at_3']:.1%} | "
                         f"{test['mrr']:.3f} | {test['negative_rejection']:.1%} | "
                         f"{test['queries_per_second']:.2f} | {test['p95_ms']:.1f} |")
    answer_scores = {}
    for cap in (3000, 5000):
        rows = [r for r in report['answer_eval'] if r['cap'] == cap]
        answer_scores[str(cap)] = {
            'cases': len(rows), 'errors': 0,
            'normalized_mean_scores': {
                key: sum(r['judge'][key] for r in rows) / (2 * len(rows))
                for key in ('correctness', 'relevance', 'faithfulness')},
            'exact_full_correctness_rate': sum(r['judge']['correctness'] == 2 for r in rows) / len(rows)}
    summary = {'status': 'execution_complete', 'date': report['date'],
               'generation_protocol': report.get('generation_protocol'),
               'judge_protocol': report.get('judge_protocol'),
               'run_started_at': report.get('run_started_at'),
               'run_completed_at': report.get('run_completed_at'),
               'prepared': report['data'], 'size_threshold_results': results,
               'fresh_answer_judge': answer_scores, 'recommended_production_threshold': None,
               'blockers': [], 'quality_status': 'not_approved_for_production',
               'human_review_pending': True, 'limits': report['limits']}
    save(OUT / 'summary.json', summary)
    judge_lines = []
    for cap, result in answer_scores.items():
        scores = result['normalized_mean_scores']
        judge_lines.append(f"| {int(cap)-1} | {result['cases']} | {scores['correctness']:.1%} | "
                           f"{scores['relevance']:.1%} | {scores['faithfulness']:.1%} | 0 |")
    thresholds = sorted({float(t) for sweep in report['thresholds'].values() for t in sweep['results']})
    text = f'''# Report eval RAG — {report['date']} ({report['embedding_model']}, {report['dimensions']} chiều)

## Kết luận

Embedding, quét ngưỡng {thresholds[0]:.2f}–{thresholds[-1]:.2f} (bước 0,05), truy xuất và chấm câu test
trên hai bộ 2.999/4.999 dòng. Ngưỡng bên dưới là kết quả dense cosine chạy riêng script,
chưa là ngưỡng khuyến nghị cho PostgreSQL hybrid hoặc bằng chứng độ chính xác sản phẩm.
Lượt cũ bằng model local AITeamVN (05/10/2026) giữ ở eval/results/rag-size-2026-10-05.

## Truy xuất: tập test độc lập với chọn ngưỡng

| Dòng | Bộ lọc | Ngưỡng calibration | Recall@3 | Precision@3 | MRR | Từ chối câu âm | QPS* | p95 ms* |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
''' + '\n'.join(table) + '''

*QPS và độ trễ là thời gian embedding chia bình quân theo batch cộng xếp hạng
trong RAM, không phải tốc độ web/API. Xem report.json để đọc cả 8 ngưỡng,
calibration/test, nguồn trả về và điểm từng câu.

## Sinh câu trả lời và chấm hồi quy

| Dòng | Câu test | Đúng đáp án* | Liên quan* | Có căn cứ* | Lỗi chấm |
|---:|---:|---:|---:|---:|---:|
''' + '\n'.join(judge_lines) + f'''

*Điểm trung bình chuẩn hóa từ thang 0/1/2, không phải accuracy được người
xác minh. Cùng Llama 3.1 sinh và chấm có thiên lệch tương quan; cần người rà
lại câu trả lời và lý do chấm trong report.json, rồi dùng judge độc lập.
Hai câu âm mỗi bộ được chấm bằng quy tắc: trả đúng lời từ chối chuẩn và không
có nguồn. Các câu dương vẫn dùng LLM chấm. Tập test đã được xem khi sửa lỗi;
đây là hồi quy chẩn đoán, không còn là tập holdout chưa được xem cho sinh/chấm.
PASS kiểm tra thực thi chỉ xác nhận đủ kết quả hợp lệ, không ép điểm chất lượng.

## Chiến thuật dữ liệu và giới hạn

Bộ nhỏ là tiền tố nội dung của bộ lớn, không nhân bản. Dòng là dòng văn bản
không rỗng sau trích xuất, không phải dòng JSON hoặc token. Phần nguồn cuối
có thể bị cắt ở ranh giới dòng. Có 17 câu dương với đáp án nguồn BX giả lập,
6 câu âm ngoài phạm vi; chia 15 calibration/8 test. Mốc hiệu lực cố định
2026-09-30. Model {report['embedding_model']}, {report['dimensions']} chiều, chunk 400 token,
overlap 60. Tài liệu Từ Dũ là dữ liệu nghiên cứu/nhiễu, không phải chính sách BX
đã duyệt. Bộ scoped lọc tổ chức/đối tượng/phạm vi; unscoped cố ý bỏ lọc.

Thiết kế phù hợp cho kiểm tra hồi quy ban đầu, chưa đủ để công bố accuracy
trên tài liệu thật. Cần bổ sung câu âm khó cùng chủ đề, câu đa nguồn, bản hết
hiệu lực, nguồn thật có người duyệt và đo API hybrid với cùng tập test.
Không chọn lại ngưỡng bằng điểm test hoặc tự sửa đáp án để nâng điểm.

## Cách chạy lại

```powershell
python -m scripts.run_rag_size_eval
python -m scripts.summarize_rag_size_eval
python -m pytest tests/test_rag_size_eval.py -q
```

Runner cần backend image đã build, OPENAI_API_KEY (embedding text-embedding-3-small)
và Ollama llama3.1:latest. Vector OpenAI cache ở data/rag-cache nên chạy lại không trả phí lần hai.
Không commit vectors.npz. Hai corpus kèm theo chạy lại được khi không có
source_blocks.json. Lệnh summarize chỉ ghi report sau khi kiểm tra đầy đủ PASS.
'''
    (OUT / 'README.md').write_text(text, encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
