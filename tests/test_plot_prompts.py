from worldmax.agents.script_writer.plot_models import PlotRequest, required_setup_pairs
from worldmax.agents.script_writer.plot_prompts import build_messages, repair_prompt


def test_short_plot_instructions_match_validation():
    for count in (3, 4, 5, 8):
        system, user = build_messages(PlotRequest("paper boat", target_plot_count=count))
        assert f"至少 {required_setup_pairs(count)} 组 setup_payoff" in system["content"]
        assert "involvedCharacters 至少包含一个" in system["content"]
        assert "五个阶段齐全且严格递增" not in user["content"]
        assert "少于五个节点可跳过" in system["content"]
    assert "involvedCharacters 至少包含一个" in repair_prompt(ValueError("cast"))
