import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from worldmax.core.config import Settings
from worldmax.backends.video.local_checks import checkpoint_problem, device_problems, local_problems


class LocalChecksTests(TestCase):
    def test_cuda_visibility(self):
        torch = Mock()
        torch.cuda.device_count.return_value = 1
        torch.device.side_effect = lambda value: SimpleNamespace(
            type=value.split(":")[0], index=int(value.split(":")[1]) if ":" in value else None)
        settings = Settings()
        self.assertIn("WORLDMAX_TEXT_DEVICE", str(device_problems(settings, torch)))
        settings.text_device = "cuda"
        self.assertEqual(device_problems(settings, torch), [])
        for value in ("cpu", "cuda:bad", "cuda:2"):
            settings.generation_device = value
            self.assertIn("WORLDMAX_GENERATION_DEVICE", str(device_problems(settings, torch)))
        torch.cuda.is_available.return_value = False
        self.assertIn("CUDA is unavailable", str(device_problems(settings, torch)))

    def test_localized_checkpoint(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            index = root / "modular_model_index.json"
            self.assertIn("missing", checkpoint_problem(root))
            index.write_text("broken")
            self.assertIn("verify-only", checkpoint_problem(root))
            for path in ("elsewhere", str(root)):
                index.write_text(json.dumps({"vae": ["a", "b", {"pretrained_model_name_or_path": path}]}))
                if path == "elsewhere":
                    self.assertIn("outside", checkpoint_problem(root))
            self.assertIn("transformer_ref", checkpoint_problem(root))
            for name in ("text_encoder", "transformer", "transformer_ref", "vae", "audio_vae"):
                (root / name).mkdir()
                (root / name / "model.safetensors").write_bytes(b"fixture")
            self.assertIsNone(checkpoint_problem(root))
            (root / "transformer/model.safetensors").rename(root / "transformer/model-00001-of-00002.safetensors")
            self.assertIn("transformer", checkpoint_problem(root))
            (root / "transformer/model-00002-of-00002.safetensors").write_bytes(b"fixture")
            self.assertIsNone(checkpoint_problem(root))

    @patch.dict("sys.modules", {"torch": None})
    def test_missing_gpu_runtime_does_not_hide_configuration_errors(self):
        with TemporaryDirectory() as folder:
            errors = str(local_problems(Settings(model_root=Path(folder), keep_steps=21)))
            for term in ("checkpoint", "WORLDMAX_KEEP_STEPS", "torch", "uv sync --locked --extra gpu"):
                self.assertIn(term, errors)
