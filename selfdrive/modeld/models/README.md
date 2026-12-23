## Neural networks in openpilot
To view the architecture of the ONNX networks, you can use [netron](https://netron.app/)

## Original comma three driving model experiment

This branch backports the Dark Souls 2 vision and policy models from
[sunnypilot 0.10.3](https://github.com/sunnypilot/sunnypilot/commit/5ac160222e41519c1215590618b5dca0c2928904)
onto the fork's 0.10.1 `master-tici`. The runtime and model files must be updated together.
Use the pinned tinygrad submodule and rebuild the generated metadata and compiled models after changing branches.

The original C3 retains its AR0231 sensor driver, AGNOS 12.8, DOS Panda support,
Subaru interface, and Qt UI. The driver monitoring model stays paired with the
TICI readiness fields. The later phone-detection model requires different messages
and monitoring logic.

### Driving inputs

The narrow and wide inputs each have shape `(1, 12, 128, 256)` with unsigned
8-bit elements. Each contains two YUV420 images separated by four 20 Hz frames.
Each image has four interleaved luminance planes and two chroma planes.

| Policy input | Shape | Meaning |
| --- | --- | --- |
| `desire_pulse` | (1, 25, 8) | Rising edges pooled across each four-frame interval |
| `traffic_convention` | (1, 2) | Left or right-hand traffic |
| `features_buffer` | (1, 25, 512) | Latest vision features in each interval, oldest first |

The policy runs at 20 Hz with five seconds of history sampled at 5 Hz.
The model selector accepts bundles for versions 12 and 13. A selection from the older
TICI catalog falls back to the bundled model. Catalogs built against a different tinygrad
revision are ignored.

### Verification before deployment

Run the model tests after building `selfdrive/modeld`. The synthetic streams exercise
TICI calibration, AR0231 frame geometry, dropped frames, and model messages.
Bench validation on an original C3 is still required. Check all three camera streams,
driver monitoring, repeated Panda connections across cold boots, and sustained
Qualcomm inference timing and frame drops before considering a merge.

## Driver Monitoring Model
* .onnx model can be run with onnx runtimes
* .dlc file is a pre-quantized model and only runs on qualcomm DSPs

### input format
* single image W = 1440 H = 960 luminance channel (Y) from the planar YUV420 format:
  * full input size is 1440 * 960 = 1382400
  * normalized ranging from 0.0 to 1.0 in float32 (onnx runner) or ranging from 0 to 255 in uint8 (snpe runner)
* camera calibration angles (roll, pitch, yaw) from liveCalibration: 3 x float32 inputs

### output format
* 84 x float32 outputs = 2 + 41 * 2 ([parsing example](https://github.com/commaai/openpilot/blob/22ce4e17ba0d3bfcf37f8255a4dd1dc683fe0c38/selfdrive/modeld/models/dmonitoring.cc#L33))
  * for each person in the front seats (2 * 41)
    * face pose: 12 = 6 + 6
      * face orientation [pitch, yaw, roll] in camera frame: 3
      * face position [dx, dy] relative to image center: 2
      * normalized face size: 1
      * standard deviations for above outputs: 6
    * face visible probability: 1
    * eyes: 20 = (8 + 1) + (8 + 1) + 1 + 1
      * eye position and size, and their standard deviations: 8
      * eye visible probability: 1
      * eye closed probability: 1
    * wearing sunglasses probability: 1
    * face occluded probability: 1
    * touching wheel probability: 1
    * paying attention probability: 1
    * (deprecated) distracted probabilities: 2
    * using phone probability: 1
    * distracted probability: 1
  * common outputs 2
    * poor camera vision probability: 1
    * left hand drive probability: 1
