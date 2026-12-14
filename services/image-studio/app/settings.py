"""Only this service's server-side configuration. Never expose secrets in API responses."""
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Settings:
    data: Path = Path(os.getenv('IMAGES_DATA', '/var/lib/video-factory-images'))
    api_key: str = os.getenv('RUNPOD_API_KEY', '')
    gateway_token: str = os.getenv('COMFY_GATEWAY_TOKEN', '')
    volume_id: str = os.getenv('RUNPOD_VOLUME_ID', '')
    region: str = os.getenv('RUNPOD_REGION', 'EU-RO-1')
    gpu_id: str = os.getenv('RUNPOD_GPU_ID', 'NVIDIA GeForce RTX 5090')
    image: str = os.getenv('RUNPOD_IMAGE', '')
    hourly_limit: float = float(os.getenv('GPU_HOURLY_LIMIT', '1.19'))
    compute_budget: float = float(os.getenv('GPU_COMPUTE_BUDGET', '8'))
    enabled: bool = os.getenv('GPU_SPENDING_ENABLED', 'false').lower() == 'true'
    max_runtime: int = int(os.getenv('GPU_MAX_RUNTIME', '7200'))
    startup_timeout: int = int(os.getenv('GPU_STARTUP_TIMEOUT', '1800'))
    job_timeout: int = int(os.getenv('GPU_JOB_TIMEOUT', '900'))
    storage_limit: int = 18 * 1024**3
    owner: str = 'factory-owner'

    @property
    def configured(self):
        return bool(self.enabled and self.api_key and self.gateway_token and self.volume_id and self.image)


ASPECTS = {'1:1': [1024, 1024], '4:3': [1152, 864], '3:4': [864, 1152],
           '16:9': [1280, 720], '9:16': [720, 1280]}
TERMINAL = ('completed', 'failed', 'cancelled')
