from hybrid_qa_service.ingestion.qa_converter import QAJsonConverter


def test_convert_simplified_qa_to_documents():
    converter = QAJsonConverter()
    docs = converter.convert_one(
        {
            "id": "faq-1",
            "standard_question": "如何重置密码？",
            "similar_questions": ["怎么改密码？", "忘记密码怎么办？"],
            "answer": "进入设置中心重置密码。",
            "category": "account",
            "source": "mysql_faq",
            "priority": 100,
            "language": "zh",
            "tenant": "demo",
        }
    )
    assert len(docs) == 3
    assert docs[0].metadata["is_main_question"] is True
    assert docs[1].source_id == "faq-1"
    assert all(doc.answer == "进入设置中心重置密码。" for doc in docs)


def test_convert_legacy_qa_to_documents():
    converter = QAJsonConverter()
    docs = converter.convert_one(
        {
            "question_id": "legacy-1",
            "question_content": "车辆 OTA 如何升级？",
            "similar_question_list": [{"similar_id": "s1", "similar_question": "怎样进行 OTA 更新？", "is_delete": 0}],
            "answer_content_list": [{"answer_content": "保持联网后点击系统升级。"}],
            "category_all_name": "vehicle.ota",
            "status": 1,
            "valid_begin_time": "2024-01-01 00:00:00",
            "valid_end_time": "2099-01-01 00:00:00",
            "source": "mysql_knowledge",
        }
    )
    assert len(docs) == 2
    assert docs[0].topic == "vehicle.ota"
    assert docs[0].metadata["qa_group_id"] == "legacy-1"
    assert docs[1].metadata["similar_id"] == "s1"
