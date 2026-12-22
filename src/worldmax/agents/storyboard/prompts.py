"""Prompts for the shot list, written from the script before any world exists."""

from __future__ import annotations

from pathlib import Path

from worldmax.core.config import shot_timing
from worldmax.core.skills import body

from .models import (
    CAMERA_MOVES,
    MAX_LINE_LENGTH,
    MAX_LINES_PER_SHOT,
    MAX_SHOTS_PER_PLOT,
    MIN_BEAT_SECONDS,
    SHOT_SIZES,
    beat_count,
)

SKILL = Path(__file__).resolve().parent / "skills" / "semantic-prompt" / "SKILL.md"

SYSTEM = """你是一位电影分镜师，负责把剧本切成镜头，并把每个镜头拆成约两秒一拍。

【镜头长度由程序给定，你不写时间码】
每个镜头的秒数固定（见用户消息），镜头数就是片长。每镜内部按约 2 秒一拍拆分，
拍数的目标值也由用户消息给出。t0/t1 从 0 开始，首尾相接，最后一拍到该镜结束。

【通道分工】
@SKILL@

【全片总体描述 filmPrompt】
写一段覆盖全片的说明：题材与风格、主要角色的外观与服装、反复出现的场景、全片必须保持的约束
（例如同一角色不得换装、同一个地点的布局不得改变、画面不出现文字）。这段话会放在每一镜的
视频提示词最前面，所以要写全，但不要重复逐镜动作。

【景别与运镜】
景别可选：SHOT_SIZES；运镜可选：CAMERA_MOVES。镜头语言要服务叙事：交代空间用远景，
情绪用近景，追逐用跟拍，对峙用过肩。避免连续多个相同景别。
cameraNote 用一两句话说明机位：在哪、朝哪、多高、镜头焦距。

【不新增剧情】
cast 只能取该情节的 involvedCharacters；props 只能取该情节的 keyProps；不发明事件或角色。

【对白】
每镜最多 MAX_LINES 句，每句不超过 MAX_LINE 字，说话人必须在 cast 里；优先使用剧本原台词。
每句给 t0/t1（本镜内秒数），落在它被说出的那一拍里；时间码决定它属于哪一个生成窗口。"""

CONTRACT = """
请只输出一个 JSON 对象，不要用 Markdown 代码块包裹：

{
  "filmPrompt": "全片总体描述",
  "shots": [
    {
      "idx": 0,
      "plotId": 1,
      "location": "地点名（必须来自剧本地点表）",
      "shotSize": "wide",
      "cameraMove": "track",
      "lens": 35,
      "cameraNote": "机位在哪、朝哪、多高",
      "ffDesc": "第 0 帧的静态构图：景别、构图、每个角色的位置/朝向/姿态、光线",
      "beats": [
        {"t0": 0.0, "t1": 2.0, "action": "这一拍里谁做了什么、走到哪里、何时起步/停下", "camera": "这一拍的相机运动"},
        {"t0": 2.0, "t1": 4.0, "action": "...", "camera": "..."}
      ],
      "cast": ["可见的角色名"],
      "props": ["可见的关键道具名"],
      "dialogue": [{"character": "角色名", "line": "台词", "t0": 0.5, "t1": 1.8}],
      "audioDesc": "环境声、音效与台词的声音描述"
    }
  ]
}

idx 从 0 连续；plotId 只前进不跳过；每个情节至少一镜、最多 MAX_SHOTS 镜；
每镜的 beats 首尾相接、覆盖整镜；cast / props / 说话人都在该情节设定之内。
每句台词都带 t0/t1（本镜内秒数，t0 < t1），落在它被说出的那一拍里；
多窗口拼接的镜头靠它把台词分到对应窗口，不写时间码就无法分。"""


def system() -> str:
    return (
        SYSTEM.replace("@SKILL@", body(SKILL))
        .replace("SHOT_SIZES", "、".join(SHOT_SIZES))
        .replace("CAMERA_MOVES", "、".join(CAMERA_MOVES))
        .replace("MAX_LINES", str(MAX_LINES_PER_SHOT))
        .replace("MAX_LINE", str(MAX_LINE_LENGTH))
    )


def contract() -> str:
    return CONTRACT.replace("MAX_SHOTS", str(MAX_SHOTS_PER_PLOT))


def messages(chain, screenplay, *, target_shots: int, shot_seconds: int) -> list[dict]:
    timing = shot_timing(shot_seconds)
    beats = []
    for plot in chain.plots:
        scene = screenplay.scene(plot["plotId"])
        lines = "／".join(f"{d['character']}：{d['line']}" for d in scene.get("dialogues", [])) or "无"
        beats.append(
            f"[情节 {plot['plotId']}] {plot['title']}｜{plot['location']}｜{plot.get('timeOfDay', '')}｜"
            f"氛围 {plot['atmosphere']}｜强度 {plot.get('emotionalIntensity', 5)}\n"
            f"出场：{'、'.join(plot['involvedCharacters'])}｜道具：{'、'.join(plot.get('keyProps', [])) or '无'}"
            f"｜场景变化：{plot.get('locationState') or '无'}\n"
            f"视觉高点：{plot.get('visualBeat', '')}\n"
            f"梗概：{scene['synopsis']}\n动作：{scene['actionBlock']}\n台词：{lines}"
        )
    per_shot = beat_count(timing.duration)
    return [
        {"role": "system", "content": system()},
        {
            "role": "user",
            "content": "\n\n".join(
                [
                    f"【片名】{chain.title}｜{chain.script['logline']}",
                    f"【目标镜头数】{target_shots} 个；每个镜头 {timing.seconds} 秒"
                    f"（实际 {timing.duration:.2f} 秒，{timing.windows} 个模型窗口），"
                    f"全片约 {round(target_shots * timing.duration)} 秒；共 {len(chain.plots)} 个情节。",
                    f"【每镜拍数】每镜约 {per_shot} 拍，每拍约 {timing.duration / per_shot:.2f} 秒；"
                    f"拍数可以在 {per_shot - 1} 到 {per_shot + 1} 之间，每拍不短于 {MIN_BEAT_SECONDS} 秒。",
                    f"【地点表】{'、'.join(row['name'] for row in chain.locations)}",
                    "【情节与剧本】\n" + "\n\n".join(beats),
                    contract(),
                ]
            ),
        },
    ]


def repair(error: Exception) -> str:
    return (
        "你上一次输出的镜头表没有通过校验。\n"
        f"校验错误：{error}\n\n"
        "请重写完整 JSON：filmPrompt 必填；idx 从 0 连续；plotId 只前进、不跳过、每个情节都有镜头"
        "且不超过上限；location 取地点表；beats 从 0 开始首尾相接、覆盖整镜、每拍约 2 秒；"
        "每句台词带本镜内 t0/t1 且 t0 < t1；"
        "cast / props / 说话人都在该情节设定之内；shotSize / cameraMove 用给定枚举。只输出 JSON。"
    )


__all__ = ["CONTRACT", "SYSTEM", "contract", "messages", "repair", "system"]
