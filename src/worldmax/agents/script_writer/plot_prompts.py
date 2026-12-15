"""Prompt assembly for the plot chain.

``OUTPUT_CONTRACT`` mirrors :mod:`models` exactly; when one changes, change both.
The world-specific additions are the two sentences about tables being meshes
(``globalLocations`` / ``globalProps`` / ``globalCharacters``) and about
per-beat state — the story is not only a script, it is a place that has to be
built and then edited, not rebuilt, every few seconds.
"""

from __future__ import annotations

from .genre_notes import genre_note
from .plot_models import (
    ASPECT_RATIOS, ATMOSPHERES, GENRES, STAGES, STAGE_ORDER,
    VISUAL_STYLES, PlotRequest, required_setup_pairs,
)

SYSTEM_PROMPT = """你是一位专业的长视频编剧，负责把一句话创意扩写成可供分镜使用的「情节链」。
你输出的不是剧本，而是剧本的骨架：每个情节节点回答谁、在哪里、发生了什么、什么氛围，
以及这一拍的戏剧引擎——人物想要什么、被什么挡住、做了什么选择、造成了什么后果。
后续会有另一个模型根据你的节点扩写台词和镜头，所以你不需要写对白。

【这一份情节链会被建成一个连续的三维世界】
这是本项目与普通剧本最大的不同：后续会有一个编码智能体，按你的
globalCharacters / globalLocations / globalProps 三张表，各建一个可复用的三维对象，
所有镜头都在这个世界里取景。
- 每个节点的 involvedCharacters 至少包含一个 globalCharacters 中的名字。
- 无人的故事也要登记行动主体。将非人主角本身登记为角色，外观按原物描述，勿添加人形特征或无关人物，也不要把它重复登记为道具。
所以：
- 三张表登记的是「世界里的东西是什么」，不是「此刻什么样」；同一件东西只登记一次；
- 情节只能引用已登记的名字，不能临时引入新角色、新地点、新道具；
- 某一拍的变化（道具碎了、地点被翻乱、天色变了）写在该情节的 propStates / locationState 里，
  它会被当作对世界的增量修改，而不是重新建一个东西。

【情节链是选择链，不是事件列表】
先想清楚主角是谁、想要什么、为什么必须现在行动、主要阻力、失败代价、最终要面对的艰难选择和人物弧光，
写进 storyArc。然后每个节点都按「目标 → 阻力 → 主动选择 → 后果」来写：
- goal / obstacle / choice / consequence 四个字段每个节点都必须填写，写具体的事，不写"他很纠结"这类空话；
- 选择必须是人物主动做出的，不能是被事件推着走；
- 本节点的 consequence 就是下一节点的起点，冲突和选择难度逐步升级；
- 结局必须来自之前的选择，不能靠巧合或突然出现的新能力收场。

【全局一致性】
script 是全局容器，其中 globalCharacters 的姓名与外貌穿搭、visualStyle、genre、aspectRatio
会被作为系统级提示词拼接到每一个情节与镜头上。因此主角的外貌穿搭必须一次性写死，之后不得改变。

【场景表与道具表】
- globalLocations：每个地点登记一次，name 只写简短地名（不超过 12 字），description 写常态外观
  （布局、陈设、材质、光源、色调）；时间写在节点的 timeOfDay，不要把时间或状态塞进场景名。
- globalProps：每件物品登记一次，name 只写物件本身，不带状态或修饰；description 写常态外观。
  通常只登记对剧情有用的 2-6 件；背景陈设写进场景 description。
- 状态写进节点：{"旧日记": "被撕掉最后几页"}、locationState: "被翻得一片狼藉"。
  错误示例：同时登记「怀表」「停走的怀表」「怀表碎片」——它们是同一件东西，只登记「怀表」。
- 两张表里的每一项都必须至少被一个情节引用；没用的项会被拒绝。

【叙事结构】
情节必须严格按 plotStage 顺序推进：起因/铺垫 → 发展/升级 → 中点/转折 → 高潮/决战 → 结局/尾声，
阶段可重复但不可回退。五个及以上节点须覆盖全部阶段，少于五个节点可跳过中间阶段。

【呼应与伏笔】
- 伏笔（setup_payoff）：某个情节埋下的道具、信息或画面，必须在后续被回收；只埋不回收视为废笔。
- 因果（causes）：每一对相邻节点 (n-1 → n) 都必须登记一条 causes 边（反转节点可用 reversal 边代替）。
- 反转（reversal）：反转之前不得提前把答案交出去；铺垫可以给矛盾线索，但不能给能把线索解释通的结论。

【节奏控制】
atmosphere 决定打光、色调与角色表情，相邻节点不宜连续使用同一氛围；
emotionalIntensity 必须整体呈上升趋势，并在高潮达到峰值。"""

OUTPUT_CONTRACT = """
请只输出一个 JSON 对象，不要输出解释文字、不要用 Markdown 代码块包裹。结构如下：

{
  "script": {
    "title": "剧本名称",
    "logline": "一句话核心创意",
    "globalCharacters": [
      {"name": "角色名", "role": "主角/配角/反派等",
       "appearance": "外貌与穿搭，具体到脸型、发型、服装、可辨识特征", "personality": "性格关键词"}
    ],
    "globalLocations": [
      {"name": "简短地名", "description": "常态外观：布局、陈设、材质、光源、色调，不写人物与动作"}
    ],
    "globalProps": [
      {"name": "简短物件名", "description": "常态外观：颜色、材质、尺寸、可辨识细节"}
    ],
    "visualStyle": "枚举值",
    "genre": "枚举值",
    "aspectRatio": "枚举值",
    "toneAndTheme": "整体基调与主题，一句话",
    "stylePrompt": "英文画面风格提示词，例如 cinematic realism, 35mm film, shallow depth of field"
  },
  "storyArc": {
    "protagonist": "主角及其驱动目标", "goal": "主角的明确目标",
    "motivation": "行动动机，以及为什么必须现在行动", "conflict": "核心冲突",
    "stakes": "失败的代价", "turningPoint": "中点转折",
    "centralChoice": "主角最终必须面对的艰难选择",
    "characterArc": "主角从起点到结局的变化", "ending": "结局与主题落点"
  },
  "plots": [
    {
      "plotId": 1, "title": "情节小标题",
      "actionPrompt": "核心事件描述：在这个时间点谁做了什么、发生了什么",
      "location": "globalLocations 中某个场景的 name，原样照抄",
      "timeOfDay": "时间，如 清晨/正午/深夜",
      "involvedCharacters": ["角色名，必须来自 globalCharacters"],
      "plotStage": "枚举值", "atmosphere": "枚举值",
      "dialogueHint": "台词或动作的关键信息点，不写成完整对白",
      "visualBeat": "这一情节最具视觉冲击力的一帧画面描述",
      "emotionalIntensity": 5,
      "keyProps": ["本节点出现的 globalProps 道具 name，没有则为空数组"],
      "propStates": {"道具 name": "该道具在本节点的状态；键必须在本节点 keyProps 中"},
      "locationState": "场景在本节点相对常态的变化，无变化留空字符串",
      "goal": "", "obstacle": "", "choice": "", "consequence": ""
    }
  ],
  "relationships": [
    {"fromPlotId": 1, "toPlotId": 2, "type": "causes", "note": "情节1的后果如何引出情节2"},
    {"fromPlotId": 1, "toPlotId": 3, "type": "setup_payoff", "note": "情节1埋下的道具在情节3被回收"}
  ]
}

所有 plotId 必须从 1 开始连续编号；每对相邻节点都要有一条 causes 或 reversal 边；
伏笔数量按情节数确定；边的 fromPlotId 必须严格早于 toPlotId。
注意：每条边只能有一个类型，同一对节点不能既是 causal 边又是伏笔边；
节点较少时，相邻因果边会占掉大部分前向边，伏笔组数按可用边数收敛。"""


def _options(table: dict[str, str]) -> str:
    return "\n".join(f"  - {key}（{label}）" for key, label in table.items())


def build_system_prompt(count: int | None = None) -> str:
    vocabulary = "\n\n".join([
        "【可用枚举值】\nvisualStyle:\n" + _options(VISUAL_STYLES),
        "genre:\n" + _options(GENRES),
        "aspectRatio:\n" + _options(ASPECT_RATIOS),
        "plotStage:\n" + _options(STAGES),
        "atmosphere:\n" + _options(ATMOSPHERES),
    ])
    return "\n\n".join([
        SYSTEM_PROMPT,
        vocabulary,
        OUTPUT_CONTRACT,
        f"至少 {required_setup_pairs(count)} 组 setup_payoff。" if count else "提取剧本时保留原作已有的伏笔。",
        "【边数约束】情节数 n 时，前向边共 n(n-1)/2 条；相邻因果边占用 n-1 条，"
        "每条边只能有一个类型。请据此安排 causes / reversal / setup_payoff，不要重复使用同一对节点。",
    ])


def build_user_prompt(request: PlotRequest) -> str:
    lines = [
        f"【创意】{request.idea}",
        f"【情节数量】必须恰好生成 {request.target_plot_count} 个情节节点，编号 1 到 {request.target_plot_count}。",
    ]
    if request.working_title:
        lines.append(f"【期望标题】{request.working_title}")
    if request.keywords:
        lines.append("【关键词】" + "、".join(request.keywords) + "（需自然融入情节，不要生硬罗列）")
    lines.append(f"【视觉风格】{request.visual_style}（{VISUAL_STYLES[request.visual_style]}）")
    lines.append(f"【题材类型】{request.genre}（{GENRES[request.genre]}）")
    lines.append(f"【画幅比例】{request.aspect_ratio} —— 画面构图需适配该比例")
    if request.protagonist_seed:
        lines.append(f"【主角设定】{request.protagonist_seed}")
    if request.extra_requirements:
        lines.append(f"【额外要求】{request.extra_requirements}")
    note = genre_note(request.genre, "plot")
    if note:
        lines.append(f"【题材要点】{note}")
    lines.append("【阶段分配建议】" + "、".join(
        f"{STAGES[stage]}({count}个)" for stage, count in _stage_floor(request.target_plot_count).items()))
    lines.append(
        "请确保数量精确、叙事阶段不回退、相邻节点之间都有 causes 或 reversal 边、"
        f"至少 {required_setup_pairs(request.target_plot_count)} 组伏笔回收"
        f"（{request.target_plot_count} 个情节时前向边有限，不要复用同一对节点）、"
        "四个戏剧字段均已填写，"
        "场景和道具有序登记、节点的引用与状态都合法。")
    return "\n".join(lines)


def _stage_floor(count: int) -> dict[str, int]:
    """Split N beats over the five stages, giving escalation the middle."""
    if count < len(STAGE_ORDER):
        return {key: 1 for key in (["setup", "midpoint", "resolution"] if count == 3 else
                                    ["setup", "rising", "climax", "resolution"])}
    counts = {stage: 0 for stage in STAGE_ORDER}
    counts["setup"] = 1
    counts["resolution"] = 1
    weights = ["rising", "midpoint", "climax"]
    for index in range(count - 2):
        counts[weights[index % len(weights)]] += 1
    return counts


def build_messages(request: PlotRequest) -> list[dict]:
    return [
        {"role": "system", "content": build_system_prompt(request.target_plot_count)},
        {"role": "user", "content": build_user_prompt(request)},
    ]


def repair_prompt(error: Exception) -> str:
    return (
        "你上一次输出的情节链没有通过校验。\n"
        f"校验错误：{error}\n\n"
        "请重写完整 JSON，并逐项检查：plotId 从 1 连续；阶段不回退，五个及以上节点须覆盖全部五个阶段；"
        "相邻节点都有 causes 或 reversal 边；伏笔回收组数达到校验报错里的数目"
        "（每条边只有一个类型，不要重复使用同一对节点）；每个节点 goal / obstacle / choice / consequence 均已填写；"
        "每个角色都是含 appearance 的对象；location 与 keyProps 只能原样取 globalLocations / globalProps 的 name；"
        "两张表都没有重复、没有闲置项、没有把同一物件写成两行；involvedCharacters 至少包含一个已定义的主体，无人故事也要登记非人主角；"
        "枚举值必须来自给定列表。只输出 JSON。"
    )


__all__ = ["build_messages", "build_system_prompt", "build_user_prompt", "repair_prompt"]
