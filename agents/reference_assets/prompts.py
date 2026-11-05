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
WHITE = ("Seamless pure white background (#FFFFFF) edge to edge: no room, no furniture, "
         "no window, no scenery, no floor line, no shadow cast on the background.")
NOT_CG = ("No CGI or game-engine look, no clay or toy-plastic surfaces, no flat untextured "
          "walls, no waxy skin, no oversharpening.")


def medium(chain) -> str:
    """How the finished frame should look: a photograph, or a frame in the film's style."""
    style = chain.script.get("stylePrompt", "")
    if chain.script.get("visualStyle") in PHOTOREAL_STYLES:
        return f"a real photograph from a film shoot ({style})"
    return f"a finished film frame in this style: {style}"


def character_front(character: dict, chain) -> str:
    return "\n\n".join([
        f"Full-body front-view reference of {character['name']}: standing upright, arms relaxed, "
        "neutral expression, looking straight at the camera, the whole body from head to feet in frame.",
        f"Appearance (follow exactly): {character['appearance']}",
        f"Rendered as {medium(chain)}.",
        "This is the character's canon image: the same face, build, hair and outfit will be copied "
        "from it into every scene, so make every feature clear and distinctive.",
        WHITE + " Nobody else, no props, no scenery. " + NO_TEXT,
    ])


def character_closeup(character: dict, chain) -> str:
    return "\n\n".join([
        f"Image 0 is the canon full-body image of {character['name']}.",
        "Make a head-and-shoulders close-up of the same person: identical face, skin, hair, "
        "age, and the same outfit at the collar. Facing the camera, neutral expression, eyes open.",
        f"Rendered as {medium(chain)}.",
        WHITE + " " + NO_TEXT,
    ])


def location_base(location: dict, chain) -> str:
    return "\n\n".join([
        f"Image 0 is a render of the 3D blockout of a place: {location['name']}.",
        "Keep Image 0's structure exactly: the camera position, perspective and framing; the "
        "position, size and shape of every wall, floor, opening, piece of furniture and light "
        "source. Do not add, remove, move or resize any major element.",
        f"Turn it into {medium(chain)} of this place: {location['description']}",
        "Give every surface its real material and wear, add small set dressing that fits the "
        "description on the existing surfaces, and light it naturally from the light sources that are there.",
        "Nobody in the frame: no people, no animals. " + NOT_CG + " " + NO_TEXT,
    ])


def location_variant(location: dict, chain, time_of_day: str, state: str) -> str:
    change = []
    if time_of_day:
        change.append(f"the time of day is {time_of_day}: change the light, sky and shadows to match")
    if state:
        change.append(f"in this part of the story the place is changed like this: {state}")
    return "\n\n".join([
        f"Image 0 is a render of the 3D blockout of {location['name']} at a specific moment. "
        "Image 1 is the canon photograph of the same place.",
        "Keep Image 0's camera and layout exactly, including whatever it shows changed. "
        "Copy materials, colours, textures and set dressing from Image 1 so that both are "
        "unmistakably the same place.",
        "At this moment " + "; and ".join(change) + ".",
        f"Rendered as {medium(chain)}. Nobody in the frame. " + NOT_CG + " " + NO_TEXT,
    ])


def prop_base(prop: dict, chain) -> str:
    return "\n\n".join([
        f"Image 0 is a render of the 3D blockout of an object: {prop['name']}.",
        "Keep its shape, proportions and parts exactly as in Image 0.",
        f"Turn it into {medium(chain)} of the object: {prop['description']}",
        "The object alone, centred, evenly lit, on a plain light-grey background; real material, "
        "colour and every distinguishing detail clearly visible. No hands, no scene. " + NOT_CG + " " + NO_TEXT,
    ])


def prop_state(prop: dict, chain, state: str) -> str:
    return "\n\n".join([
        f"Image 0 is a render of {prop['name']} in a changed state; Image 1 is its canon image.",
        f"Show the same object — material, colour and details from Image 1 — in this state: {state}. "
        "Keep the state's shape from Image 0.",
        f"Rendered as {medium(chain)}, alone on a plain light-grey background. " + NOT_CG + " " + NO_TEXT,
    ])


def shot_frame(shot: dict, chain, entries: list[tuple[str, str]]) -> str:
    """The first frame of a shot: Image 0 is the proxy's frame, the rest are the library."""
    lines = [
        "Image 0 is the first frame of a shot rendered from the film's 3D blockout. It is the "
        "source of truth for composition: keep the camera viewpoint, crop, perspective, the "
        "number of people, each person's position, scale, pose and facing, every object's "
        "position, and the depth order exactly. Do not add, remove or move anything.",
        f"Repaint it as {medium(chain)}: real materials, light, skin, hair and fabric.",
        "",
    ]
    lines += [f"Image {index + 1}: {label}." for index, (label, _) in enumerate(entries)]
    cast = shot.get("cast", [])
    lines.append("")
    if cast:
        lines.append(f"The people in frame are exactly: {'、'.join(cast)}. Each one's face, hair, build "
                     "and outfit must be copied from their reference image above; pose and position stay as in Image 0.")
    else:
        lines.append("Nobody is in frame.")
    if shot.get("timeOfDay"):
        lines.append(f"Time of day: {shot['timeOfDay']}.")
    if shot.get("locationState"):
        lines.append(f"The place at this moment: {shot['locationState']}.")
    for name, state in (shot.get("propStates") or {}).items():
        lines.append(f"{name} at this moment: {state}.")
    lines.append(f"What the frame shows: {shot['ffDesc']}")
    lines.append(NOT_CG + " " + NO_TEXT)
    return "\n".join(lines)


__all__ = ["character_closeup", "character_front", "location_base", "location_variant", "medium",
           "prop_base", "prop_state", "shot_frame"]
