# Provenance: NASA PCoE Battery Data Set

- **Data set**: "Battery Data Set", NASA Ames Prognostics Data
  Repository, NASA Ames Research Center, Moffett Field, CA.
- **Citation (as requested by the repository)**: B. Saha and
  K. Goebel (2007). "Battery Data Set", NASA Ames Prognostics
  Data Repository, NASA Ames Research Center, Moffett Field, CA.
- **Canonical source**: NASA Prognostics Center of Excellence
  Data Set Repository,
  https://www.nasa.gov/intelligent-systems-division/discovery-and-systems-health/pcoe/pcoe-data-set-repository/
  (data set 5, "Batteries"); also catalogued at
  https://data.nasa.gov/dataset/li-ion-battery-aging-datasets
- **Contents used**: `BatteryAgingARC-FY08Q4` — four Li-ion
  18650 cells (#5, #6, #7, #18) run through charge / discharge /
  impedance profiles at room temperature until a 30 % fade in
  rated capacity. Only the discharge cycles are used here. The
  archive's own README.txt (data description, file list, data
  structure) is preserved next to the raw files.
- **Retrieval (2026-12-13)**: the repository's direct download
  (https://phm-datasets.s3.amazonaws.com/NASA/5.+Battery+Data+Set.zip)
  returned S3 `AccessDenied` on the retrieval date, so the four
  .mat files were fetched from a public mirror of the same
  archive (HES-SO / HE-Arc GitLab, "NASA Battery Dataset",
  data/BatteryAgingARC-FY08Q4). The files are MATLAB v5 mat
  files created 2008-10-01, matching the original experiment
  period. SHA-256 of the retrieved files:

  | file | sha256 |
  |------|--------|
  | B0005.mat | 0eae4585baf3f200c09fe24c5ab884f1889679fc75206ca1aa19da704104f0b0 |
  | B0006.mat | fa818ab4db5db8ab21e910b6dd6c3e20d3761bb9672089e1a4de8f96074616c5 |
  | B0007.mat | d022afa086efaf54ab5b63f05220f5be178c8027e2fa8d68589db0e85a441a3b |
  | B0018.mat | d1e6c923a43ea1c9666b3a90bbb521757a067fd60b4d17dbfaa49c50b179da69 |

- **Licence / terms**: NASA states no explicit licence for this
  data set; the repository provides the data for research use
  and asks for the citation above. The raw .mat files are **not**
  redistributed in this repository (`verification/realdata/raw/`
  is gitignored). What is committed is the derived replay file
  produced by `tools/prepare_realdata.py` (resampled traces with
  injected faults), which is sufficient to reproduce the
  campaign exactly; re-running the adapter on the raw files
  (same SHA-256 as above) reproduces it byte for byte.
