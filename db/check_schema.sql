-- Kiểm chứng schema Onboarding Buddy Agent.
-- DDL nguồn nằm ở ARCHITECTURE.md §4.3; cách chạy file này ở §4.5.
-- Mọi dòng kết quả phải bắt đầu bằng "ok" — "FAIL" nghĩa là ràng buộc không còn chặn đúng.

\set ON_ERROR_STOP on
\set QUIET on
CREATE OR REPLACE FUNCTION must_fail(stmt text, label text) RETURNS text AS $$
BEGIN
    EXECUTE stmt;
    RETURN 'FAIL (không bị chặn): ' || label;
EXCEPTION WHEN others THEN
    RETURN 'ok  ' || label;
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION must_pass(stmt text, label text) RETURNS text AS $$
BEGIN
    EXECUTE stmt;
    RETURN 'ok  ' || label;
EXCEPTION WHEN others THEN
    RETURN 'FAIL (bị chặn nhầm): ' || label || ' -> ' || SQLERRM;
END $$ LANGUAGE plpgsql;

-- ---- dữ liệu mẫu ----
INSERT INTO staff (id, full_name, department) VALUES
  ('11111111-1111-1111-1111-111111111111','Chị Lan','HR'),
  ('22222222-2222-2222-2222-222222222222','Anh Minh','Khoa Nội'),
  ('33333333-3333-3333-3333-333333333333','Nguyễn Văn Nam','Khoa Nội');
INSERT INTO employees (id, staff_id, position, department, branch, contract_type, start_date)
VALUES ('aaaaaaaa-0000-0000-0000-000000000001','33333333-3333-3333-3333-333333333333',
        'Điều dưỡng','Khoa Nội','CS1','fulltime', DATE '2026-09-18');
INSERT INTO topics (key,name,volatility,owner_staff_id) VALUES
  ('day1-schedule','Lịch ngày 1','high','11111111-1111-1111-1111-111111111111'),
  ('leave-policy','Quy chế nghỉ phép','low',NULL);
INSERT INTO onboarding_plans (id, employee_id, status)
VALUES ('bbbbbbbb-0000-0000-0000-000000000001','aaaaaaaa-0000-0000-0000-000000000001','active');

\qecho '=== Ràng buộc nghiệp vụ ==='
SELECT must_fail($$INSERT INTO onboarding_plans (employee_id,status)
   VALUES ('aaaaaaaa-0000-0000-0000-000000000001','active')$$,
   'Chỉ 1 lộ trình active mỗi nhân viên');

SELECT must_pass($$INSERT INTO onboarding_plans (employee_id,status)
   VALUES ('aaaaaaaa-0000-0000-0000-000000000001','archived')$$,
   'Lộ trình cũ archived vẫn thêm được');

SELECT must_fail($$INSERT INTO plan_items (plan_id,title,phase,status)
   VALUES ('bbbbbbbb-0000-0000-0000-000000000001','X','day1','done')$$,
   'done phải có completed_at');

SELECT must_fail($$INSERT INTO plan_items (plan_id,source_key,title,phase)
   VALUES ('bbbbbbbb-0000-0000-0000-000000000001','k1','A','day1'),
          ('bbbbbbbb-0000-0000-0000-000000000001','k1','B','day1')$$,
   'source_key không trùng trong 1 plan');

SELECT must_pass($$INSERT INTO plan_items (plan_id,source_key,title,phase)
   VALUES ('bbbbbbbb-0000-0000-0000-000000000001',NULL,'HR thêm tay 1','day1'),
          ('bbbbbbbb-0000-0000-0000-000000000001',NULL,'HR thêm tay 2','day1')$$,
   'nhiều mục HR thêm tay (source_key NULL) vẫn được');

SELECT must_fail($$INSERT INTO tool_calls (tool_name,idempotency_key,request)
   VALUES ('create_task','K-1','{}'),('create_task','K-1','{}')$$,
   'idempotency_key duy nhất');

SELECT must_fail($$INSERT INTO escalations (employee_id,question,exclude_staff_id,assigned_staff_id)
   VALUES ('aaaaaaaa-0000-0000-0000-000000000001','Quản lý em...',
           '22222222-2222-2222-2222-222222222222','22222222-2222-2222-2222-222222222222')$$,
   'không gán phản ánh cho chính người bị phản ánh');

SELECT must_pass($$INSERT INTO escalations (employee_id,question,exclude_staff_id,assigned_staff_id)
   VALUES ('aaaaaaaa-0000-0000-0000-000000000001','Quản lý em...',
           '22222222-2222-2222-2222-222222222222','11111111-1111-1111-1111-111111111111')$$,
   'gán cho HR khác thì được');

SELECT must_fail($$INSERT INTO approvals (employee_id,kind,payload,sla_due_at,status)
   VALUES ('aaaaaaaa-0000-0000-0000-000000000001','system_access','{}',now(),'rejected')$$,
   'từ chối phải có lý do');

SELECT must_fail($$INSERT INTO reminders (employee_id,kind,template_key,scheduled_at,attempt)
   VALUES ('aaaaaaaa-0000-0000-0000-000000000001','overdue','t1',now(),4)$$,
   'không nhắc quá 3 lần');

SELECT must_fail($$INSERT INTO requirement_sets (name,position,department,contract_type,version)
   VALUES ('T',NULL,NULL,NULL,1),('T2',NULL,NULL,NULL,1)$$,
   'UNIQUE NULLS NOT DISTINCT chặn bộ yêu cầu trùng');

\qecho '=== Xuất xứ yêu cầu: có tài liệu thì phải có câu trích, và ngược lại ==='
SELECT must_fail($$INSERT INTO requirement_items
     (set_id,key,title,phase,offset_days,verify_by,weight,source_document_id)
   VALUES ('bbbbbbbb-0000-0000-0000-000000000001','k-doc','Y','day1',0,'self',1,'BX-START')$$,
   'tài liệu không có câu trích bị chặn');

SELECT must_fail($$INSERT INTO requirement_items
     (set_id,key,title,phase,offset_days,verify_by,weight,source_quote)
   VALUES ('bbbbbbbb-0000-0000-0000-000000000001','k-quote','Y','day1',0,'self',1,'câu không rõ nguồn')$$,
   'câu trích không có tài liệu bị chặn');

\qecho '=== Nguồn gốc mục lộ trình: agent không tạo được mục bắt buộc ==='
SELECT must_fail($$INSERT INTO plan_items (plan_id,title,phase,origin)
   VALUES ('bbbbbbbb-0000-0000-0000-000000000001','Y','day1','requirement')$$,
   'mục phủ yêu cầu phải có source_key');

SELECT must_fail($$INSERT INTO plan_items (plan_id,source_key,title,phase,origin,required)
   VALUES ('bbbbbbbb-0000-0000-0000-000000000001','k-opt','Y','day1','requirement',false)$$,
   'mục phủ yêu cầu luôn bắt buộc');

SELECT must_fail($$INSERT INTO plan_items (plan_id,title,phase,origin,required,verify_by)
   VALUES ('bbbbbbbb-0000-0000-0000-000000000001','Y','day1','agent',true,'self')$$,
   'mục của agent không được bắt buộc');

SELECT must_fail($$INSERT INTO plan_items (plan_id,title,phase,origin,required,verify_by)
   VALUES ('bbbbbbbb-0000-0000-0000-000000000001','Y','day1','agent',false,'system')$$,
   'mục của agent chỉ tự xác nhận (self)');

SELECT must_pass($$INSERT INTO plan_items (plan_id,title,phase,origin,required,verify_by)
   VALUES ('bbbbbbbb-0000-0000-0000-000000000001','Làm quen HIS','week1','agent',false,'self')$$,
   'mục agent không bắt buộc, self thì được');

SELECT must_fail($$INSERT INTO plan_items (plan_id,title,phase,origin)
   VALUES ('bbbbbbbb-0000-0000-0000-000000000001','Y','day1','llm')$$,
   'origin ngoài danh sách bị chặn');

\qecho '=== Nhập lô CV ==='
INSERT INTO users (id,staff_id,email,password_hash,role)
VALUES ('eeeeeeee-0000-0000-0000-000000000001','11111111-1111-1111-1111-111111111111','lan@x.vn','h','hr');
INSERT INTO intake_batches (id,created_by,roster_file)
VALUES ('ffffffff-0000-0000-0000-000000000001','eeeeeeee-0000-0000-0000-000000000001','ds.xlsx');

SELECT must_fail($$INSERT INTO intake_items (batch_id,flags)
   VALUES ('ffffffff-0000-0000-0000-000000000001', ARRAY['make_me_director'])$$,
   'cờ ngoài danh sách bị chặn');

SELECT must_fail($$INSERT INTO intake_items (batch_id,status)
   VALUES ('ffffffff-0000-0000-0000-000000000001','created')$$,
   'dòng created phải gắn nhân viên đã tạo');

SELECT must_fail($$INSERT INTO intake_items (batch_id,status,created_employee_id,cv_text)
   VALUES ('ffffffff-0000-0000-0000-000000000001','created','aaaaaaaa-0000-0000-0000-000000000001','CV còn đây')$$,
   'dòng created không được giữ văn bản CV');

SELECT must_fail($$INSERT INTO intake_items (batch_id,status,profile)
   VALUES ('ffffffff-0000-0000-0000-000000000001','rejected','{"skills":[]}')$$,
   'dòng rejected không được giữ hồ sơ năng lực');

SELECT must_pass($$INSERT INTO intake_items (batch_id,row_number,status,created_employee_id)
   VALUES ('ffffffff-0000-0000-0000-000000000001',1,'created','aaaaaaaa-0000-0000-0000-000000000001')$$,
   'dòng created đã xoá CV thì được');

SELECT must_fail($$INSERT INTO intake_items (batch_id,row_number,status,created_employee_id)
   VALUES ('ffffffff-0000-0000-0000-000000000001',2,'created','aaaaaaaa-0000-0000-0000-000000000001')$$,
   'một nhân viên không được tạo từ hai dòng');

\qecho '=== Kho RAG nghiên cứu / mô phỏng ==='
SELECT must_fail($$INSERT INTO research_rag_collections (namespace,collection,fingerprint,embedding_model)
   VALUES ('operational','x','f','m')$$,
   'namespace ngoài research/simulation bị chặn');

SELECT must_pass($$INSERT INTO research_rag_collections (namespace,collection,fingerprint,embedding_model)
   VALUES ('simulation','onboarding-v1','f','local:m')$$,
   'collection simulation hợp lệ');

SELECT must_fail($$INSERT INTO research_rag_chunks (namespace,collection,chunk_id,record_id,content,metadata,embedding_model,embedding,search_text)
   VALUES ('simulation','khong-ton-tai','c1','BX-START','x','{}','local:m','[1,0,0]','x')$$,
   'đoạn trỏ tới collection không tồn tại bị chặn');

SELECT must_pass($$INSERT INTO research_rag_chunks (namespace,collection,chunk_id,record_id,content,metadata,embedding_model,embedding,search_text)
   VALUES ('simulation','onboarding-v1','c1','BX-START','x','{}','local:m','[1,0,0]','tiep nhan ngay dau')$$,
   'đoạn thuộc collection có thật thì được, vector không cố định số chiều');

SELECT must_fail($$INSERT INTO notices (body,author_staff_id,authority,effective_from,expires_at)
   VALUES ('x','11111111-1111-1111-1111-111111111111','HR',now(),now()- interval '1h')$$,
   'thông báo nhanh phải có cửa sổ hiệu lực hợp lệ');

CREATE FUNCTION v(seed float) RETURNS vector AS
$$ SELECT ('[' || string_agg(seed::text, ',') || ']')::vector FROM generate_series(1,1536) $$
LANGUAGE sql;

-- 4 tài liệu: chỉ D1 hợp lệ với hồ sơ (Khoa Nội, fulltime, CS1)
INSERT INTO documents (id,title,topic_key,scope,status,effective_from,effective_to) VALUES
 ('dddddddd-0000-0000-0000-000000000001','D1 áp dụng tất cả','leave-policy','{}','active',DATE '2026-01-01',NULL),
 ('dddddddd-0000-0000-0000-000000000002','D2 chỉ thực tập sinh','leave-policy','{"contract_type":["intern"]}','active',DATE '2026-01-01',NULL),
 ('dddddddd-0000-0000-0000-000000000003','D3 bản cũ','leave-policy','{}','superseded',DATE '2025-01-01',NULL),
 ('dddddddd-0000-0000-0000-000000000004','D4 hết hiệu lực','leave-policy','{}','active',DATE '2025-01-01',DATE '2026-06-30');
INSERT INTO doc_chunks (document_id,ord,content,embedding)
SELECT id,1,title,v(0.1) FROM documents;

\qecho '=== Truy vấn RAG (§4.4) — chỉ D1 được trả về ==='
SELECT d.title, t.volatility
FROM doc_chunks c
JOIN documents d ON d.id = c.document_id
JOIN topics    t ON t.key = d.topic_key
WHERE d.status = 'active'
  AND d.effective_from <= current_date
  AND (d.effective_to IS NULL OR d.effective_to >= current_date)
  AND (NOT d.scope ? 'department'    OR d.scope->'department'    ? 'Khoa Nội')
  AND (NOT d.scope ? 'contract_type' OR d.scope->'contract_type' ? 'fulltime')
  AND (NOT d.scope ? 'branch'        OR d.scope->'branch'        ? 'CS1')
ORDER BY c.embedding <=> v(0.1)
LIMIT 20;

-- ---- sinh lại lộ trình (§4.4) ----
INSERT INTO requirement_sets (id,name,position,department,contract_type,version)
VALUES ('cccccccc-0000-0000-0000-000000000001','ĐD Khoa Nội v2','Điều dưỡng','Khoa Nội','fulltime',2);
INSERT INTO requirement_items (set_id,key,title,phase,offset_days,verify_by,weight) VALUES
 ('cccccccc-0000-0000-0000-000000000001','health-check','Nộp giấy khám sức khoẻ','day1',0,'approver',2),
 ('cccccccc-0000-0000-0000-000000000001','his-access','Cấp tài khoản HIS','day1',0,'system',3),
 ('cccccccc-0000-0000-0000-000000000001','infection-training','Đào tạo kiểm soát nhiễm khuẩn','week1',7,'system',3);

-- lộ trình cũ: health-check ĐÃ XONG, his-access đang chờ, một mục agent đã xong, một mục agent chưa xong
INSERT INTO plan_items (plan_id,source_key,origin,title,phase,status,completed_at,required,verify_by) VALUES
 ('bbbbbbbb-0000-0000-0000-000000000001','health-check','requirement','Nộp giấy khám sức khoẻ','day1','done', TIMESTAMPTZ '2026-09-18 08:40+07',true,'approver'),
 ('bbbbbbbb-0000-0000-0000-000000000001','his-access','requirement','Cấp tài khoản HIS','day1','waiting_approval',NULL,true,'system'),
 ('bbbbbbbb-0000-0000-0000-000000000001',NULL,'agent','Đọc quy trình Khoa Nội','preboarding','done', TIMESTAMPTZ '2026-09-17 20:00+07',false,'self'),
 ('bbbbbbbb-0000-0000-0000-000000000001',NULL,'agent','Kèm cặp với mentor','week1','pending',NULL,false,'self');

INSERT INTO onboarding_plans (id,employee_id,requirement_set_id,revision,status)
VALUES ('bbbbbbbb-0000-0000-0000-000000000002','aaaaaaaa-0000-0000-0000-000000000001',
        'cccccccc-0000-0000-0000-000000000001',2,'draft');

\qecho '=== Sinh lại lộ trình (§4.4) — bước 1: mang sang mọi mục đã xong ==='
INSERT INTO plan_items (plan_id, source_key, origin, title, description, phase, due_at,
                        verify_by, required, weight, status, completed_at, completed_by,
                        evidence, topic_key, rationale)
SELECT 'bbbbbbbb-0000-0000-0000-000000000002', source_key, origin, title, description, phase, due_at,
       verify_by, required, weight, status, completed_at, completed_by,
       evidence, topic_key, rationale
FROM plan_items
WHERE plan_id = 'bbbbbbbb-0000-0000-0000-000000000001' AND status = 'done';

SELECT source_key, origin, status, completed_at::date AS xong_ngay
FROM plan_items WHERE plan_id = 'bbbbbbbb-0000-0000-0000-000000000002'
ORDER BY title;

\qecho '=== Bước 2: yêu cầu của bộ mới chưa được mục đã xong nào phủ ==='
CREATE TEMP TABLE uncovered AS
SELECT ri.key
FROM requirement_items ri
WHERE ri.set_id = 'cccccccc-0000-0000-0000-000000000001'
  AND NOT EXISTS (SELECT 1 FROM plan_items p
                  WHERE p.plan_id = 'bbbbbbbb-0000-0000-0000-000000000002' AND p.source_key = ri.key);
SELECT key FROM uncovered ORDER BY key;

\qecho '=== Kiểm chứng ==='
SELECT CASE WHEN (SELECT status FROM plan_items
                  WHERE plan_id='bbbbbbbb-0000-0000-0000-000000000002' AND source_key='health-check')='done'
            THEN 'ok  yêu cầu đã xong được giữ nguyên' ELSE 'FAIL mất tiến độ' END;
SELECT CASE WHEN EXISTS (SELECT 1 FROM plan_items
                  WHERE plan_id='bbbbbbbb-0000-0000-0000-000000000002' AND origin='agent' AND status='done')
            THEN 'ok  mục agent đã xong cũng được giữ' ELSE 'FAIL' END;
SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM plan_items
                  WHERE plan_id='bbbbbbbb-0000-0000-0000-000000000002' AND status <> 'done')
            THEN 'ok  mục chưa xong không mang sang (sẽ sinh lại)' ELSE 'FAIL' END;
SELECT CASE WHEN (SELECT array_agg(key ORDER BY key) FROM uncovered) = ARRAY['his-access','infection-training']
            THEN 'ok  chỉ yêu cầu chưa xong cần sinh lại' ELSE 'FAIL' END;

\qecho '=== Xong. Mọi dòng phải bắt đầu bằng "ok". ==='
