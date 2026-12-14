"""Reviewed generator presets. IDs are persisted per job, never inferred later."""
import json

DEFAULT_MODEL = "qwen_lightning"
# Qwen-Image-Edit accepts three images. Without the heroine all three are the user's;
# with her, at most two, and then her face and identity sheet travel as this one
# combined picture (uploaded per job).
MAX_REFERENCES = 3
MAX_IDENTITY_REFERENCES = 2
IDENTITY_COMPOSITE = "personal/heroine_identity.png"


def max_references(identity):
    return MAX_IDENTITY_REFERENCES if identity else MAX_REFERENCES
# The pod downloads this file into ComfyUI/models/upscale_models (pod/prepare_models.py).
UPSCALE_MODEL = "4x-UltraSharp.safetensors"
UPSCALE_FACTOR = 2


def add_upscale(graph, job):
    """4x model, then Lanczos down to exactly twice the generated size. SaveImage stays node 9."""
    graph["400"] = node("UpscaleModelLoader", model_name=UPSCALE_MODEL)
    graph["401"] = node("ImageUpscaleWithModel", upscale_model=["400", 0], image=graph["9"]["inputs"]["images"])
    graph["402"] = node("ImageScale", image=["401", 0], upscale_method="lanczos",
                        width=job["width"] * UPSCALE_FACTOR, height=job["height"] * UPSCALE_FACTOR, crop="disabled")
    graph["9"]["inputs"]["images"] = ["402", 0]
    return graph
MODELS = {
    "qwen_lightning": {"name": "Qwen Lightning", "steps": 4, "reference_mode": "direct", "description": "Быстрый вариант Qwen · 4 шага. Референс передаётся в генерацию."},
    "qwen_full": {"name": "Qwen · 40 шагов", "steps": 40, "reference_mode": "direct", "description": "Qwen без Lightning · 40 шагов. Генерация заметно дольше."},
    "flux2": {"name": "FLUX.2 dev", "steps": 20, "reference_mode": "direct", "description": "20 шагов. Использует фотографии героини и ваш референс."},
    "z_image": {"name": "Z-Image Turbo", "steps": 8, "reference_mode": "description", "description": "8 шагов. Для героини используется обученная LoRA. Референс учитывается через описание Qwen."},
}


def model_id(job):
    value = job.get("image_model", DEFAULT_MODEL)
    if not isinstance(value, str) or value not in MODELS:
        raise ValueError("Неизвестная модель изображения")
    return value


def available_models(config):
    enabled = config.get("enabled_image_models", [DEFAULT_MODEL])
    return [{"id": key, **value} for key, value in MODELS.items() if key in enabled]


def reference_count(job):
    """Rows from before multi-reference support carry only reference_id."""
    value = job.get("reference_ids")
    if isinstance(value, str) and value:
        value = json.loads(value)
    if isinstance(value, list) and value:
        return len(value)
    return 1 if job.get("reference_id") else 0


def identity_images(count):
    return [IDENTITY_COMPOSITE] if count == MAX_IDENTITY_REFERENCES else ["heroine_face.jpg", "heroine_sheet.jpg"]


def identity_prefix(count):
    """Generator-facing roles of every picture when the heroine identity is on."""
    if count == MAX_IDENTITY_REFERENCES:
        return ("Use Picture 1 only as the identity reference for the same fictional adult woman; it combines her face "
                "close-up and identity sheet. Preserve her facial identity and adult appearance. "
                "Picture 2 is reference 1 and Picture 3 is reference 2. ")
    return ("Use Picture 1 and Picture 2 only as identity references for the same fictional adult woman. "
            "Preserve her facial identity and adult appearance. " +
            ("Picture 3 is the composition and styling reference. " if count else ""))


def node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def z_image_graph(job, prompt):
    g = {
        "28": node("UNETLoader", unet_name="z_image_turbo_bf16.safetensors", weight_dtype="default"),
        "30": node("CLIPLoader", clip_name="qwen_3_4b.safetensors", type="lumina2", device="default"),
        "29": node("VAELoader", vae_name="ae.safetensors"),
        "11": node("ModelSamplingAuraFlow", model=["28", 0], shift=3.0),
        "27": node("CLIPTextEncode", clip=["30", 0], text=prompt),
        "33": node("ConditioningZeroOut", conditioning=["27", 0]),
        "13": node("EmptySD3LatentImage", width=job["width"], height=job["height"], batch_size=1),
        "3": node("KSampler", model=["11", 0], seed=job["seed"], steps=8, cfg=1.0, sampler_name="res_multistep", scheduler="simple", positive=["27", 0], negative=["33", 0], latent_image=["13", 0], denoise=1.0),
        "8": node("VAEDecode", samples=["3", 0], vae=["29", 0]),
        "9": node("SaveImage", images=["8", 0], filename_prefix="personal/" + job["id"] + "/image"),
    }
    if job["identity"]:
        g["50"] = node("LoraLoaderModelOnly", model=["28", 0], lora_name="heroine_zimage.safetensors", strength_model=0.9)
        g["11"]["inputs"]["model"] = ["50", 0]
    return g


def flux_graph(job, prompt, reference_filenames):
    g = {
        "12": node("UNETLoader", unet_name="flux2_dev_fp8mixed.safetensors", weight_dtype="default"),
        "38": node("CLIPLoader", clip_name="mistral_3_small_flux2_fp8.safetensors", type="flux2", device="default"),
        "10": node("VAELoader", vae_name="flux2-vae.safetensors"),
        "6": node("CLIPTextEncode", clip=["38", 0], text=prompt),
        "26": node("FluxGuidance", conditioning=["6", 0], guidance=4.0),
        "22": node("BasicGuider", model=["12", 0], conditioning=["26", 0]),
        "16": node("KSamplerSelect", sampler_name="euler"),
        "25": node("RandomNoise", noise_seed=job["seed"]),
        "48": node("Flux2Scheduler", steps=20, width=job["width"], height=job["height"]),
        "47": node("EmptyFlux2LatentImage", width=job["width"], height=job["height"], batch_size=1),
        "13": node("SamplerCustomAdvanced", noise=["25", 0], guider=["22", 0], sampler=["16", 0], sigmas=["48", 0], latent_image=["47", 0]),
        "8": node("VAEDecode", samples=["13", 0], vae=["10", 0]),
        "9": node("SaveImage", images=["8", 0], filename_prefix="personal/" + job["id"] + "/image"),
    }
    images = identity_images(len(reference_filenames)) if job["identity"] else []
    images += reference_filenames
    conditioning = ["26", 0]
    for index, filename in enumerate(images):
        load, scale, encode, ref = (str(200 + index * 4 + i) for i in range(4))
        g[load] = node("LoadImage", image=filename)
        g[scale] = node("ImageScaleToTotalPixels", image=[load, 0], upscale_method="area", megapixels=1.0, resolution_steps=1)
        g[encode] = node("VAEEncode", pixels=[scale, 0], vae=["10", 0])
        g[ref] = node("ReferenceLatent", conditioning=conditioning, latent=[encode, 0])
        conditioning = [ref, 0]
    g["22"]["inputs"]["conditioning"] = conditioning
    return g
