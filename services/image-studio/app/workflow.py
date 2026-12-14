"""Server-owned ComfyUI graphs for Qwen-Image-Edit 2511, Chroma1-HD, HunyuanImage 3.0 and Krea 2 Turbo.

One graph produces one image. Settings follow the official ComfyUI templates and
were checked on the RTX 5090 Pod on 19.10.2026 (scratch bench, see OPERATIONS.md).
"""
import math
import re

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,160}\Z")
SIZES = {(1024, 1024), (1152, 864), (864, 1152), (1280, 720), (720, 1280)}

QWEN_UNET = "qwen_image_edit_2511_fp8mixed.safetensors"
QWEN_CLIP = "qwen_2.5_vl_7b_fp8_scaled.safetensors"
QWEN_VAE = "qwen_image_vae.safetensors"
QWEN_LIGHTNING = "Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors"
QWEN_NSFW = "qwen-image-edit-plus-nsfw-lora.safetensors"
CHROMA_UNET = "Chroma1-HD.safetensors"
CHROMA_CLIP = "t5xxl_fp8_e4m3fn_scaled.safetensors"
CHROMA_VAE = "ae.safetensors"
HUNYUAN_MODEL = "hunyuan_image_3_instruct_distil_w4a8.safetensors"
HUNYUAN_VAE = "hunyuan_image_3_vae_fp16.safetensors"
HUNYUAN_VISION = "hunyuan_image_3_instruct_distil_siglip2_so400m_naflex.safetensors"
QWEN_HEAD_SWAP = "bfs_head_v5_2511_merged_version_rank_16_fp16.safetensors"
# BFS Head Swap V5 is trained on this exact prompt and on "Picture 1 = target frame, Picture 2 = head".
HEAD_SWAP_PROMPT = ("head_swap: start with Picture 1 as the base image, keeping its lighting, environment, and background. remove "
                    "the head from Picture 1 completely and replace it with the head from Picture 2, strictly preserving the hair, "
                    "eye color, and nose structure of Picture 2. copy the eye direction, head rotation, and micro-expressions from "
                    "Picture 1.")
KREA_UNET = "krea2_turbo_fp8_scaled.safetensors"
KREA_CLIP = "qwen3vl_4b_fp8_scaled.safetensors"
KREA_LORAS = {"realism": "krea2_realism_lora.safetensors", "nsfw": "krea2_turbo_18plus_v2_r128.safetensors"}

# model -> quality -> (steps, cfg); steps/cfg in a request override these within LIMITS.
DEFAULTS = {
    "qwen": {"fast": (8, 1.0), "full": (40, 4.0)},
    "chroma": {"fast": (26, 3.5), "full": (40, 3.5)},
    "hunyuan": {"fast": (8, 1.0), "full": (8, 1.0)},
    "krea": {"fast": (8, 1.0), "full": (12, 1.0)},
}
LIMITS = {"qwen": (4, 60), "chroma": (10, 60), "hunyuan": (4, 16), "krea": (4, 20)}
MAX_REFS = {"qwen": 3, "chroma": 0, "hunyuan": 3, "krea": 0}
CHROMA_NEGATIVE = ("low quality, blurry, cartoon, illustration, 3d render, plastic skin, airbrushed, deformed hands, "
                   "extra fingers, watermark, text")


def _number(value, minimum, maximum, label):
    value = float(value)
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(f"Invalid {label}")
    return value


def resolve(params: dict) -> dict:
    """Validated model settings shared by the API, the worker and the gateway tests."""
    model = params.get("model", "qwen")
    if model not in DEFAULTS:
        raise ValueError("Unsupported model")
    quality = params.get("quality", "fast")
    if quality not in ("fast", "full"):
        raise ValueError("Unsupported quality")
    steps, cfg = DEFAULTS[model][quality]
    lo, hi = LIMITS[model]
    if params.get("steps") is not None:
        steps = int(_number(params["steps"], lo, hi, "steps"))
    if params.get("cfg") is not None:
        cfg = _number(params["cfg"], 1, 10, "cfg")
    nsfw = _number(params.get("nsfw_strength", 0) or 0, 0, 1.5, "LoRA strength")
    if nsfw and model not in ("qwen", "krea"):
        raise ValueError("NSFW LoRA is only available for Qwen and Krea 2")
    mode = params.get("mode", "generate")
    if mode not in ("generate", "swap") or (mode == "swap" and model != "qwen"):
        raise ValueError("Unsupported mode")
    realism = _number(params.get("realism_strength", 0) or 0, 0, 1.5, "LoRA strength")
    if realism and model != "krea":
        raise ValueError("Realism LoRA is only available for Krea 2")
    return {"model": model, "quality": quality, "steps": steps, "cfg": cfg, "nsfw_strength": nsfw,
            "realism_strength": realism, "mode": mode}


def build_workflow(params: dict, references_uploaded_names: list) -> dict:
    """Return the graph used as the `prompt` property of ComfyUI POST /prompt.

    References are uploaded filenames or {name, ...} dictionaries (weights are ignored:
    the models read reference images directly from the prompt).
    """
    settings = resolve(params)
    model = settings["model"]
    names = []
    for reference in references_uploaded_names:
        name = reference["name"] if isinstance(reference, dict) else reference
        if not isinstance(name, str) or not NAME.fullmatch(name) or not name.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            raise ValueError("Invalid reference filename")
        names.append(name)
    if len(names) > MAX_REFS[model]:
        raise ValueError("Too many references for this model")
    swap = settings["mode"] == "swap"
    if swap:
        # Request order: Picture 1 = heroine, Picture 2 = frame. BFS needs the frame first.
        if len(names) != 2:
            raise ValueError("Swap needs the heroine and the target frame")
        names = [names[1], names[0]]
    width, height = int(params.get("width", 1024)), int(params.get("height", 1024))
    if (width, height) not in SIZES:
        raise ValueError("Unsupported base size")
    seed = int(params.get("seed", 0))
    if not 0 <= seed <= 2**63 - 1:
        raise ValueError("Invalid seed")
    prompt = str(params.get("prompt", "")).strip()
    negative = str(params.get("negative_prompt", "") or "").strip()
    if swap:
        prompt, negative = HEAD_SWAP_PROMPT, ""
    if not prompt or len(prompt) > 6000 or len(negative) > 3000:
        raise ValueError("Invalid prompt length")
    prefix = str(params.get("output_prefix", "imagegen"))
    if not NAME.fullmatch(prefix):
        raise ValueError("Invalid output prefix")
    upscale = int(params.get("upscale", 1))
    if upscale not in (1, 2):
        raise ValueError("Only 1x and 2x output supported")

    graph = {}

    def add(kind, **inputs):
        node_id = str(len(graph) + 1)
        graph[node_id] = {"class_type": kind, "inputs": inputs}
        return [node_id, 0]

    def sample(model_ref, positive, negative_ref, latent, scheduler):
        return add("KSampler", model=model_ref, positive=positive, negative=negative_ref, latent_image=latent,
                   seed=seed, steps=settings["steps"], cfg=settings["cfg"], sampler_name="euler",
                   scheduler=scheduler, denoise=1.0)

    if model == "qwen":
        unet = add("UNETLoader", unet_name=QWEN_UNET, weight_dtype="default")
        clip = add("CLIPLoader", clip_name=QWEN_CLIP, type="qwen_image", device="default")
        vae = add("VAELoader", vae_name=QWEN_VAE)
        current = unet
        if settings["quality"] == "fast":
            current = add("LoraLoaderModelOnly", model=current, lora_name=QWEN_LIGHTNING, strength_model=1.0)
        if settings["nsfw_strength"]:
            current = add("LoraLoaderModelOnly", model=current, lora_name=QWEN_NSFW, strength_model=settings["nsfw_strength"])
        if swap:
            current = add("LoraLoaderModelOnly", model=current, lora_name=QWEN_HEAD_SWAP, strength_model=1.0)
        current = add("ModelSamplingAuraFlow", model=current, shift=3.1)
        current = add("CFGNorm", model=current, strength=1.0)
        images = {}
        for index, name in enumerate(names):
            images[f"image{index + 1}"] = add("FluxKontextImageScale", image=add("LoadImage", image=name))
        positive = add("TextEncodeQwenImageEditPlus", clip=clip, prompt=prompt, vae=vae, **images)
        negative_cond = add("TextEncodeQwenImageEditPlus", clip=clip, prompt=negative if settings["cfg"] > 1 else "", vae=vae, **images)
        positive = add("FluxKontextMultiReferenceLatentMethod", conditioning=positive, reference_latents_method="index_timestep_zero")
        negative_cond = add("FluxKontextMultiReferenceLatentMethod", conditioning=negative_cond, reference_latents_method="index_timestep_zero")
        if swap:
            # The result keeps the frame's own size and aspect ratio.
            latent = add("VAEEncode", pixels=images["image1"], vae=vae)
        else:
            latent = add("EmptySD3LatentImage", width=width, height=height, batch_size=1)
        decoded = add("VAEDecode", samples=sample(current, positive, negative_cond, latent, "simple"), vae=vae)
    elif model == "chroma":
        unet = add("UNETLoader", unet_name=CHROMA_UNET, weight_dtype="default")
        clip = add("CLIPLoader", clip_name=CHROMA_CLIP, type="chroma", device="default")
        clip = add("T5TokenizerOptions", clip=clip, min_padding=0, min_length=0)
        vae = add("VAELoader", vae_name=CHROMA_VAE)
        current = add("ModelSamplingAuraFlow", model=unet, shift=1.0)
        positive = add("CLIPTextEncode", clip=clip, text=prompt)
        negative_cond = add("CLIPTextEncode", clip=clip, text=negative or CHROMA_NEGATIVE)
        latent = add("EmptySD3LatentImage", width=width, height=height, batch_size=1)
        decoded = add("VAEDecode", samples=sample(current, positive, negative_cond, latent, "beta"), vae=vae)
    elif model == "krea":
        current = add("UNETLoader", unet_name=KREA_UNET, weight_dtype="default")
        clip = add("CLIPLoader", clip_name=KREA_CLIP, type="krea2", device="default")
        vae = add("VAELoader", vae_name=QWEN_VAE)
        for kind, key in (("realism", "realism_strength"), ("nsfw", "nsfw_strength")):
            if settings[key]:
                current = add("LoraLoaderModelOnly", model=current, lora_name=KREA_LORAS[kind], strength_model=settings[key])
        positive = add("CLIPTextEncode", clip=clip, text=prompt)
        negative_cond = add("ConditioningZeroOut", conditioning=positive)
        latent = add("EmptyLatentImage", width=width, height=height, batch_size=1)
        decoded = add("VAEDecode", samples=sample(current, positive, negative_cond, latent, "simple"), vae=vae)
    else:
        hunyuan = add("HunyuanImage3ModelLoader", model=HUNYUAN_MODEL)
        vae = add("HunyuanImage3VAELoader", vae_name=HUNYUAN_VAE)
        if names:
            vision = add("CLIPVisionLoader", clip_name=HUNYUAN_VISION)
            images = {f"images.image_{index + 1}": add("LoadImage", image=name) for index, name in enumerate(names)}
            encoded = add("HunyuanImage3ImageEncode", model=hunyuan, vae=vae, clip_vision=vision, prompt=prompt,
                          width=width, height=height, vit_strength=1.0, latent_strength=1.0,
                          reference_vit_padding=True, **images)
        else:
            encoded = add("HunyuanImage3TextEncode", model=hunyuan, prompt=prompt, width=width, height=height)
        positive = add("HunyuanImage3Guidance", conditioning=encoded, guidance_scale=2.5)
        latent = add("HunyuanImage3EmptyLatent", width=width, height=height, batch_size=1)
        decoded = add("VAEDecode", samples=sample(hunyuan, positive, [encoded[0], 1], latent, "simple"), vae=vae)
    if upscale == 2:
        # A separate, deterministic resize. It does not invent photographic detail.
        decoded = add("ImageScaleBy", image=decoded, upscale_method="lanczos", scale_by=2.0)
    add("SaveImage", images=decoded, filename_prefix=prefix)
    return graph
