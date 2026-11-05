"""Prompts for the shot list, written against the world's own map."""

from __future__ import annotations

import json

from core.config import DURATION

from .models import CAMERA_MOVES, CUSTOM_CAMERA, MAX_LINE_LENGTH, MAX_LINES_PER_SHOT, MAX_SHOTS_PER_PLOT, SHOT_SIZES

SYSTEM = f"""你是一位电影分镜师，负责把剧本切成固定长度的镜头。

【硬约束：每个镜头正好 {DURATION:.2f} 秒，首尾相接】
视频模型每段长度固定，所以镜头数就是片长。你不写时间码，程序按顺序自动累加。
每个情节 1 到 {MAX_SHOTS_PER_PLOT} 个镜头，镜头顺序跟着情节走，不能跳过或回到前面的情节。

【这个世界已经建好了，你在它里面取景】
每个场景都已经是一个三维空间，给你的是它的「地图」：
- marks：可以站人的点位（门口、桌边、窗前），用 id 指代；
- cameras：已经摆好的机位（establishing 是全景机位），每个有位置、朝向和视角。
所以：
- cameraPreset 填这一镜开始时用的机位 id；只有现有机位都拍不出你要的角度时才写 "{CUSTOM_CAMERA}"，
  并在 ffDesc 里把机位写清楚（在哪、朝哪、多高）；
- marks 写这一镜里每个可见角色站在哪个点位上（运动镜头写起始点位，终点写进 motionDesc）；
- 同一个情节里尽量复用同一机位（camIdx 相同表示同一机位的延续），只有景别或角度明显不同时才换。
  同一机位、同一情节的相邻两镜会被当成「同一时刻的延续」来拍。

【每一镜写什么】
- ffDesc：第一帧的静态快照：景别、机位、构图、每个角色的位置/朝向/姿态、光线。不写进行中的动作。
- motionDesc：这 {DURATION:.2f} 秒里发生的一切：镜头运动（推拉摇移跟）和画面内运动（谁走到哪、转向谁、拿起什么）。
  一个镜头放得下一到两个清楚的动作，不要塞进一整场戏。
- 景别和运镜要服务戏：交代空间用远景，情绪用近景/特写，对峙用过肩。避免连续多个相同景别。

【不新增剧情】
cast 只能取该情节的 involvedCharacters；props 只能取该情节的 keyProps；不发明事件。

【对白】
每镜最多 {MAX_LINES_PER_SHOT} 句，每句不超过 {MAX_LINE_LENGTH} 字，说话人必须在 cast 里；
优先使用剧本里的原台词；一句台词放在说话人看得见的镜头里。

shotSize 可选：{", ".join(SHOT_SIZES)}
cameraMove 可选：{", ".join(CAMERA_MOVES)}"""

CONTRACT = """
请只输出一个 JSON 对象，不要用 Markdown 代码块包裹：

{
  "shots": [
    {
      "idx": 0,
      "plotId": 1,
      "camIdx": 0,
      "cameraPreset": "establishing",
      "shotSize": "wide",
      "cameraMove": "dolly_in",
      "ffDesc": "第一帧的静态快照",
      "motionDesc": "这 SHOT_SECONDS 秒内的镜头运动与画面内运动",
      "cast": ["可见的角色名"],
      "marks": {"角色名": "点位 id"},
      "props": ["可见的关键道具名"],
      "dialogue": [{"character": "角色名", "line": "台词"}],
      "audioDesc": "环境声、音效与台词的声音描述"
    }
  ]
}

idx 从 0 连续；plotId 只前进不跳过；cameraPreset 只能是该场景的机位 id 或 "custom"；
marks 的点位只能是该场景的 marks；cast / props / 说话人都在该情节设定之内。"""


def _place(row: dict) -> dict:
    return {
        "name": row.get("name"),
        "marks": [{"id": m.get("id"), "note": m.get("note", "")} for m in row.get("marks", [])],
        "cameras": [{"id": c.get("id"), "fov": c.get("fov"), "note": c.get("note", "")} for c in row.get("cameras", [])],
    }


def messages(chain, screenplay, world: dict, *, target_shots: int) -> list[dict]:
    places = {row["name"]: _place(row) for row in world.get("locations", [])}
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
    used = {plot["location"] for plot in chain.plots}
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": "\n\n".join([
            f"【片名】{chain.title}｜{chain.script['logline']}",
            f"【目标镜头数】{target_shots} 个（每个 {DURATION:.2f} 秒，全片约 {round(target_shots * DURATION)} 秒），"
            f"共 {len(chain.plots)} 个情节；情绪越强的情节可以分配越多镜头。",
            "【场景地图】\n" + json.dumps([places[name] for name in places if name in used],
                                       ensure_ascii=False, indent=2),
            "【情节与剧本】\n" + "\n\n".join(beats),
            CONTRACT.replace("SHOT_SECONDS", f"{DURATION:.2f}"),
        ])},
    ]


def repair(error: Exception) -> str:
    return (
        "你上一次输出的镜头表没有通过校验。\n"
        f"校验错误：{error}\n\n"
        "请重写完整 JSON：idx 从 0 连续；plotId 只前进、不跳过、每个情节都有镜头且不超过上限；"
        "cameraPreset 只取该场景机位 id 或 \"custom\"；marks 只取该场景点位；"
        "cast / props / 说话人都在该情节设定之内；shotSize / cameraMove 用给定枚举。只输出 JSON。"
    )


__all__ = ["CONTRACT", "SYSTEM", "messages", "repair"]
