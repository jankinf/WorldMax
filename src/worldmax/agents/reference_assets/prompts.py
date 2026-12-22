"""Prompts for the reference library and for each shot's first frame.

Every place and prop image starts from a render of the world, so its layout and
shape are the world's. The image model's job is appearance only: real materials,
light and detail on top of a structure it must not move. Characters are the one
exception — a procedural figure carries no face — so their canon is drawn from
the appearance text and then reused unchanged for the whole film.
"""

from __future__ import annotations

PHOTOREAL_STYLES = ("cinematic_realism", "retro_film")
NO_TEXT = "No captions, subtitles, watermarks, logos, borders, grids, labels or panels."
WHITE = (
    "Seamless pure white background (#FFFFFF) edge to edge: no room, no furniture, "
    "no window, no scenery, no floor line, no shadow cast on the background."
)
NOT_CG = (
    "No CGI or game-engine look, no clay or toy-plastic surfaces, no flat untextured "
    "walls, no waxy skin, no oversharpening."
)


def medium(chain) -> str:
    """How the finished frame should look: a photograph, or a frame in the film's style."""
    style = chain.script.get("stylePrompt", "")
    if chain.script.get("visualStyle") in PHOTOREAL_STYLES:
        return f"a real photograph from a film shoot ({style})"
    return f"a finished film frame in this style: {style}"


def character_front(character: dict, chain) -> str:
    return "\n\n".join(
        [
            f"Full-body front-view reference of {character['name']}: standing upright, arms relaxed, "
            "neutral expression, looking straight at the camera, the whole body from head to feet in frame.",
            f"Appearance (follow exactly): {character['appearance']}",
            f"Rendered as {medium(chain)}.",
            "This is the character's canon image: the same face, build, hair and outfit will be copied "
            "from it into every scene, so make every feature clear and distinctive.",
            WHITE + " Nobody else, no props, no scenery. " + NO_TEXT,
        ]
    )


def character_closeup(character: dict, chain) -> str:
    return "\n\n".join(
        [
            f"Image 0 is the canon full-body image of {character['name']}.",
            "Make a head-and-shoulders close-up of the same person: identical face, skin, hair, "
            "age, and the same outfit at the collar. Facing the camera, neutral expression, eyes open.",
            f"Rendered as {medium(chain)}.",
            WHITE + " " + NO_TEXT,
        ]
    )


def location_base(location: dict, chain) -> str:
    return "\n\n".join(
        [
            f"Image 0 is a render of the 3D blockout of a place: {location['name']}.",
            "Keep Image 0's structure exactly: the camera position, perspective and framing; the "
            "position, size and shape of every wall, floor, opening, piece of furniture and light "
            "source. Do not add, remove, move or resize any major element.",
            f"Turn it into {medium(chain)} of this place: {location['description']}",
            "Give every surface its real material and wear, add small set dressing that fits the "
            "description on the existing surfaces, and light it naturally from the light sources that are there.",
            "Nobody in the frame: no people, no animals. " + NOT_CG + " " + NO_TEXT,
        ]
    )


def location_variant(location: dict, chain, time_of_day: str, state: str) -> str:
    change = []
    if time_of_day:
        change.append(f"the time of day is {time_of_day}: change the light, sky and shadows to match")
    if state:
        change.append(f"in this part of the story the place is changed like this: {state}")
    return "\n\n".join(
        [
            f"Image 0 is a render of the 3D blockout of {location['name']} at a specific moment. "
            "Image 1 is the canon photograph of the same place.",
            "Keep Image 0's camera and layout exactly, including whatever it shows changed. "
            "Copy materials, colours, textures and set dressing from Image 1 so that both are "
            "unmistakably the same place.",
            "At this moment " + "; and ".join(change) + ".",
            f"Rendered as {medium(chain)}. Nobody in the frame. " + NOT_CG + " " + NO_TEXT,
        ]
    )


def prop_base(prop: dict, chain) -> str:
    return "\n\n".join(
        [
            f"Image 0 is a render of the 3D blockout of an object: {prop['name']}.",
            "Keep its shape, proportions and parts exactly as in Image 0.",
            f"Turn it into {medium(chain)} of the object: {prop['description']}",
            "The object alone, centred, evenly lit, on a plain light-grey background; real material, "
            "colour and every distinguishing detail clearly visible. No hands, no scene. "
            + NOT_CG
            + " "
            + NO_TEXT,
        ]
    )


def prop_state(prop: dict, chain, state: str) -> str:
    return "\n\n".join(
        [
            f"Image 0 is a render of {prop['name']} in a changed state; Image 1 is its canon image.",
            f"Show the same object — material, colour and details from Image 1 — in this state: {state}. "
            "Keep the state's shape from Image 0.",
            f"Rendered as {medium(chain)}, alone on a plain light-grey background. " + NOT_CG + " " + NO_TEXT,
        ]
    )


def shot_frame(shot: dict, chain, entries: list[dict]) -> str:
    """The one brief the image model reads to paint a shot's first frame.

    It integrates the proxy's first frame (geometry and composition), the canonical
    library images (appearance) and the shot's own description into a single
    instruction: what to keep, what to repaint, and the hard scale lock.
    """
    cast = shot.get("cast", [])
    blocks: list[str] = []

    blocks.append(
        "【任务】\n"
        "把 Image 0（同一镜头的 3D 白模首帧）重绘成成片首帧。"
        f"输出为：{medium(chain)}。Image 0 是构图与几何的唯一真值。"
    )

    blocks.append(
        "【必须保持不变】\n"
        "· 机位、裁切与透视；画面中的人数和可见者。\n"
        "· 每个人物的位置、身高尺度、朝向与前后遮挡关系。\n"
        "· 每件道具与陈设的位置、占画比例；景深层级。\n"
        "· 不得增加、删除、缩放或移动任何主体。"
    )

    if cast:
        blocks.append(
            "【人物范围】\n"
            f"本镜出场人物：{'、'.join(cast)}。只保留 Image 0 中已经可见的人，"
            "位置与尺度与 Image 0 一致。名单中尚未出现在 Image 0 的人此时还未入画，"
            "不要把他们提前画进画面。可见人物的面部、发型、体型与服装按下方角色参考图还原。"
        )

    if entries:
        lines = ["【外观参考】以下每张是同一类主体的拼图，格内各是一个主体；按编号取用，不得混用："]
        for index, sheet in enumerate(entries, start=1):
            kind = {"location": "场景", "character": "人物", "prop": "关键道具"}.get(
                sheet.get("kind"), "参考"
            )
            subjects = "、".join(sheet.get("subjects") or [])
            lines.append(f"Image {index}｜{kind}：{subjects}。")
        lines.append(
            "以上参考图只提供外观：材质、颜色、纹理、服饰与器物细节。"
            "它们不提供构图、机位或左右布局；机位、透视以及画面内各元素的左右位置，"
            "一律以 Image 0 为准，不得因为参考图而改变房间的朝向或陈设的方位。"
        )
        blocks.append("\n".join(lines))

    if cast:
        blocks.append(
            "【尺度锁定（硬约束）】\n"
            "每个重绘人物从头顶到脚底的高度，必须与 Image 0 中对应圆柱的投影高度一致，"
            "高度比严格落在 0.98–1.10 之间；双脚落在圆柱底部的同一接地点。"
            "远处人物在画面中本来较小，不得放大成标准人像比例。"
        )

    if shot.get("timeOfDay") or shot.get("locationState"):
        lines = []
        if shot.get("timeOfDay"):
            lines.append(f"时间：{shot['timeOfDay']}。")
        if shot.get("locationState"):
            lines.append(f"场景状态：{shot['locationState']}。")
        blocks.append("【时间与状态】\n" + "".join(lines))

    for name, state in (shot.get("propStates") or {}).items():
        blocks.append(f"【道具状态】{name}：{state}。")

    if shot.get("ffDesc"):
        blocks.append("【本帧内容】\n" + str(shot["ffDesc"]).strip())

    blocks.append("【禁止】\n" + NOT_CG + " " + NO_TEXT)
    return "\n\n".join(blocks)


__all__ = [
    "character_closeup",
    "character_front",
    "location_base",
    "location_variant",
    "medium",
    "prop_base",
    "prop_state",
    "shot_frame",
]
