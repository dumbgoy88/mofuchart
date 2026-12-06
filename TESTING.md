# Testing

```sh
uv sync --locked
uv run --locked pytest -q
```

The tests create local synthetic WAVs with click trains, a 120-to-150 BPM transition, syncopation, a two-pitch sine melody, and silence. They check BPM within 1 BPM and beat placement within 20 ms on the click fixtures. The suite also exercises analysis caching and overrides, deterministic generation, difficulty ordering, native export and schema checks, validation failures, installation and safe uninstall in a temporary directory, and Steam VDF parsing.

The acceptance run uses the local recording of 無重力で（ね！） by 惑世いと. To reproduce it on the development machine with the optional CPU backend installed, run:

```sh
uv sync --locked --extra demucs
uv run --locked --extra demucs mofuchart generate \
  '/home/dumbgoy/無重力で（ね！）- 惑世いと (Music Video) [UmSQgsqDb5g].opus' \
  --title '無重力で（ね！）' --artist '惑世いと' --composer '可ラッカ' \
  --separation demucs --difficulty all --style balanced --seed 0 --out output --force
uv run --locked --extra demucs mofuchart validate 'output/無重力で-ね-4dc27fc8'
```

The acceptance folder stays in `output/`. The game format checks use the public serializer and real Workshop files. A headless attempt with the installed Steam build stopped at Steamworks initialization before it could load the chart. Live editor and gameplay verification remain open.
