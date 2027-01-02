import chat_service


def test_both_prompts_ask_for_the_year_and_for_a_vague_question_to_be_named():
    for prompt in (chat_service.RAG_PROMPT, chat_service.SOURCES_ONLY_PROMPT):
        system = prompt.messages[0].prompt.template
        assert chat_service.DATE_AND_VAGUE_RULES in system
        assert "give its year" in system and "ask which one they mean" in system
