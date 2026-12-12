# UrbanFlow Vision models

Place a licensed and validated YOLOv8 COCO ONNX model in this directory for local inference.

Configure `VISION_ONNX_MODEL_PATH=/models/model-name.onnx` in your local `.env`. The Docker Compose worker mounts this directory read-only at `/models`.

Model files are intentionally excluded from Git. Do not commit proprietary, unlicensed, or large model weights. The initial detector expects a single-input YOLOv8 COCO model with 80 class scores and output shape `[1, 84, candidates]` or `[1, candidates, 84]`.

A model file being loadable does not establish accuracy. Validate it against representative, lawfully obtained Lagos road-camera footage, including day/night, rain, occlusion, motorcycles and dense traffic, before operational use.
