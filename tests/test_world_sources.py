from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from worldmax.agents.world_coder.contract import check_sources


class WorldSourceTests(TestCase):
    def test_figure_module_imports(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            world = root / "case/world"
            (world / "characters").mkdir(parents=True)
            (world / "figure.js").touch()
            character = world / "characters/Gardener.js"
            entries = [{"kind": "character", "path": "characters/Gardener"}]
            for source in ("from '../figure.js'", 'from "../figure.js"', "from\n  '../figure.js'"):
                character.write_text(f"import {{ figure }} {source};\nfigure(THREE, {{}});")
                self.assertEqual(check_sources(root, entries), [], source)
            for source in ("from './figure.js'", "from '../figureXjs'", "from '../figure.js.bak'"):
                character.write_text(f"import {{ figure }} {source};")
                self.assertIn("import figure", str(check_sources(root, entries)), source)


def test_brief_includes_the_validated_height_range():
    from types import SimpleNamespace
    from worldmax.agents.world_coder import contract, prompts

    chain = SimpleNamespace(title="Test", script={"stylePrompt": ""}, characters=[], locations=[], props=[])
    brief = prompts.world_brief(chain, [], {})
    assert f"between {contract.MIN_HEIGHT} and {contract.MAX_HEIGHT} metres" in brief


def test_incomplete_world_does_not_bypass_source_checks(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import pytest
    from worldmax.agents.world_coder import agent
    from worldmax.core.job import Job
    from worldmax.core.config import Settings

    job = Job.create("fixture", outputs=tmp_path)
    job.world_dir.mkdir(exist_ok=True)
    job.world_manifest_path.write_text('{}')
    chain = SimpleNamespace(title="Fixture", script={"stylePrompt": ""}, characters=[], locations=[], props=[])
    monkeypatch.setattr(agent.contract, "story_states", lambda chain: {})
    monkeypatch.setattr(agent.contract, "check_sources", lambda *args: ["invalid proxy"])
    monkeypatch.setattr(agent, "_verify_world", lambda *args: [])

    def repair(world, prompt, *args, **kwargs):
        assert "REPAIR.md" in prompt
        assert "invalid proxy" in (world / "REPAIR.md").read_text()
        raise RuntimeError("repair requested")

    monkeypatch.setattr(agent.session, "run", repair)
    with pytest.raises(RuntimeError, match="repair requested"):
        agent.build_world(job, chain, Settings())
    assert not job.done(agent.STAGE)
