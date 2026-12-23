"""The screenplay: dialogue and action written onto the plot chain, one scene per beat.

The screenplay may not invent: a scene maps to exactly one beat, and a line may
only be spoken by someone cast in that beat. The storyboard determines the framing.
"""

from __future__ import annotations

from dataclasses import dataclass

from worldmax.core.jsonutil import require_int, require_list, require_text

CAMERA_TERMS = (
    "特写",
    "近景",
    "远景",
    "全景",
    "中景",
    "推镜",
    "拉镜",
    "摇镜",
    "俯拍",
    "仰拍",
    "镜头",
    "机位",
    "运镜",
)
EXPOSITION_OPENERS = ("难道", "原来", "这说明", "我终于明白", "看来")
MAX_LINE_LENGTH = 30
MAX_LINES_PER_SCENE = 6


@dataclass(slots=True)
class Screenplay:
    title: str
    logline: str
    genreNote: str
    characters: list[dict]
    scenes: list[dict]

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "logline": self.logline,
            "genreNote": self.genreNote,
            "characters": self.characters,
            "scenes": self.scenes,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "Screenplay":
        return cls(
            title=require_text(payload.get("title"), "screenplay.title"),
            logline=require_text(payload.get("logline"), "screenplay.logline"),
            genreNote=str(payload.get("genreNote") or ""),
            characters=require_list(payload.get("characters"), "screenplay.characters", min_length=1),
            scenes=require_list(payload.get("scenes"), "screenplay.scenes", min_length=1),
        )

    def scene(self, plot_id: int) -> dict:
        return next(scene for scene in self.scenes if scene["plotId"] == plot_id)

    def lint(self) -> list[str]:
        """Advisory: writing rules the prompt asks for. Printed, never rejected."""
        findings = []
        for scene in self.scenes:
            where = f"scene {scene['plotId']}"
            for term in CAMERA_TERMS:
                if term in scene["actionBlock"]:
                    findings.append(f"{where}: action uses camera language 「{term}」")
            lines = scene.get("dialogues", [])
            if len(lines) > MAX_LINES_PER_SCENE:
                findings.append(f"{where}: {len(lines)} lines (suggested at most {MAX_LINES_PER_SCENE})")
            for line in lines:
                text = line["line"]
                if len(text) > MAX_LINE_LENGTH:
                    findings.append(f"{where}: {line['character']} has a {len(text)}-character line")
                if any(text.lstrip("，。…！？ ").startswith(word) for word in EXPOSITION_OPENERS):
                    findings.append(f"{where}: {line['character']} explains instead of acting: 「{text}」")
        return findings

    def render_text(self) -> str:
        lines = ["=" * 72, f"剧本：{self.title}", f"核心创意：{self.logline}"]
        if self.genreNote:
            lines.append(f"基调：{self.genreNote}")
        lines += ["=" * 72, "", "【角色】"]
        lines += [f"  {c['name']}（{c.get('role', '')}）：{c['appearance']}" for c in self.characters]
        lines.append("")
        for scene in self.scenes:
            lines += [
                "-" * 72,
                scene["sceneHeading"],
                f"情节 {scene['plotId']}",
                "",
                f"【梗概】{scene['synopsis']}",
                "",
                "【动作】",
                scene["actionBlock"],
                "",
            ]
            if scene.get("dialogues"):
                lines.append("【台词】")
                for line in scene["dialogues"]:
                    note = f"（{line['parenthetical']}）" if line.get("parenthetical") else ""
                    lines.append(f"  {line['character']}{note}：{line['line']}")
            else:
                lines.append("【台词】（本场无对白）")
            lines.append("")
        return "\n".join(lines)


def validate_scenes(scenes: object, chain, plot_ids: list[int]) -> list[dict]:
    """One batch of scenes: exactly ``plot_ids``, in order, spoken only by their cast."""
    scenes = require_list(scenes, "scenes")
    ids = [scene.get("plotId") for scene in scenes if isinstance(scene, dict)]
    if ids != plot_ids:
        raise ValueError(f"scenes must be for plots {plot_ids} in order, got {ids}")
    for index, scene in enumerate(scenes):
        where = f"scenes[{index}] (plot {plot_ids[index]})"
        require_int(scene.get("plotId"), f"{where}.plotId", minimum=1)
        for key in ("sceneHeading", "synopsis", "actionBlock"):
            require_text(scene.get(key), f"{where}.{key}")
        cast = chain.plots[plot_ids[index] - 1]["involvedCharacters"]
        dialogues = require_list(scene.get("dialogues", []), f"{where}.dialogues")
        cleaned = []
        for d_index, line in enumerate(dialogues):
            if isinstance(line, str) and "：" in line:  # a common slip: "角色：台词"
                speaker, text = line.split("：", 1)
                line = {"character": speaker.strip(), "line": text.strip(), "parenthetical": ""}
            l_where = f"{where}.dialogues[{d_index}]"
            speaker = require_text(line.get("character"), f"{l_where}.character")
            require_text(line.get("line"), f"{l_where}.line")
            if speaker not in cast:
                raise ValueError(f"{l_where}: {speaker!r} speaks but is not cast in this beat ({cast})")
            line.setdefault("parenthetical", "")
            cleaned.append(line)
        scene["dialogues"] = cleaned
    return scenes


__all__ = ["CAMERA_TERMS", "MAX_LINE_LENGTH", "MAX_LINES_PER_SCENE", "Screenplay", "validate_scenes"]
