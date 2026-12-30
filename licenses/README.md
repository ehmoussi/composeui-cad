# Third-party licenses

The code of `composeui-cad` is under the MIT license, in `LICENSE`. It uses these libraries:

- **Open CASCADE Technology (OCCT) 8.0.1** is under the GNU Lesser General Public License 2.1, with
  an exception. Both texts are here: `OCCT-LGPL-2.1.txt` and `OCCT-LGPL-exception.txt`. A wheel of
  `composeui-cad` holds OCCT as separate shared libraries. They are built from the
  [source of version 8.0.1](https://github.com/Open-Cascade-SAS/OCCT/tree/V8_0_1) and the patches in
  `patches/occt/` of the [project](https://github.com/ehmoussi/composeui-cad), which are under the
  license of OCCT. The project changed two files. Since 2026-12-29, `StepFile_ReadData.cxx` releases
  the messages of the syntax errors of a STEP file. Since 2026-12-30, `NCollection_DynamicArray.hxx`
  releases the memory of an array that another one replaces. The file `occt.mk` has the commands
  that build OCCT, and `.github/workflows/wheels.yml` the options for each system, so you can
  replace it with your own build.
- **`tests/data/step/screw.step` and `linkrods.step`** come from OCCT. Only the tests and the
  examples use them. No wheel holds them.
