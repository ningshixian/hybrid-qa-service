CREATE TABLE IF NOT EXISTS source_knowledge (
    id VARCHAR(64) PRIMARY KEY,
    payload JSON NOT NULL,
    source_type VARCHAR(32) NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_deleted TINYINT NOT NULL DEFAULT 0
);

INSERT INTO source_knowledge (id, payload, source_type, updated_at, is_deleted) VALUES
(
  'faq-100',
  JSON_OBJECT(
    'id', 'faq-100',
    'standard_question', '如何重置密码？',
    'similar_questions', JSON_ARRAY('忘记密码怎么办？', '怎么修改我的密码？'),
    'answer', '进入账户设置，选择安全中心，然后重置密码。',
    'category', 'account',
    'source', 'mysql_faq',
    'tags', JSON_ARRAY('password', 'account'),
    'priority', 100,
    'language', 'zh',
    'tenant', 'demo'
  ),
  'faq',
  NOW(),
  0
),
(
  'kb-legacy-001',
  JSON_OBJECT(
    'question_id', 'kb-legacy-001',
    'question_content', '车辆 OTA 如何升级？',
    'similar_question_list', JSON_ARRAY(JSON_OBJECT('similar_id', 'kb-legacy-001-s1', 'similar_question', '怎样进行 OTA 更新？', 'is_delete', 0)),
    'answer_content_list', JSON_ARRAY(JSON_OBJECT('answer_id', 'ans-001', 'answer_content', '请在车辆联网状态下进入设置，选择系统升级后按提示完成。', 'status', 1, 'valid_begin_time', '2024-01-01 00:00:00', 'valid_end_time', '2099-01-01 00:00:00', 'is_delete', 0)),
    'category_all_name', 'vehicle.ota',
    'status', 1,
    'valid_begin_time', '2024-01-01 00:00:00',
    'valid_end_time', '2099-01-01 00:00:00',
    'source', 'mysql_knowledge',
    'base_name', 'demo'
  ),
  'knowledge',
  NOW(),
  0
);
