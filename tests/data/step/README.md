# STEP test files

- `screw.step` and `linkrods.step` come from the `data/step` directory of
  [OCCT](https://github.com/Open-Cascade-SAS/OCCT).
- `nist_ctc_04_asme1_rd.stp` comes from the
  [NIST MBE PMI Validation and Conformance Testing Project](https://www.nist.gov/el/systems-integration-division-73400/mbe-pmi-validation-and-conformance-testing/download-free-cad).
  NIST allows the use of these files without restrictions. Its use here does not imply that NIST
  endorses this project.
- `antenna.step` was written with OCCT for the tests: a box of 40 × 40 × 20 mm under the origin, and
  on it an antenna of 1 × 1 × 200 mm, along z. The antenna is modeled along x, and the assembly
  turns it.
- `assembly.step` was written with OCCT for the tests: a green frame of 100 × 60 × 10 mm with a
  yellow top, a pair of red bolts, and a part without a color, whose name has an accent.
- `loose_edge.step` was written with OCCT for the tests: the same box, and an edge of no face, from
  the origin to 200 mm along z.
- `flat_face.step` was written with OCCT for the tests: the same box, and a face without a surface,
  between 150 and 200 mm along z. OCCT cannot divide it into triangles.
