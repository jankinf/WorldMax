# Adapted from ViMax (MIT). See LICENSES/ViMax-MIT.txt for its copyright notice.

"""The plot chain: the skeleton every later stage reads.

Adapted from ViMax's ``plot_chain_models`` and cut down to what a *world* needs.
Two things matter more here than in the original:

* ``globalLocations`` / ``globalProps`` / ``globalCharacters`` are the world's
  identity tables. The world coder turns each row into one persistent object, so
  a row that is registered twice, never used, or renamed per scene becomes a
  duplicate mesh in the world and a drift in the film.
* every node carries an explicit ``locationState`` / ``propStates``: what changes
  is registered per beat, which is exactly what the world coder's patch applies.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from worldmax.core.jsonutil import require_int, require_list, require_text

VISUAL_STYLES = {
    "cinematic_realism": "写实电影感",
    "3d_animation": "3D 动画/皮克斯风",
    "2d_anime": "2D 日系动漫",
    "chinese_ink": "水墨国风",
    "cyberpunk": "赛博朋克",
    "retro_film": "复古胶片",
    "dark_fantasy": "暗黑奇幻",
    "minimalist_illustration": "极简插画",
}
STYLE_ALIASES = {label: key for key, label in VISUAL_STYLES.items()}

GENRES = {
    "modern_urban": "现代都市",
    "sci_fi": "科幻未来",
    "suspense_thriller": "悬疑推理",
    "fantasy": "奇幻魔法",
    "martial_arts_xianxia": "古装武侠/仙侠",
    "post_apocalyptic": "末日生存",
    "military_realism": "军事写实",
    "military_action": "军事动作",
    "romance": "浪漫爱情",
    "comedy": "喜剧搞笑",
}
GENRE_ALIASES = {label: key for key, label in GENRES.items()}

# The render contract is a fixed 960x544 landscape canvas, so 16:9 is the only ratio.
ASPECT_RATIOS = {"16:9": "横屏 / 影视标准"}
STAGES = {
    "setup": "起因/铺垫",
    "rising": "发展/升级",
    "midpoint": "中点/转折",
    "climax": "高潮/决战",
    "resolution": "结局/尾声",
}
STAGE_ORDER = list(STAGES)
STAGE_ALIASES = {label: key for key, label in STAGES.items()}
ATMOSPHERES = {
    "bright_warm": "明亮温馨",
    "dark_oppressive": "阴暗压抑",
    "tense_exciting": "紧张刺激",
    "mysterious_eerie": "神秘诡异",
    "sad_desolate": "悲伤凄凉",
    "aesthetic_romantic": "唯美浪漫",
    "epic_majestic": "史诗壮丽",
}
ATMOSPHERE_ALIASES = {label: key for key, label in ATMOSPHERES.items()}
RELATIONSHIPS = {"setup_payoff": "伏笔回收", "causes": "因果承接", "reversal": "认知反转"}

MIN_SETUP_PAIRS = 2


def required_setup_pairs(plot_count: int) -> int:
    """How many setup_payoff edges a chain of ``plot_count`` beats can carry.

    An edge is one (source, target, type), so a setup_payoff pair cannot double as
    the causal edge between the same two beats. Three beats have exactly three
    forward pairs, two of which must be causal, so only one pair is left; asking
    for two there makes the chain impossible to validate.
    """
    forward = plot_count * (plot_count - 1) // 2
    return min(MIN_SETUP_PAIRS, max(0, forward - (plot_count - 1)))


DRAMATIC_FIELDS = ("goal", "obstacle", "choice", "consequence")
# A registered name longer than this is almost always a description pasted in.
MAX_ASSET_NAME_LENGTH = 12


@dataclass(slots=True)
class PlotRequest:
    idea: str
    target_plot_count: int = 8
    keywords: list[str] = field(default_factory=list)
    working_title: str = ""
    visual_style: str = "cinematic_realism"
    genre: str = "modern_urban"
    aspect_ratio: str = "16:9"
    protagonist_seed: str = ""
    extra_requirements: str = ""


@dataclass(slots=True)
class PlotChain:
    script: dict
    story_arc: dict
    plots: list[dict]
    relationships: list[dict]
    validation: list[str] = field(default_factory=list)

    @property
    def title(self) -> str:
        return self.script["title"]

    @property
    def characters(self) -> list[dict]:
        return self.script["globalCharacters"]

    @property
    def locations(self) -> list[dict]:
        return self.script.get("globalLocations", [])

    @property
    def props(self) -> list[dict]:
        return self.script.get("globalProps", [])

    def to_dict(self) -> dict:
        return {
            "script": self.script,
            "storyArc": self.story_arc,
            "plots": self.plots,
            "relationships": self.relationships,
        }

    @classmethod
    def from_dict(cls, payload: dict, *, mode: str = "generated") -> "PlotChain":
        script = payload.get("script") or {}
        chain = cls(
            script=script,
            story_arc=payload.get("storyArc") or {},
            plots=payload.get("plots") or [],
            relationships=payload.get("relationships") or [],
        )
        chain.validate(mode=mode)
        return chain

    # -- validation

    def validate(self, *, mode: str = "generated") -> None:
        """Reject a chain the world coder cannot build or the film cannot stage.

        ``generated`` enforces the LLM-narrative heuristics as hard errors.
        ``edited`` / ``imported`` keep every world-facing invariant hard but report
        narrative shape (five stages, causal edges, setup/payoff, dramatic fields)
        as warnings: a user editing a beat, or importing a finished script, must
        not have to invent structure to save.
        """
        if mode not in ("generated", "edited", "imported"):
            raise ValueError(f"unknown plot-chain mode {mode!r}")
        strict = mode == "generated"
        warnings: list[str] = []

        def fail(message: str) -> None:
            if strict:
                raise ValueError(message)
            warnings.append(message)

        script = self.script
        for key in ("title", "logline", "stylePrompt"):
            require_text(script.get(key), f"script.{key}")
        script["visualStyle"] = _normalize(
            script.get("visualStyle"), STYLE_ALIASES, VISUAL_STYLES, "script.visualStyle"
        )
        script["genre"] = _normalize(script.get("genre"), GENRE_ALIASES, GENRES, "script.genre")
        script["aspectRatio"] = _normalize(script.get("aspectRatio"), {}, ASPECT_RATIOS, "script.aspectRatio")

        characters = require_list(script.get("globalCharacters"), "script.globalCharacters", min_length=1)
        for index, character in enumerate(characters):
            where = f"script.globalCharacters[{index}]"
            require_text(character.get("name"), f"{where}.name")
            require_text(
                character.get("appearance"), f"{where}.appearance (a bare name has no face to render)"
            )

        locations = require_list(script.get("globalLocations", []), "script.globalLocations")
        props = require_list(script.get("globalProps", []), "script.globalProps")
        if not locations:
            raise ValueError(
                "script.globalLocations is empty: every place a beat happens must be registered once"
            )
        _check_table(locations, "场景", script, strict=strict, warnings=warnings)
        _check_table(props, "道具", script, strict=strict, warnings=warnings)

        names = {c["name"] for c in characters}
        location_names = {item["name"] for item in locations}
        prop_names = {item["name"] for item in props}

        plots = require_list(self.plots, "plots", min_length=1)
        if [plot.get("plotId") for plot in plots] != list(range(1, len(plots) + 1)):
            raise ValueError(
                f"plotId must run 1..{len(plots)} in order; got {[p.get('plotId') for p in plots]}"
            )

        used_locations, used_props = set(), set()
        for index, plot in enumerate(plots):
            where = f"plots[{index}] (plotId {plot.get('plotId')})"
            require_text(plot.get("title"), f"{where}.title")
            require_text(plot.get("actionPrompt"), f"{where}.actionPrompt")
            require_text(plot.get("location"), f"{where}.location")
            plot["plotStage"] = _normalize(plot.get("plotStage"), STAGE_ALIASES, STAGES, f"{where}.plotStage")
            plot["atmosphere"] = _normalize(
                plot.get("atmosphere"), ATMOSPHERE_ALIASES, ATMOSPHERES, f"{where}.atmosphere"
            )
            require_int(
                plot.get("emotionalIntensity", 5), f"{where}.emotionalIntensity", minimum=1, maximum=10
            )
            cast = require_list(plot.get("involvedCharacters"), f"{where}.involvedCharacters", min_length=1)
            unknown = [name for name in cast if name not in names]
            if unknown:
                raise ValueError(f"{where} casts undefined characters {unknown}; only {sorted(names)} exist")
            if plot["location"] not in location_names:
                raise ValueError(
                    f"{where}.location {plot['location']!r} is not in globalLocations {sorted(location_names)}"
                )
            used_locations.add(plot["location"])
            key_props = require_list(plot.get("keyProps", []), f"{where}.keyProps")
            unknown = [name for name in key_props if name not in prop_names]
            if unknown:
                raise ValueError(f"{where}.keyProps {unknown} are not in globalProps {sorted(prop_names)}")
            used_props.update(key_props)
            states = plot.get("propStates") or {}
            stray = [name for name in states if name not in key_props]
            if stray:
                raise ValueError(f"{where}.propStates mentions {stray} outside its own keyProps")
            missing = [name for name in DRAMATIC_FIELDS if not str(plot.get(name, "")).strip()]
            if missing:
                fail(f"{where} is missing the dramatic fields {missing}")

        stages = [STAGE_ORDER.index(plot["plotStage"]) for plot in plots]
        if stages != sorted(stages):
            fail("plotStage must only move forward: setup -> rising -> midpoint -> climax -> resolution")
        if len(set(stages)) < len(STAGE_ORDER) and len(plots) >= len(STAGE_ORDER):
            missing = [STAGES[stage] for stage in STAGE_ORDER if STAGE_ORDER.index(stage) not in set(stages)]
            fail(f"narrative stages missing: {missing}")

        unused = sorted(location_names - used_locations)
        if unused:
            fail(f"globalLocations {unused} are never used by a beat; delete them or use them")
        unused = sorted(prop_names - used_props)
        if unused:
            fail(f"globalProps {unused} are never used by a beat; delete them or use them")

        ids = {plot["plotId"] for plot in plots}
        seen = set()
        causal = set()
        setup_pairs = 0
        for index, edge in enumerate(require_list(self.relationships, "relationships")):
            where = f"relationships[{index}]"
            source = require_int(edge.get("fromPlotId"), f"{where}.fromPlotId", minimum=1)
            target = require_int(edge.get("toPlotId"), f"{where}.toPlotId", minimum=1)
            kind = str(edge.get("type", ""))
            if kind not in RELATIONSHIPS:
                raise ValueError(f"{where}.type {kind!r} must be one of {sorted(RELATIONSHIPS)}")
            if source not in ids or target not in ids:
                raise ValueError(f"{where} references a plot that does not exist")
            if source >= target:
                raise ValueError(f"{where} must point forward ({source} -> {target})")
            key = (source, target, kind)
            if key in seen:
                raise ValueError(f"{where} duplicates {key}")
            seen.add(key)
            if kind in ("causes", "reversal"):
                causal.add((source, target))
            else:
                setup_pairs += 1

        unlinked = [number for number in range(2, len(plots) + 1) if (number - 1, number) not in causal]
        if unlinked:
            fail(f"plots {unlinked} have no causes/reversal edge from the beat before them")
        # Every edge is a single (source, target, type), so a setup_payoff pair cannot
        # also be the causal edge between the same two beats. With few beats the
        # adjacent causal edges consume almost every forward pair (three beats have
        # exactly three forward edges, two of which must be causal).
        required_setup = required_setup_pairs(len(plots))
        if setup_pairs < required_setup:
            fail(f"only {setup_pairs} setup_payoff pairs; at least {required_setup} are required")

        self.validation = warnings


def _normalize(value, aliases: dict, table: dict, where: str) -> str:
    text = require_text(value, where)
    key = aliases.get(text, text.lower())
    if key not in table:
        raise ValueError(f"{where} {text!r} must be one of {sorted(table)}")
    return key


def _check_table(
    table: list[dict], label: str, script: dict, *, strict: bool = True, warnings: list[str] | None = None
) -> None:
    def note(message: str) -> None:
        if strict:
            raise ValueError(message)
        if warnings is not None:
            warnings.append(message)

    names = []
    for index, item in enumerate(table):
        where = f"script.{label}[{index}]"
        name = require_text(item.get("name"), f"{where}.name")
        require_text(item.get("description"), f"{where}.description")
        if len(name) > MAX_ASSET_NAME_LENGTH:
            note(
                f"{where}.name {name!r} is longer than {MAX_ASSET_NAME_LENGTH} characters; "
                "the name is the identity, the description carries the look"
            )
        names.append(name)
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ValueError(f"global{label} registers {duplicates} twice; one row per object")
    for a, b in _near_duplicates(names):
        note(
            f"global{label} has two rows for one object: {a!r} / {b!r}; "
            "merge them and put per-beat changes in propStates / locationState"
        )


def _near_duplicates(names: list[str]) -> list[tuple[str, str]]:
    """Rows that are probably one object registered twice.

    Two signals on the head noun (what follows the last 「的」): one name contains
    the other's head noun, or the head nouns share a run of 3+ characters covering
    80% of the shorter one.
    """
    cores = [name.rsplit("的", 1)[-1].strip() or name for name in names]
    pairs = []
    for i, a in enumerate(names):
        for j in range(i + 1, len(names)):
            b, (core_a, core_b) = names[j], (cores[i], cores[j])
            if a == b:
                continue
            contains = (len(core_a) >= 2 and core_a in b) or (len(core_b) >= 2 and core_b in a)
            shorter = min(len(core_a), len(core_b))
            run = _longest_common_run(core_a, core_b)
            if contains or (run >= 3 and run >= 0.8 * shorter):
                pairs.append((a, b))
    return pairs


def _longest_common_run(a: str, b: str) -> int:
    best = 0
    for i in range(len(a)):
        for j in range(len(b)):
            k = 0
            while i + k < len(a) and j + k < len(b) and a[i + k] == b[j + k]:
                k += 1
            best = max(best, k)
    return best


def describe(chain: PlotChain) -> str:
    """Human-readable summary: what a run prints before spending money."""
    lines = [
        f"title: {chain.title}",
        f"logline: {chain.script['logline']}",
        f"style: {chain.script['visualStyle']} / {chain.script['genre']} / {chain.script['aspectRatio']}",
        f"cast: {'、'.join(c['name'] for c in chain.characters)}",
        f"locations: {'、'.join(item['name'] for item in chain.locations)}",
        f"props: {'、'.join(item['name'] for item in chain.props)}",
        f"beats: {len(chain.plots)}",
    ]
    for plot in chain.plots:
        lines.append(
            f"  [{plot['plotId']}] {plot['title']} | {STAGES[plot['plotStage']]} | {plot['location']}"
        )
    return "\n".join(lines)


__all__ = [
    "ASPECT_RATIOS",
    "ATMOSPHERES",
    "DRAMATIC_FIELDS",
    "GENRES",
    "GENRE_ALIASES",
    "MIN_SETUP_PAIRS",
    "PlotChain",
    "PlotRequest",
    "STAGES",
    "STAGE_ALIASES",
    "STAGE_ORDER",
    "STYLE_ALIASES",
    "VISUAL_STYLES",
    "describe",
    "required_setup_pairs",
]
