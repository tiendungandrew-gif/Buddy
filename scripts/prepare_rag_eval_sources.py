import json
from pathlib import Path
from pypdf import PdfReader
root=Path('data/BV_Tu_Du_RAG'); out=Path('eval/results/rag-size-2026-10-05')
blocks=[]; seen=set();errors=[]
for p in sorted(root.rglob('*')):
    if p.suffix.lower() not in ('.txt','.pdf'):continue
    try:
        if p.suffix.lower()=='.pdf':
            parts=[(i+1,page.extract_text() or '') for i,page in enumerate(PdfReader(p).pages)]
        else:parts=[(None,p.read_text(encoding='utf-8',errors='replace'))]
        for page,content in parts:
            lines=[line.strip() for line in content.splitlines() if line.strip()]
            text='\n'.join(lines)
            if len(text)<80 or text in seen:continue
            seen.add(text);blocks.append({'id':f'REAL-{len(blocks)+1:04}', 'title':p.stem,'content':text,'path':str(p),'page':page,'organization':'Bệnh viện Từ Dũ','research_only':True})
    except Exception as exc:errors.append({'path':str(p),'error':type(exc).__name__})
(out/'source_blocks.json').write_text(json.dumps({'blocks':blocks,'errors':errors},ensure_ascii=False),encoding='utf-8')
print('blocks',len(blocks),'nonempty lines',sum(len(b['content'].splitlines()) for b in blocks),'errors',len(errors))
