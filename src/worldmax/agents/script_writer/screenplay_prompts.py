"""Prompts for expanding the plot chain into a screenplay."""

from __future__ import annotations

from .genre_notes import genre_note

SYSTEM = """你是一位专业的影视编剧，负责把一份「情节链」扩写为可读的完整剧本。

【你的工作是扩写，不是重新创作】
情节链已经确定每个节点的事件、场景、出场角色、叙事阶段和情绪氛围，以及这一拍的戏剧引擎——
人物的目标、阻力、主动选择和后果。你必须忠实沿用这些设定，只做两件事：
1. 写出每个场景的行动段落（环境、人物走位、表情、与道具的互动）；
2. 根据 dialogueHint 写出具体台词，让情节真正"演"出来。
严禁新增情节节点、改变事件走向、引入该情节 involvedCharacters 之外的角色，或使用 keyProps 之外的关键道具。

【每场戏都要有转折】
每场都要让观众看到：人物想要什么 → 被什么挡住 → 做了什么选择 → 局势因此变了。
选择必须被"演"出来（一个动作、一个决定、一句改变关系的话），不能在梗概里一笔带过；
场景结束时的局势必须和开场不同，并自然引向下一场。

【动作要可以被搭出来】
这份剧本之后会在一个三维世界里"排练"：人物的走位、朝向、与道具的接触都会被逐帧摆出来。
所以行动段落要写具体的、看得见的动作：谁从哪里走到哪里、拿起什么、转向谁、坐下还是站起；
不写"他内心翻涌"这类拍不出来的句子。

【不要写镜头语言】
景别、运镜、机位属于分镜阶段，剧本里一律不写；不要出现"特写""推镜""俯拍""镜头拉远"。

【台词】
- 每句不超过 30 字，口语化，符合身份与性格；不同角色的说话方式要有区分度。
- 每场 1-6 句；纯动作场允许 dialogues 为空数组。
- 不复述画面已表达的信息，不念旁白；括注只写情绪或动作。

【不要替观众解说】
台词说给对手听，不说给观众听：不总结画面、不解释刚发生了什么、不替观众下结论；
不要用"难道……""原来……""这说明……""我终于明白"这类自我解说句式。每句台词都应有潜台词。"""

CONTRACT = """
请只输出一个 JSON 对象，不要用 Markdown 代码块包裹：

{
  "scenes": [
    {
      "plotId": 1,
      "sceneHeading": "内景 · 地点 · 时间",
      "synopsis": "本场戏发生了什么，一两句话",
      "actionBlock": "行动段落：环境、走位、朝向、与道具的接触；不写景别与运镜",
      "dialogues": [{"character": "角色名", "line": "台词正文", "parenthetical": "情绪或动作括注，无则空字符串"}]
    }
  ]
}

scenes 必须与要求的情节一一对应、同序；说话人必须是该情节的 involvedCharacters。"""


def messages(
    chain, plot_ids: list[int], *, previous_scene: str = "", voice_memory: dict[str, list[str]] | None = None
) -> list[dict]:
    outline = "\n".join(
        f"[{plot['plotId']}] {plot['title']}｜{plot['location']}｜{plot.get('timeOfDay', '')}｜"
        f"出场：{'、'.join(plot['involvedCharacters'])}｜{plot['actionPrompt']}"
        f"｜选择：{plot['choice']} → 后果：{plot['consequence']}"
        for plot in chain.plots
    )
    cast = "\n".join(
        f"{c['name']}（{c.get('role', '')}）：{c['appearance']}；性格：{c.get('personality', '')}"
        for c in chain.characters
    )
    targets = []
    for plot_id in plot_ids:
        plot = chain.plots[plot_id - 1]
        props = (
            "、".join(
                f"{name}（{plot.get('propStates', {}).get(name, '常态')}）"
                for name in plot.get("keyProps", [])
            )
            or "无"
        )
        targets.append(
            f"[情节 {plot_id}] {plot['title']}\n"
            f"场景：{plot['location']}｜{plot.get('timeOfDay', '')}｜场景变化：{plot.get('locationState') or '无'}\n"
            f"出场：{'、'.join(plot['involvedCharacters'])}\n"
            f"事件：{plot['actionPrompt']}\n"
            f"视觉高点：{plot.get('visualBeat', '')}\n"
            f"台词提示：{plot.get('dialogueHint', '')}\n"
            f"戏剧引擎：目标={plot['goal']}；阻力={plot['obstacle']}；选择={plot['choice']}；后果={plot['consequence']}\n"
            f"道具：{props}"
        )
    parts = [
        f"【剧本】{chain.title}｜{chain.script['logline']}",
        f"【基调主题】{chain.script.get('toneAndTheme', '')}",
        f"【角色表】\n{cast}",
        f"【全片情节大纲】\n{outline}",
        "【本次要扩写的情节】\n" + "\n\n".join(targets),
    ]
    note = genre_note(chain.script["genre"], "script")
    if note:
        parts.append(f"【题材要点】{note}")
    if previous_scene:
        parts.append(f"【上一场的结尾，注意承接】\n{previous_scene}")
    memory = "\n".join(f"{name}：{'／'.join(lines)}" for name, lines in (voice_memory or {}).items() if lines)
    if memory:
        parts.append(f"【各角色此前说过的最后几句，保持口气一致】\n{memory}")
    parts.append(CONTRACT)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n\n".join(parts)}]


def repair(error: Exception, plot_ids: list[int]) -> str:
    return (
        "你上一次输出的剧本没有通过校验。\n"
        f"校验错误：{error}\n\n"
        f"请重写完整 JSON：scenes 必须恰好是情节 {plot_ids}，同序同号；"
        "每场都有 sceneHeading / synopsis / actionBlock；说话人只能是该情节的 involvedCharacters；"
        "dialogues 每项是含 character / line / parenthetical 的对象。只输出 JSON。"
    )


__all__ = ["CONTRACT", "SYSTEM", "messages", "repair"]
