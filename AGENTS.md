# MofuChart repository guidance

- Put the CLI and feature modules under `src/mofuchart/`. Keep analysis, difficulty selection, button mapping, layout, and format serialization independently testable.
- Run `uv sync --locked` and `uv run --locked pytest -q` with Python 3.12 and ffmpeg. Generate fixtures in tests from synthetic signals.
- For format changes, check the target game's source and real exports. Record the source revision, references, and what was verified in `FORMAT_RESEARCH.md`.
- Keep copyrighted media, generated exports, model weights, and cached analysis out of Git. Keep audio files local to the machine on acceptance runs.
- Bump the analysis version when changing cached measurements or their representation. Charting and export settings should reuse the analysis cache.
