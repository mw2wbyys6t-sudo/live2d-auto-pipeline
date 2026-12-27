# Windows 0.10.13 preview acceptance

## Verified on the test workstation

- Import the pipeline PSD (1024 × 1536) in Cubism Editor FREE 5.3.02 in standard mode at half preview resolution. The character and separate hand, cuff, forearm, skirt and boot layers appeared. Save as CMO3, close and reopen in Editor. The full character and layer tree persisted.
- Load the corresponding exported MOC3, model3, textures, physics and motion directory in Steam VTube Studio. The first import resolved 51 meshes but reported a missing idle motion. Repeat with a fresh model folder and the regenerated vtube.json. The host resolved the motion by filename, retained it after loading and showed changing posture and blinking. Check the new model load segment of Player.log separately from previous warnings.
- Python suite passed 396 tests plus four subtests. The separate VTS regression passed for slash, backslash, basename and empty input. Go packages passed with TEMP and TMP pointing at a writable local directory. Use an isolated LIVE2D_DATA_DIR for both suites.
- The assembled offline runtime passed 20 required imports and a 29,947-resource inventory check. Build the Windows installer with Inno Setup using StudioBundle and StudioShell overrides. Keep every numbered BIN beside the EXE. For a clean extraction check use /VERYSILENT /StudioTest=1 /DIR=<empty-directory> and compare installed bytes with release-manifest.json, the original manifest and the input shell.

- Installed into an empty Windows directory. All 29,949 files matched including shell and manifest, with no extras. The desktop window responded and started the installed API. Offline CPU SD 1.5 repair on an illustrated jacket took 308 seconds for 24,313 selected pixels. Outside pixels were identical. A concurrent run under memory pressure failed to finish. Review the generated region manually.

## Scope and remaining review

The Editor test exercised layer editing and persistence. It did not establish automatic transfer of runtime deformers into CMO3. The VTube Studio test covered local model playback. Camera calibration and live broadcasting were not exercised. One host-tested character does not certify other styles. The ten-character batch finished processing with seven quality blocks and three awaiting review. Long hair, collars and extreme poses still need individual review. Keep artwork, host data, model weights and installer binaries out of the source commit.
