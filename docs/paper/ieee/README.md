# U-Mem IEEE manuscript

The manuscript uses the IEEEtran two-column conference class on US Letter paper and the IEEEtran BibTeX bibliography style. The author block currently reads “Anonymous Authors.” Replace it with the approved author list and affiliations when preparing an identified version. Apply the target venue's page limit and submission instructions once the venue is selected. [IEEE conference authoring guidance](https://conferences.ieeeauthorcenter.ieee.org/write-your-paper/authoring-tools-and-templates/)

## Build

Run one of these commands from the directory containing `umem-ieee-paper.tex`. Tectonic resolves the class, packages, fonts, and BibTeX style through its TeX bundle. Once they are cached, add `--only-cached` for a local build.

```sh
latexmk -pdf -interaction=nonstopmode -halt-on-error umem-ieee-paper.tex
```

```sh
tectonic umem-ieee-paper.tex
```

For Overleaf, upload the source ZIP and select `umem-ieee-paper.tex` as the main document. Use pdfLaTeX. The ZIP includes the manuscript, bibliography, and five vector figures.

## Figures and evidence

In the full repository, run the following from this directory to regenerate vector figures using the project's pinned Matplotlib environment and saved public reports. The manuscript can compile directly with the included figures.

```sh
../../../.venv/bin/python make_figures.py
```

| Manuscript evidence | Repository source |
|---|---|
| Benchmark, policies, conditions, and settings | [Protocol freeze](../../../reports/protocol_freeze.json), [policy implementation](../../../umem/policies/core.py) |
| Main task scores, errors, paired contrasts, and trajectories | [Run table](../../../reports/main_results.csv), [group table](../../../reports/group_results.csv), [paired contrasts](../../../reports/paired_differences.csv), [trajectories](../../../reports/trajectories.csv) |
| Suppression and example event traces | [Per-step results](../../../reports/phase7_results.json), [restoration intervals](../../../reports/restoration.csv), [descriptive calculations](../evidence.py) |
| Consistency development outcomes and readers | [Screen audit](../../../reports/consistency/phase84_results.json), [reader comparison](../../../reports/consistency/phase_a_reader_ablation.json) |
| Repair calibration and difficulty check | [Calibration results](../../../reports/repair_pilot/phase_c_results.json), [difficulty results](../../../reports/repair_pilot/difficulty_results.json) |
| Resource use and offline reproducibility | [Resource summaries](../../../reports/resources.json), [Phase 7 verification](../../../reports/phase7_verification.json), [replay archive](../../../reports/phase7_reproducibility.tar.gz) |
