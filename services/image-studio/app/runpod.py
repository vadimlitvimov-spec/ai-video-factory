"""RunPod REST v2 client. Only the controller may call resource mutations.

The controller must hold its durable lifecycle lock through create_pod. RunPod
does not document an atomic price ceiling or an idempotency key on Pod creation.
We check the current quote, create once, verify billed cost, and reconcile an
uncertain POST by its unique deployment name instead of blindly posting again.
Raw upstream response bodies, API keys, and Pod environment are never logged.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import re
from typing import Any
from urllib.parse import quote as urlquote

import httpx

API = "https://api.runpod.io/v2"
USABLE_STOCK = {"LOW", "MEDIUM", "HIGH"}
CONTAINER_GB_MONTH = Decimal("0.10")
MONTH_HOURS = Decimal("720")  # Conservative 30-day storage conversion.
VOLUME_GB = 150  # Расширен 19.10.2026 под Qwen-Image-Edit, Chroma и HunyuanImage 3.0 (~105 GB моделей).


class RunPodError(RuntimeError):
    def __init__(self, code: str, public_message: str, *, retryable: bool = False,
                 ambiguous: bool = False, pod_id: str | None = None):
        super().__init__(public_message)
        self.code = code
        self.public_message = public_message
        self.retryable = retryable
        self.ambiguous = ambiguous
        self.pod_id = pod_id


@dataclass(frozen=True)
class Quote:
    gpu_id: str
    region: str
    hourly_usd: Decimal
    availability: str
    memory_gb: int
    cuda_versions: tuple[str, ...]


@dataclass(frozen=True)
class PodConfig:
    name: str
    volume_id: str
    region: str
    gpu_id: str
    image: str
    max_hourly_usd: Decimal  # GPU ceiling, storage is charged separately.
    env: dict[str, str] = field(default_factory=dict, repr=False)
    start_cmd: tuple[str, ...] = ()
    entrypoint: tuple[str, ...] = ()
    ports: tuple[str, ...] = ("8188/http",)  # Authenticated gateway, never ComfyUI.
    container_disk_gb: int = 20
    min_cuda: str = "12.8"
    min_ram_gb: int = 64  # HunyuanImage 3.0 W4A8 streams ~45 GB of weights from RAM.
    min_vcpu: int = 4

    @property
    def total_hourly_ceiling(self) -> Decimal:
        # The API's Pod.cost is the whole Pod rate; include its ephemeral disk.
        return _money(self.max_hourly_usd) + (
            Decimal(self.container_disk_gb) * CONTAINER_GB_MONTH / MONTH_HOURS
        )


def _money(value: Any) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise RunPodError("invalid_price", "RunPod не сообщил корректную стоимость; запуск отменён.") from None
    if not result.is_finite() or result < 0:
        raise RunPodError("invalid_price", "RunPod не сообщил корректную стоимость; запуск отменён.")
    return result


def _segment(value: str) -> str:
    return urlquote(value, safe="")


class RunPodClient:
    def __init__(self, api_key: str, client: httpx.AsyncClient | None = None):
        if not api_key or not api_key.strip():
            raise RunPodError("not_configured", "Ключ RunPod ещё не настроен на сервере.")
        self._key = api_key.strip()
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(35, connect=10), follow_redirects=False,
        )
        self._owns_client = client is None

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _request(self, method: str, path: str, *, allow_missing: bool = False,
                       payload: dict | None = None, params: dict | None = None) -> dict | None:
        """Retry reads/deletes only. Never repeat a potentially accepted POST."""
        attempts = 3 if method in {"GET", "DELETE"} else 1
        for attempt in range(attempts):
            try:
                response = await self._client.request(
                    method, API + path, headers={"Authorization": f"Bearer {self._key}"},
                    json=payload, params=params,
                )
            except httpx.TransportError:
                if attempt + 1 < attempts:
                    await asyncio.sleep(0.5 * (2 ** attempt))
                    continue
                raise RunPodError(
                    "provider_unreachable", "RunPod временно недоступен. Состояние ресурса будет проверено повторно.",
                    retryable=method != "POST", ambiguous=method == "POST",
                ) from None
            status = response.status_code
            if status == 404 and allow_missing:
                return None
            if status == 204:
                return {}
            if 200 <= status < 300:
                try:
                    body = response.json()
                except ValueError:
                    raise RunPodError("invalid_response", "RunPod вернул некорректный ответ.",
                                      ambiguous=method == "POST") from None
                if not isinstance(body, dict):
                    raise RunPodError("invalid_response", "RunPod вернул некорректный ответ.",
                                      ambiguous=method == "POST")
                return body
            if status == 429 or status >= 500:
                if attempt + 1 < attempts:
                    try:
                        delay = min(10.0, max(0.5, float(response.headers.get("Retry-After", 2 ** attempt))))
                    except ValueError:
                        delay = 2 ** attempt
                    await asyncio.sleep(delay)
                    continue
            errors = {
                400: ("placement_rejected", "Выбранная GPU недоступна в выбранном регионе или конфигурация отклонена."),
                401: ("unauthorized", "RunPod отклонил серверный ключ доступа."),
                402: ("insufficient_balance", "На балансе RunPod недостаточно средств для запуска GPU."),
                403: ("forbidden", "RunPod не разрешил доступ к выбранному ресурсу."),
                404: ("not_found", "Ресурс RunPod не найден."),
                409: ("conflict", "Состояние ресурса RunPod изменилось. Повторяем проверку."),
                422: ("invalid_config", "RunPod отклонил конфигурацию запуска."),
                429: ("rate_limited", "Слишком много обращений к RunPod. Повторите позже."),
            }
            code, message = errors.get(status, ("provider_error", "RunPod не выполнил запрос. Состояние ресурса проверяется."))
            raise RunPodError(code, message, retryable=status in {409, 429} or status >= 500,
                              ambiguous=method == "POST" and (status >= 500 or status == 408))
        raise AssertionError("unreachable")

    async def _list(self, path: str, key: str) -> list[dict]:
        values: list[dict] = []
        seen: set[str] = set()
        params: dict[str, Any] = {"limit": 100}
        for _ in range(100):
            body = await self._request("GET", path, params=params)
            page = (body or {}).get(key)
            if not isinstance(page, list) or any(not isinstance(row, dict) for row in page):
                raise RunPodError("invalid_response", "RunPod вернул некорректный список ресурсов.")
            values.extend(page)
            pagination = (body or {}).get("pagination", {})
            if not pagination.get("hasNextPage"):
                return values
            cursor = pagination.get("nextCursor")
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                break
            seen.add(cursor)
            params["cursor"] = cursor
        raise RunPodError("invalid_pagination", "Не удалось полностью проверить ресурсы RunPod; запуск отменён.")

    async def list_pods(self) -> list[dict]:
        return await self._list("/pods", "pods")

    async def get_pod(self, pod_id: str) -> dict | None:
        return await self._request("GET", f"/pods/{_segment(pod_id)}", allow_missing=True)

    async def list_volumes(self) -> list[dict]:
        return await self._list("/network-volumes", "networkVolumes")

    async def get_volume(self, volume_id: str) -> dict | None:
        return await self._request("GET", f"/network-volumes/{_segment(volume_id)}", allow_missing=True)

    async def quote(self, gpu_id: str, region: str, min_cuda: str = "12.8") -> Quote:
        body = await self._request("GET", f"/catalog/gpus/{_segment(gpu_id)}", params={
            "include": "AVAILABILITY", "product": "POD", "cloud": "SECURE",
            "count": 1, "minCudaVersion": min_cuda,
        })
        if not body or body.get("id") != gpu_id or not body.get("secure"):
            raise RunPodError("gpu_unavailable", "Выбранная GPU недоступна в Secure Cloud.")
        region_stock = next((dc for dc in body.get("dataCenters", []) if dc.get("id") == region), {})
        cuda = tuple(item["version"] for item in body.get("cudaVersions", [])
                     if item.get("available") and isinstance(item.get("version"), str))
        return Quote(gpu_id, region, _money(body.get("price", {}).get("secure")),
                     str(region_stock.get("availability", "NONE")).upper(),
                     int(body.get("memory", 0)), cuda)

    async def find_deployment(self, config: PodConfig) -> dict | None:
        """Find exactly this attempt; never adopt or delete unrelated Pods."""
        matches = [pod for pod in await self.list_pods() if pod.get("name") == config.name]
        if len(matches) > 1:
            raise RunPodError("duplicate_deployment", "Обнаружены дубли ресурса генерации; автоматический запуск приостановлен.", ambiguous=True)
        if not matches:
            return None
        pod = matches[0]
        mounts = pod.get("mounts", {}).get("network", [])
        if (pod.get("image") != config.image or pod.get("gpu", {}).get("id") != config.gpu_id
                or pod.get("gpu", {}).get("count") != 1
                or not any(m.get("volumeId") == config.volume_id for m in mounts)):
            raise RunPodError("deployment_collision", "Имя запуска занято другой конфигурацией; запуск отменён.", ambiguous=True)
        return pod

    async def reconcile_pod(self, config: PodConfig) -> dict | None:
        """Recover an uncertain launch without ever issuing another create."""
        existing = await self.find_deployment(config)
        return await self._verify_created(config, existing) if existing else None

    async def verify_pod(self, config: PodConfig, pod: dict) -> dict:
        """Validate a recorded Pod on resume, including its current billed rate."""
        return await self._verify_created(config, pod)

    async def _verify_created(self, config: PodConfig, pod: dict) -> dict:
        pod_id = pod.get("id")
        if not isinstance(pod_id, str) or not pod_id:
            raise RunPodError("unknown_creation", "RunPod не сообщил идентификатор запуска; требуется сверка ресурсов.", ambiguous=True)
        # Re-fetch a thin create/list result before checking the assigned rate.
        if "cost" not in pod:
            try:
                pod = await self.get_pod(pod_id) or {}
            except RunPodError:
                raise RunPodError("creation_unverified", "Ресурс запущен, но его параметры пока не подтверждены. Генерация приостановлена.",
                                  ambiguous=True, pod_id=pod_id) from None
        violation: RunPodError | None = None
        try:
            if _money(pod.get("cost")) > config.total_hourly_ceiling + Decimal("0.00001"):
                violation = RunPodError("price_exceeded", "RunPod назначил цену выше лимита; GPU отключена.", pod_id=pod_id)
        except RunPodError as exc:
            violation = exc
        gpu = pod.get("gpu", {})
        mounts = pod.get("mounts", {}).get("network", [])
        if (gpu.get("id") != config.gpu_id or gpu.get("count") != 1
                or pod.get("cloud") != "SECURE"
                or pod.get("dataCenterId") not in {None, config.region}
                or pod.get("image") != config.image
                or not any(m.get("volumeId") == config.volume_id and m.get("path") == "/workspace" for m in mounts)):
            violation = RunPodError("configuration_mismatch", "RunPod назначил несогласованную конфигурацию; GPU отключена.", pod_id=pod_id)
        if violation:
            try:
                await self.delete_pod(pod_id)
            except RunPodError:
                raise RunPodError("cleanup_required", "Не удалось подтвердить отключение GPU после ошибки запуска. Требуется повторное освобождение ресурса.",
                                  retryable=True, ambiguous=True, pod_id=pod_id) from None
            raise violation
        return pod

    async def create_pod(self, config: PodConfig) -> dict:
        """Caller must persist config.name BEFORE calling and retain it on ambiguity."""
        if (not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", config.name)
                or config.container_disk_gb < 1 or config.container_disk_gb > 100
                or not re.fullmatch(r"\d+\.\d+", config.min_cuda)
                or _money(config.max_hourly_usd) <= 0):
            raise RunPodError("invalid_config", "Некорректная конфигурация запуска GPU.")
        existing = await self.find_deployment(config)
        if existing:
            return await self._verify_created(config, existing)
        volume = await self.get_volume(config.volume_id)
        if (not volume or volume.get("dataCenter") != config.region
                or int(volume.get("size", 0)) != VOLUME_GB or volume.get("type") != "STANDARD"):
            raise RunPodError("invalid_volume", f"Для запуска нужен согласованный постоянный диск {VOLUME_GB} GB в выбранном регионе.")
        current = await self.quote(config.gpu_id, config.region, config.min_cuda)
        if current.hourly_usd > _money(config.max_hourly_usd):
            raise RunPodError("price_exceeded", "Текущая цена GPU превышает согласованный лимит. Запуск отменён.")
        if current.availability not in USABLE_STOCK or not current.cuda_versions:
            raise RunPodError("gpu_unavailable", "Подходящая GPU сейчас недоступна в регионе постоянного диска. Попробуйте позже.")
        payload: dict[str, Any] = {
            "name": config.name, "image": config.image, "cloud": "SECURE",
            "gpu": {"id": config.gpu_id, "count": 1, "minCudaVersion": config.min_cuda,
                    "minRamPerGpu": config.min_ram_gb, "minVcpuCountPerGpu": config.min_vcpu},
            "dataCenterIds": [config.region], "disk": config.container_disk_gb,
            "mounts": {"network": [{"volumeId": config.volume_id, "path": "/workspace"}]},
            "env": dict(config.env), "ports": list(config.ports),
        }
        if config.start_cmd:
            payload["cmd"] = list(config.start_cmd)
        if config.entrypoint:
            payload["entrypoint"] = list(config.entrypoint)
        try:
            pod = await self._request("POST", "/pods", payload=payload)
        except RunPodError as exc:
            if not exc.ambiguous:
                raise
            # RunPod names are not unique. Do not create again if the response
            # vanished; the durable controller retains this name for recovery.
            for delay in (0, 1, 3):
                if delay:
                    await asyncio.sleep(delay)
                try:
                    existing = await self.find_deployment(config)
                except RunPodError:
                    continue
                if existing:
                    return await self._verify_created(config, existing)
            raise RunPodError("creation_uncertain", "Ответ запуска GPU потерян. Проверяем существующий запуск; повторный ресурс не создаётся.",
                              ambiguous=True) from None
        return await self._verify_created(config, pod or {})

    async def delete_pod(self, pod_id: str, *, wait_seconds: float = 45) -> None:
        """Terminate compute, retain network volume, then confirm absence.

        A failed confirmation is never presented as GPU off. Retrying this
        method is safe: a missing Pod is already the desired state.
        """
        path = f"/pods/{_segment(pod_id)}"
        await self._request("DELETE", path, allow_missing=True)
        deadline = asyncio.get_running_loop().time() + wait_seconds
        while True:
            pod = await self.get_pod(pod_id)
            if pod is None or pod.get("status") == "TERMINATED":
                return
            if asyncio.get_running_loop().time() >= deadline:
                raise RunPodError("shutdown_unconfirmed", "RunPod пока не подтвердил освобождение GPU. Повторная проверка продолжается.",
                                  retryable=True, pod_id=pod_id)
            await asyncio.sleep(min(2, max(0, deadline - asyncio.get_running_loop().time())))
