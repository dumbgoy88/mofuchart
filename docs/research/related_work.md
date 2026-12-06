# Automatic rhythm chart generation

The reuse column describes candidate techniques for MofuChart. Performance on DIVA-style charts and permission to reuse any third-party songs, charts, or checkpoints are **UNVERIFIED** here.

| Work | Verified approach and availability | Candidate reuse |
| --- | --- | --- |
| Dance Dance Convolution (Donahue et al., 2017) | **VERIFIED.** The StepMania system separates learning *when* a step occurs from selecting *which* panel pattern occurs. It uses neural audio onset prediction and a separate sequence model. The code is MIT. Its README records legacy TensorFlow and Essentia dependencies. [Paper][ddcpaper], [README, lines 29–50][ddc], [LICENSE][ddclic] | A two-stage baseline. Predict hit timestamps from audio, then use a DIVA/PPD-specific type, pattern and placement generator. |
| Mapperatorinator | **VERIFIED.** The MIT osu! project converts chart features to sparse event tokens and uses Mel frames with a modified Whisper encoder-decoder. It quantizes time at 10 ms and provides coarse positions plus position refinement. [README, lines 222–246][map], [LICENSE][maplic] | A reference for tokenizing timing, control changes and coordinates. Derive a DIVA vocabulary and preserve higher precision at export. |
| osumapper | **VERIFIED.** Apache-2.0 code. Its rhythm model uses CNN/LSTM, FFT features and metrical timing inputs. Its flow GAN generates angular values for groups of notes and a separate constructor places them. [README, lines 34–61][osu], [LICENSE][osulic] | Beat-phase features and phrase-level spatial flow. Replace cursor-motion constraints with DIVA-specific spacing, buttons and simultaneous-note rules. |
| Beat Sage | **VERIFIED.** The hosted Beat Saber generator describes two models trained on human maps, one for timestamps and one for block types. **UNVERIFIED.** A reusable implementation, model download, or open-source license for the hosted system. [Official architecture FAQ][beatsage] | Compare its two-stage design and difficulty conditioning. |
| TaikoNation (Halina and Guzdial, 2021) | **VERIFIED.** osu!taiko generation prioritizes patterned sequences. The published model consumes audio plus chart context and predicts upcoming note sequences. Research code is public. **UNVERIFIED.** A reuse license. The inspected repo has no top-level license. [Paper][taikopaper], [model.py][taiko], [repository tree][taikotree] | Evaluate runs, alternation, repeats and local motif coherence alongside timing accuracy. |
| GenéLive! (Takada et al., AAAI 2023) | **VERIFIED.** Combines beat-guide features with a multiscale convolution stack. The release provides MIT code and documents a StepMania-trained model with MIDI chart output. The paper also covers proprietary game datasets whose reproduction data the repo omits. [README, lines 1–18][gene], [code license section][genelic], [paper][genepaper] | Compare beat-conditioned onset features and multiscale audio windows. Run the model as a timing baseline if its weights and data terms permit the intended use. |

[ddcpaper]: https://proceedings.mlr.press/v70/donahue17a.html
[ddc]: https://github.com/chrisdonahue/ddc/blob/812aa57f31d77a5fb91bc2eb5d1e7d8c03416235/README.md#L29-L50
[ddclic]: https://github.com/chrisdonahue/ddc/blob/812aa57f31d77a5fb91bc2eb5d1e7d8c03416235/LICENSE#L1-L12
[map]: https://github.com/OliBomby/Mapperatorinator/blob/d31a634710945d74eb8efb72d54c0ea85a6d60c2/README.md#L222-L246
[maplic]: https://github.com/OliBomby/Mapperatorinator/blob/d31a634710945d74eb8efb72d54c0ea85a6d60c2/LICENSE#L1-L12
[osu]: https://github.com/kotritrona/osumapper/blob/db1eeabccef4adf822551580731b9ec3d4caec68/README.md#L34-L61
[osulic]: https://github.com/kotritrona/osumapper/blob/db1eeabccef4adf822551580731b9ec3d4caec68/LICENSE#L1-L4
[beatsage]: https://v1.beatsage.com/#frequently-asked-questions
[taikopaper]: https://pcgworkshop.com/archive/halina2021taiko.pdf
[taiko]: https://github.com/emily-halina/TaikoNationV1/blob/5d810bb9c73b3a4b9d503170c441a1734c36853d/model.py#L109-L131
[taikotree]: https://github.com/emily-halina/TaikoNationV1/tree/5d810bb9c73b3a4b9d503170c441a1734c36853d
[gene]: https://github.com/KLab/AAAI-23.6040/blob/43806e50e2a252b2c74acdb5283fdf59002f645b/README.md#L1-L18
[genelic]: https://github.com/KLab/AAAI-23.6040/blob/43806e50e2a252b2c74acdb5283fdf59002f645b/README.md#L246-L249
[genepaper]: https://arxiv.org/abs/2202.12823
