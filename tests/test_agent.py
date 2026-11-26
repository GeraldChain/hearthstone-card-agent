import asyncio
import json
from types import SimpleNamespace

from hearthstone_agent.agent import HearthstoneAgent, infer_hard_constraints
from hearthstone_agent.config import Settings


class FakeOutputItem(SimpleNamespace):
    def model_dump(self, exclude_none: bool = True):
        return {
            key: value
            for key, value in vars(self).items()
            if not exclude_none or value is not None
        }


class FakeResponses:
    def __init__(self):
        self.requests = []
        self._responses = [
            SimpleNamespace(
                output=[
                    FakeOutputItem(
                        type="function_call",
                        name="get_card",
                        arguments='{"identifier":"Fireball","locale":"enUS"}',
                        call_id="call_1",
                    )
                ],
                output_text="",
            ),
            SimpleNamespace(output=[], output_text="Fireball deals 6 damage."),
        ]

    async def create(self, **kwargs):
        self.requests.append(kwargs)
        return self._responses.pop(0)


class FakeSession:
    async def call_tool(self, name, arguments):
        assert name == "get_card"
        assert arguments == {"identifier": "Fireball", "locale": "enUS"}
        return SimpleNamespace(
            structuredContent={"found": True, "card": {"name": "Fireball"}},
            content=[],
            isError=False,
        )


def test_agent_runs_a_direct_responses_tool_loop() -> None:
    async def scenario() -> None:
        settings = Settings(api_key="test-key")
        agent = HearthstoneAgent(settings)
        fake_responses = FakeResponses()
        agent.client = SimpleNamespace(responses=fake_responses)
        agent._session = FakeSession()
        agent._tools = [{"type": "function", "name": "get_card", "parameters": {}}]

        answer = await agent.ask("Which card deals 6 damage?")

        assert answer == "Fireball deals 6 damage."
        second_input = fake_responses.requests[1]["input"]
        tool_outputs = [item for item in second_input if item.get("type") == "function_call_output"]
        assert len(tool_outputs) == 1
        assert json.loads(tool_outputs[0]["output"])["card"]["name"] == "Fireball"
        assert agent._history[-1]["content"] == answer

    asyncio.run(scenario())


def test_standard_keyword_request_becomes_hard_constraints() -> None:
    constraints = infer_hard_constraints('当前标准模式中具有“冲锋”关键词的随从')
    assert constraints == {"game_format": "STANDARD", "mechanic": "CHARGE"}


def test_description_that_only_mentions_charge_is_not_forced_to_charge_cards() -> None:
    constraints = infer_hard_constraints("一张可以使另一个随从获得冲锋的卡")
    assert "mechanic" not in constraints
