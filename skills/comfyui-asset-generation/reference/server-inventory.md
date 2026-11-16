# Example ComfyUI inventory

An example: one server's saved workflows and installed H3, 3D and image-edit files. It is a routing
hint, not a substitute for live validation — verify every name with
`GET /object_info` before use.

## Saved workflows

| Mode | Saved workflow |
|---|---|
| MiniMax Music 3 | `audio_minimax_music_3.json` |
| Stable Audio 3 Medium | `audio_stable_audio_3_medium.json` |
| MiniMax H3 T2V | `video_minimax_h3_t2v.json` |
| MiniMax H3 I2V | `video_minimax_h3_i2v.json` |
| MiniMax H3 R2V | `video_minimax_h3_r2v.json` |
| MiniMax H3 multi-frame reference | `video_minimax_h3_multiframe_reference.json` |
| Pixal3D / TRELLIS.2 image to model | `3d_pixal3d_trellis2_image_to_model.json` |
| Pixal3D multi-view to model | `3d_pixal3d_multi_views.json` |
| P-H3-Image image edit | `image_p_h3_image_edit.json` |
| Marigold v2 depth | `image_marigold_v2_depth_estimation.json` |
| Marigold v2 surface normals | `image_marigold_v2_surface_normal_estimation.json` |

## H3 model-family mapping

| Component | Installed filename |
|---|---|
| FL2VA diffusion model | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` |
| REF2VA diffusion model | `minimax_h3_ref2va_pruned_int8_convrot.safetensors` |
| Shared text encoder | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` |
| Video VAE | `minimax_h3_video_vae_fp16.safetensors` |
| Audio VAE | `minimax_h3_audio_vae_fp32.safetensors` |
| FL2V Turbo LoRA | `minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors` |
| REF2V Turbo LoRA | `minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors` |

The four user-facing H3 modes are not four independent diffusion models. T2V and
I2V share FL2VA; R2V and multi-frame reference share REF2VA.

## 3D components

| Role | Folder | Installed filename |
|---|---|---|
| Pixal3D diffusion model | `diffusion_models` | `pixal3d_int8_convrot.safetensors` |
| Pixal3D multi-view diffusion model | `diffusion_models` | `pixal3d_multiview_int8_convrot.safetensors` |
| TRELLIS.2 diffusion model | `diffusion_models` | `trellis_2_int8_convrot.safetensors` |
| Shape VAE | `vae` | `trellis_2_shape_vae_bf16.safetensors` |
| Texture VAE | `vae` | `trellis_2_texture_vae_bf16.safetensors` |
| Image encoder | `clip_vision` | `dino_v3_L_naf_fp32.safetensors` |
| Field-of-view estimate | `geometry_estimation` | `moge_2_vitl_normal_fp16.safetensors` |
| Background removal | `background_removal` | `birefnet.safetensors` |

Both 3D workflows are official templates built from core nodes, and the API
templates in this skill keep their node ids. The three diffusion models share
the encoder and both VAEs and schedule as one family.

## Image edit components

The Qwen image-edit family (Qwen-Image-Edit-2511 and its 4-step Lightning LoRA, both Apache-2.0):
`mesh-texture-paint`'s view repaint and the part redraws with `--backend qwen`. It is a separate model
family from H3, P-H3-Image and 3D: free the 3D models before the first paint job.

| Role | Folder | Installed filename |
|---|---|---|
| Qwen-Image-Edit-2511 diffusion model | `diffusion_models` | `qwen_image_edit_2511_int8_convrot.safetensors` |
| Text encoder | `text_encoders` | `qwen_2.5_vl_7b_fp8_scaled.safetensors` |
| VAE | `vae` | `qwen_image_vae.safetensors` |
| Lightning LoRA, 4 steps | `loras` | `Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors` |

The 2D layer fills (`scripts/layer_split.py`) use the same image-edit files.

## P-H3-Image components

P-H3-Image (Pruna AI, built on MiniMax H3 FL2VA) is the default image edit for `mesh-texture-paint`'s
view repaint (`--backend p-h3`; `--backend qwen` takes the Qwen files above) and an opt-in one for this
skill's part and hand redraws (`part_views.py --backend p-h3`; Qwen is their default). Its graph is `mesh-texture-paint`'s `scripts/ph3_paint.py` (`PH3ImageConditioning`:
`image_1` is the picture edited, `image_2`… the references, named `<Picture N>` in the prompt;
`MiniMaxH3SigmaShift`, `ManualSigmas`, `er_sde`, `SamplerCustomAdvanced`); for a single manual edit
use that skill's `ph3_paint.py GUIDE REF OUT --prompt ...` (its
`templates/p_h3_image_view_paint_api.json` is the same graph), not the saved UI workflow.

| Role | Folder | Installed filename | Licence |
|---|---|---|---|
| Diffusion model (the same file as H3 video FL2VA) | `diffusion_models` | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | MiniMax H3 Community License |
| P-H3-Image LoRA | `loras` | `p-h3-image_lora_bf16.safetensors` | MiniMax H3 Community License |
| Text encoder (`CLIPLoader` type `minimax`) | `text_encoders` | `p-h3-image_text_encoder_int8_convrot.safetensors` | MiniMax H3 Community License; its Qwen3-VL-4B parts Apache-2.0 |
| Prompt upsampler (optional, off by default) | `text_encoders` | `p-h3-image_prompt_upsampler_w4a8.safetensors` | Apache-2.0 (Qwen3.5-9B) |
| VAE | `vae` | `p-h3-image_vae_int8_convrot.safetensors` | MiniMax H3 Community License |

The MiniMax H3 Community License excludes some territories, outputs included, asks a commercial
product to name MiniMax H3 in its UI, needs MiniMax's written authorization above a revenue threshold
and forbids training other models on the outputs: the ledger's licence source is `p-h3-image-local`
(`art-asset-registry` → `reference/licences.md`); a game sold in an excluded territory uses
`--backend qwen` (`qwen-image-edit-2511`).

It is its own model family although it loads the H3 video FL2VA file: the LoRA, text encoder and VAE
differ, so free before switching to or from H3 video, Qwen image edit, Qwen-Image-Layered or 3D.

## Depth and normal components

Marigold v2 (Apache-2.0; ledger source `marigold-v2`) estimates a relative depth map and a surface
normal map from one picture: `scripts/depth_map.py` with `templates/marigold_v2_depth_api.json` and
`templates/marigold_v2_normals_api.json`. Each task is a LoRA, a fine-tuned VAE decoder and a stored
conditioning on the Qwen-Image-Edit-2509 diffusion model; no text encoder is loaded. Nodes:
`ConditioningLoader`, `ModelSamplingAuraFlow` with `sampling: img_to_img_velocity`, `ManualSigmas`
`"0.5, 0"`, `MarigoldV2PostProcess`, and `SaveImageAdvanced` for a 32-bit float EXR or a 16-bit PNG.
It is its own model family (the 2509 base is not the 2511 image-edit file): free before and after.

| Role | Folder | Installed filename |
|---|---|---|
| Qwen-Image-Edit-2509 diffusion model (base) | `diffusion_models` | `qwen_image_edit_2509_int8_convrot.safetensors` |
| Depth LoRA | `loras` | `marigold_v2_depth_log_stage2.safetensors` |
| Depth VAE | `vae` | `marigold_v2_depth_log_stage2_vae.safetensors` |
| Depth conditioning | `embeddings` | `marigold_v2_depth_conditioning.safetensors` |
| Normals LoRA | `loras` | `marigold_v2_normals.safetensors` |
| Normals VAE | `vae` | `marigold_v2_normals_vae.safetensors` |
| Normals conditioning | `embeddings` | `marigold_v2_normals_conditioning.safetensors` |

## Layered image components

Qwen-Image-Layered (Apache-2.0) splits a scene into RGBA depth layers (`scripts/scene_layers.py`,
`templates/qwen_image_layered_api.json`). It is its own model family: free the image-edit models
before its first job, and free it before the next family.

| Role | Folder | Installed filename | Licence |
|---|---|---|---|
| Qwen-Image-Layered diffusion model (fp8 mixed) | `diffusion_models` | `qwen_image_layered_fp8mixed.safetensors` | Apache-2.0 |
| Layered VAE | `vae` | `qwen_image_layered_vae.safetensors` | Apache-2.0 |
| Text encoder (shared with image edit) | `text_encoders` | `qwen_2.5_vl_7b_fp8_scaled.safetensors` | Apache-2.0 |

Before every first job in a session, verify these choices through the relevant
`/object_info/{class}` endpoints. A renamed, moved, or removed file invalidates
this inventory.
