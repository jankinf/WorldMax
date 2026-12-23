"""Prompts for importing a script the user already wrote.

Two passes, because the two artifacts answer different questions:

1. the plot chain is the film's *structure* and the world's identity tables;
2. the screenplay is the film's *text*, aligned one scene per beat.

Both passes are extraction, not invention. The source script is the only source
of events, characters and dialogue; visual descriptions may be minimally filled
in only where the world needs something renderable.
"""

from __future__ import annotations

from .plot_models import GENRES, VISUAL_STYLES
from .plot_prompts import build_system_prompt

EXTRACTION_PREFACE = """你收到的是用户已经写好的剧本，不是一句话创意。

【只提取，不创作】
- 事件、人物、场次、台词必须来自用户剧本；不得新增、删除、重排或改写剧情。
- 情节链是剧本的骨架：把剧本按自然段落/场次切分成节拍，每个节拍只描述剧本里真实发生的内容。
- globalCharacters / globalLocations / globalProps 是三维世界里要建的对象表：只登记剧本里确实出现、并且后续剧情会用到的对象；每个对象只登记一次。
- 如果剧本没有写某个角色的外貌、某个场景的布局，可以做“最小可搭景补全”（脸型、服装、材质、光源），但不得据此添加新身份、新关系或新事件。
- 如果剧本没有对白，dialogueHint 留空，不要编台词。
- 下面的规则原本用于“把一句话创意扩写”；在这里，所有“扩写/创作”一律替换为“从用户剧本中提取/对齐”。

"""


def chain_messages(
    script_text: str,
    *,
    title: str = "",
    genre: str = "modern_urban",
    visual_style: str = "cinematic_realism",
    extra: str = "",
) -> list[dict]:
    system = EXTRACTION_PREFACE + build_system_prompt()
    lines = [
        "【用户剧本】",
        script_text.strip(),
        "",
        "【提取要求】",
        f"- 视觉风格固定为 {visual_style}（{VISUAL_STYLES.get(visual_style, visual_style)}），"
        f"题材固定为 {genre}（{GENRES.get(genre, genre)}），画幅固定为 16:9；请原样写进 script。",
        "- 节拍数由剧本决定：按场次/自然段落切分，通常 5–12 拍；不要为了凑数把一个事件拆成多拍，也不要合并掉关键转折。",
        "- 每个角色都必须有可辨识的 appearance；场景与道具的 description 写常态外观。",
        "- 每个情节的 involvedCharacters 必须包含该段剧本中的所有出场者；keyProps 只放该段真实用到的东西。",
        "- plotStage 按剧本的叙事位置填写；relationships 只登记剧本中确实存在的因果/伏笔关系。",
        "- 输出严格 JSON，不要 Markdown 代码块。",
    ]
    if title.strip():
        lines.insert(1, f"【片名（用户给定）】{title.strip()}")
    if extra.strip():
        lines.insert(-1, f"【额外要求】{extra.strip()}")
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(lines)}]


def chain_repair(error: Exception) -> str:
    return (
        "你上一次提取的情节链没有通过校验。\n"
        f"校验错误：{error}\n\n"
        "请重写完整 JSON，并逐项检查：plotId 从 1 连续；三张表登记的名字与情节引用完全一致；"
        "每个情节都有 involvedCharacters、location、atmosphere、emotionalIntensity；"
        "propStates 的键只能来自本情节 keyProps；所有事件都来自用户剧本，不得新增剧情。只输出 JSON。"
    )


def scene_messages(chain, script_text: str, plot_ids: list[int]) -> list[dict]:
    outline = "\n".join(
        f"[情节 {plot['plotId']}] {plot['title']}｜{plot['location']}｜{plot.get('timeOfDay', '')}｜"
        f"出场：{'、'.join(plot['involvedCharacters'])}｜场景变化：{plot.get('locationState') or '无'}"
        for plot in chain.plots
    )
    targets = "\n\n".join(
        f"[情节 {plot_id}] {chain.plots[plot_id - 1]['title']}\n"
        f"事件：{chain.plots[plot_id - 1].get('actionPrompt', '')}\n"
        f"出场：{'、'.join(chain.plots[plot_id - 1]['involvedCharacters'])}"
        for plot_id in plot_ids
    )
    system = """你是一位剧本整理员。用户已经写好了剧本，情节链也已经从剧本中提取完成。
你的工作是把用户剧本里的场次、动作和台词，按情节编号对齐成 scenes：
- 保留原文的台词（character / line），不要改写、润色或新增；
- actionBlock 用剧本原有的动作描述，可以整理成可拍摄的连续动作，但不得添加剧本没有的事件；
- synopsis 用一两句话概括这一场，不写镜头语言；
- 说话人必须是该情节 involvedCharacters 里的人；如果原剧本有旁白/画外音，把说话人映射到一个出场角色，或省略该句；
- 只输出 JSON。"""
    user = "\n\n".join(
        [
            f"【剧本】{chain.title}｜{chain.script['logline']}",
            f"【全片情节大纲】\n{outline}",
            f"【本次要整理的情节】\n{targets}",
            "【用户剧本全文】\n" + script_text.strip(),
            """请输出：
{"scenes": [{"plotId": 1, "sceneHeading": "内景 · 地点 · 时间",
  "synopsis": "本场发生了什么", "actionBlock": "动作段落",
  "dialogues": [{"character": "角色名", "line": "原文台词", "parenthetical": ""}]}]}
scenes 必须恰好是所要求的情节，同序同号；dialogue 可以为空数组。""",
        ]
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def scene_repair(error: Exception, plot_ids: list[int]) -> str:
    return (
        "你上一次整理的剧本没有通过校验。\n"
        f"校验错误：{error}\n\n"
        f"请重写完整 JSON：scenes 必须恰好是情节 {plot_ids}，同序同号；每场都有 sceneHeading / "
        "synopsis / actionBlock；说话人必须是该情节 involvedCharacters 中的人；台词保留原文。只输出 JSON。"
    )


__all__ = ["chain_messages", "chain_repair", "scene_messages", "scene_repair"]
