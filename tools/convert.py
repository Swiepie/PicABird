"""Turns Birder into the compact version for the app. Only needed when the model changes.

This needs PyTorch (`pip install torch birder onnx onnxscript onnxruntime`) and the .pt file of Birder:
`python -m tools.convert model.pt`. The repo only holds the drawing of the network and the recipe for
adding the weights; get_model.py fetches the weights itself and does not need PyTorch.
"""
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import onnx
import torch
from birder.model_registry import registry
from onnx import TensorProto, numpy_helper
from onnxruntime.quantization import QuantType, quantize_dynamic
from onnxruntime.quantization.shape_inference import quant_pre_process

from .get_model import RECIPE, SKELETON, WEIGHTS, compact, lay_out

SIZE = 336


def export(source: str, folder: Path) -> onnx.ModelProto:
    """The whole model, with the large tables as 8-bit integers: a quarter of the size."""
    saved = torch.load(source, map_location="cpu", weights_only=True)
    net = registry.net_factory("rope_vit_reg4_b14", len(saved["class_to_idx"]), size=(SIZE, SIZE))
    net.load_state_dict(saved["state"])
    torch.onnx.export(net.eval(), torch.zeros(1, 3, SIZE, SIZE), folder / "full.onnx", input_names=["photo"],
                      output_names=["species"], opset_version=18, dynamo=False)
    quant_pre_process(folder / "full.onnx", folder / "ready.onnx", skip_symbolic_shape=True)
    quantize_dynamic(folder / "ready.onnx", folder / "compact.onnx", op_types_to_quantize=["MatMul", "Gemm"],
                     per_channel=True, weight_type=QuantType.QInt8, extra_options={"MatMulConstBOnly": True})
    return onnx.load(folder / "compact.onnx")


def share_constants(graph: onnx.GraphProto) -> None:
    """Every layer has the same tables with positions: keeping them once is enough."""
    first, same = {}, {}
    for tensor in list(graph.initializer):
        content = (tensor.data_type, tuple(tensor.dims), numpy_helper.to_array(tensor).tobytes())
        if content in first:
            same[tensor.name] = first[content]
            graph.initializer.remove(tensor)
        else:
            first[content] = tensor.name
    for node in graph.node:
        node.input[:] = [same.get(name, name) for name in node.input]


def main(source: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        model = export(source, Path(folder))
    share_constants(model.graph)
    saved = torch.load(source, map_location="cpu", weights_only=True)
    state = {name: value.numpy() for name, value in saved["state"].items()}
    # Which table in the network is which one from the file, and with what operation?
    known = {}
    for name, value in state.items():
        for way in ("plain", "numbers", "scale") if value.ndim == 2 else ("plain",):
            made = compact(value, way)
            known[made.dtype.str, made.shape, made.tobytes()] = name, way
    recipe = []
    for tensor in model.graph.initializer:
        value = numpy_helper.to_array(tensor)
        found = known.get((value.dtype.str, value.shape, value.tobytes()))
        if found:
            recipe.append((tensor, value, found))
    places, _ = lay_out([value.nbytes for _, value, _ in recipe])
    for (tensor, value, _), place in zip(recipe, places):
        tensor.ClearField("raw_data")
        tensor.ClearField("float_data")
        tensor.ClearField("int32_data")
        tensor.data_location = TensorProto.EXTERNAL
        del tensor.external_data[:]
        for key, setting in (("location", WEIGHTS), ("offset", place), ("length", value.nbytes)):
            tensor.external_data.add(key=key, value=str(setting))
    SKELETON.write_bytes(model.SerializeToString())
    RECIPE.write_text(json.dumps([found for *_, found in recipe], indent=0), "utf-8")
    print(f"{len(recipe)} tables in the recipe, {SKELETON.stat().st_size / 1e6:.1f} MB stays in the repo.")
    print("Still separate in the network:", [(t.name, list(t.dims)) for t in model.graph.initializer
                                        if t.data_location != TensorProto.EXTERNAL and np.prod(t.dims) > 3000])


if __name__ == "__main__":
    main(sys.argv[1])
