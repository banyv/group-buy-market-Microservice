from s_pay_agent.core import ModelApiStyle
from s_pay_agent.llm import OpenAICompatibleAgentModel
from s_pay_agent.llm.model_gateway import SYSTEM_PROMPT


def test_model_gateway_reads_responses_api_output_text() -> None:
    payload = {
        "output": [
            {
                "type": "message",
                "content": [{"type": "output_text", "text": '{"action":"finish"}'}],
            }
        ]
    }

    content = OpenAICompatibleAgentModel._response_content(payload, ModelApiStyle.RESPONSES)

    assert content == '{"action":"finish"}'


def test_model_system_prompt_specifies_nested_finish_action_contract() -> None:
    assert '"action": "collect_order_path"' in SYSTEM_PROMPT
    assert '"action": "finish"' in SYSTEM_PROMPT
    assert '"diagnosis": {' in SYSTEM_PROMPT
    assert '"priority": "HIGH|MEDIUM|LOW"' in SYSTEM_PROMPT
    assert "未支付订单已取消/已释放锁定资源" in SYSTEM_PROMPT
