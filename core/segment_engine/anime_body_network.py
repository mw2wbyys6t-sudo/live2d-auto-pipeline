"""Local inference for the 19-part See-through SAM-HQ ViT-H checkpoint.

Architecture reference: shitagaki-lab/see-through, fc4440db7c076518e313f378e28b1504e9886a95
(See-through Authors, Meta and SAM-HQ contributors, Apache-2.0).
Studio implements a single-image forward pass with block streaming and tiled
global attention. No training utilities or code from model folders are imported.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

ENCODER = "img_adapter.sam_img_encoder."
PROMPT = "prompt_adapter.sam_prompt_encoder."
DECODER = "mask_adapter.sam_mask_decoder."


class BodyNetwork:
    def __init__(self, verified_checkpoint: Path, device: str):
        self.device = torch.device(device)
        self.state = torch.load(verified_checkpoint, map_location="cpu", mmap=True,
                                weights_only=True)
        if len(self.state) != 817 or self.state[ENCODER + "pos_embed"].shape != (1, 64, 64, 1280):
            raise ValueError("动漫部件模型结构与当前版本不匹配")

    def weight(self, key):
        # Convert from the on-disk BF16 format on demand. Running the whole
        # encoder in FP16 produces severe mask corruption on Turing GPUs.
        return self.state[key].to(device=self.device, dtype=torch.float32)

    def linear(self, x, name):
        return F.linear(x, self.weight(name + ".weight"), self.weight(name + ".bias"))

    def norm(self, x, name, eps=1e-5):
        return F.layer_norm(x, (x.size(-1),), self.weight(name + ".weight"),
                            self.weight(name + ".bias"), eps)

    def channel_norm(self, x, name):
        return self.norm(x.movedim(1, -1), name, 1e-6).movedim(-1, 1)

    def spatial_attention(self, x, name):
        batch, side, _, channels = x.shape
        length = side * side
        heads = 16
        qkv = self.linear(x, name + ".qkv").reshape(batch, length, 3, heads, -1)
        q, k, v = qkv.permute(2, 0, 3, 1, 4).unbind()
        index = torch.arange(side, device=self.device)
        offsets = index[:, None] - index[None, :] + side - 1
        vertical = self.weight(name + ".rel_pos_h")[offsets]
        horizontal = self.weight(name + ".rel_pos_w")[offsets]
        grid = q.reshape(batch, heads, side, side, -1)
        bias_y = torch.einsum("bnyxc,ykc->bnyxk", grid, vertical)
        bias_x = torch.einsum("bnyxc,xkc->bnyxk", grid, horizontal)
        # Each query still attends to every key. Only the temporary bias and
        # score allocations are tiled (the full tensor alone is 1 GiB).
        tile = 4 if side == 64 else side
        result = torch.empty_like(q)
        for start in range(0, side, tile):
            rows = slice(start, start + tile)
            queries = slice(start * side, (start + tile) * side)
            bias = bias_y[:, :, rows, :, :, None] + bias_x[:, :, rows, :, None, :]
            result[:, :, queries] = F.scaled_dot_product_attention(
                q[:, :, queries], k, v, attn_mask=bias.reshape(batch, heads, -1, length))
        return self.linear(result.transpose(1, 2).reshape_as(x), name + ".proj")

    def encode(self, x):
        patch = ENCODER + "patch_embed.proj"
        x = F.conv2d(x, self.weight(patch + ".weight"), self.weight(patch + ".bias"),
                     stride=16).movedim(1, -1) + self.weight(ENCODER + "pos_embed")
        for index in range(32):
            block = f"{ENCODER}blocks.{index}."
            z = self.norm(x, block + "norm1", 1e-6)
            if index % 8 == 7:
                z = self.spatial_attention(z, block + "attn")
            else:
                # Pad 64x64 features to five 14x14 windows on each axis.
                windows = F.pad(z, (0, 0, 0, 6, 0, 6)).reshape(5, 14, 5, 14, 1280)
                windows = windows.transpose(1, 2).reshape(25, 14, 14, 1280)
                z = self.spatial_attention(windows, block + "attn")
                z = z.reshape(5, 5, 14, 14, 1280).transpose(1, 2).reshape(1, 70, 70, 1280)
                z = z[:, :64, :64]
            x = x + z
            z = self.norm(x, block + "norm2", 1e-6)
            x = x + self.linear(F.gelu(self.linear(z, block + "mlp.lin1")), block + "mlp.lin2")
            if index == 7:
                early = x.movedim(-1, 1)
        neck = ENCODER + "neck."
        x = F.conv2d(x.movedim(-1, 1), self.weight(neck + "0.weight"))
        x = self.channel_norm(x, neck + "1")
        x = F.conv2d(x, self.weight(neck + "2.weight"), padding=1)
        return self.channel_norm(x, neck + "3"), early

    def cross_attention(self, q, k, v, name):
        def project(x, component):
            return self.linear(x, name + "." + component + "_proj").reshape(
                1, x.size(1), 8, -1).transpose(1, 2)

        result = F.scaled_dot_product_attention(project(q, "q"), project(k, "k"), project(v, "v"))
        return self.linear(result.transpose(1, 2).flatten(2), name + ".out_proj")

    def decode_tokens(self, embedding):
        axis = (torch.arange(64, device=self.device, dtype=torch.float32) + 0.5) / 32 - 1
        grid = torch.stack(torch.meshgrid(axis, axis, indexing="xy"), dim=-1).reshape(1, -1, 2)
        phase = (grid @ self.weight(PROMPT + "pe_layer.positional_encoding_gaussian_matrix")) * (2 * math.pi)
        position = torch.cat([phase.sin(), phase.cos()], dim=-1)
        keys = embedding.flatten(2).transpose(1, 2) + self.weight(PROMPT + "no_mask_embed.weight")
        tokens = torch.cat([self.weight(DECODER + name + ".weight")
                            for name in ("iou_token", "mask_tokens", "hf_token")])[None]
        q = tokens
        base = DECODER + "transformer."
        for index in range(2):
            layer = f"{base}layers.{index}."
            if index == 0:
                q = self.cross_attention(q, q, q, layer + "self_attn")
            else:
                q = q + self.cross_attention(q + tokens, q + tokens, q, layer + "self_attn")
            q = self.norm(q, layer + "norm1")
            q = q + self.cross_attention(q + tokens, keys + position, keys,
                                         layer + "cross_attn_token_to_image")
            q = self.norm(q, layer + "norm2")
            q = q + self.linear(F.relu(self.linear(q, layer + "mlp.lin1")), layer + "mlp.lin2")
            q = self.norm(q, layer + "norm3")
            keys = keys + self.cross_attention(keys + position, q + tokens, q,
                                                layer + "cross_attn_image_to_token")
            keys = self.norm(keys, layer + "norm4")
        q = q + self.cross_attention(q + tokens, keys + position, keys, base + "final_attn_token_to_image")
        return self.norm(q, base + "norm_final_attn"), keys.transpose(1, 2).reshape_as(embedding)

    def upsample(self, x, name):
        base = DECODER + name + "."

        def conv(data, index):
            params = self.weight(base + index + ".weight"), self.weight(base + index + ".bias")
            if name == "embedding_maskfeature":
                return F.conv2d(data, *params, padding=1)
            return F.conv_transpose2d(data, *params, stride=2)

        return conv(F.gelu(self.channel_norm(conv(x, "0"), base + "1")), "3")

    def project_classes(self, feature, token, branch):
        classifiers = []
        for part in range(19):
            base = f"mask_adapter.{branch}.{part}.layers."
            hidden = F.relu(self.linear(token, base + "0"))
            hidden = F.relu(self.linear(hidden, base + "1"))
            classifiers.append(self.linear(hidden, base + "2"))
        return torch.stack(classifiers, dim=1) @ feature.flatten(2)

    @torch.inference_mode()
    def predict(self, rgb: np.ndarray):
        height, width = rgb.shape[:2]
        scale = 1024 / max(height, width)
        h, w = max(1, round(height * scale)), max(1, round(width * scale))
        y, x = (1024 - h) // 2, (1024 - w) // 2
        image = torch.from_numpy(np.ascontiguousarray(rgb.transpose(2, 0, 1))).float()[None]
        resized = F.interpolate(image, size=(h, w), mode="bilinear", align_corners=False, antialias=True)
        padded = F.pad(resized, (x, 1024 - x - w, y, 1024 - y - h)).to(self.device)
        mean = padded.new_tensor([123.675, 116.28, 103.53])[:, None, None]
        std = padded.new_tensor([58.395, 57.12, 57.375])[:, None, None]
        embedding, early = self.encode((padded - mean) / std)
        tokens, decoded = self.decode_tokens(embedding)
        base = F.gelu(self.upsample(decoded, "output_upscaling"))
        detail = self.upsample(early, "compress_vit_feat") + self.upsample(embedding, "embedding_encoder")
        detail = detail + self.upsample(base, "embedding_maskfeature")
        logits = self.project_classes(base, tokens[:, 2], "output_hypernetworks_mlps")
        logits += self.project_classes(detail, tokens[:, 5], "hf_mlps")
        logits = logits.reshape(1, 19, 256, 256)
        # Resize in groups to bound GPU and host memory on high-res images.
        for group in logits.split(4, dim=1):
            large = F.interpolate(group, (1024, 1024), mode="bilinear", align_corners=False)
            crop = large[:, :, y:y+h, x:x+w]
            yield F.interpolate(crop, (height, width), mode="bilinear",
                                align_corners=False)[0].cpu().numpy()
