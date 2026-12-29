# Third-party licenses

The code of `composeui-cad` is under the MIT license, in `LICENSE`. It uses these libraries:

- **Open CASCADE Technology (OCCT) 8.0.1** is under the GNU Lesser General Public License 2.1, with
  an exception. Both texts are here: `OCCT-LGPL-2.1.txt` and `OCCT-LGPL-exception.txt`. A wheel of
  `composeui-cad` holds OCCT as separate shared libraries, built without a change from the
  [source of version 8.0.1](https://github.com/Open-Cascade-SAS/OCCT/tree/V8_0_1). The file
  `occt.mk` has the commands that build them, and `.github/workflows/wheels.yml` the options for each
  system, so you can replace them with your own build.
- **`tests/data/step/screw.step` and `linkrods.step`** come from OCCT. Only the tests and the
  examples use them. No wheel holds them.
