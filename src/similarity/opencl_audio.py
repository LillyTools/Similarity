"""Optional PyOpenCL backend for normalized cross-correlation."""

from __future__ import annotations

from pathlib import Path
from time import perf_counter

import numpy as np

from .audio_correlation import _as_audio_vector, normalized_cross_correlation


class OpenCLUnavailableError(RuntimeError):
    """Raised when PyOpenCL or a usable OpenCL device is unavailable."""


class OpenCLAudioMatcher:
    """Compute sliding Pearson correlation with an OpenCL GPU/accelerator.

    This independent baseline parallelizes candidate offsets directly. It does
    not reproduce the reference executable's proprietary FFT kernel.
    """

    def __init__(self, *, prefer_gpu: bool = True, allow_cpu_device: bool = False):
        try:
            import pyopencl as cl
        except Exception as exc:  # pragma: no cover - host dependency
            raise OpenCLUnavailableError("Install GPU support with: pip install '.[opencl]'") from exc

        self.cl = cl
        try:
            platforms = cl.get_platforms()
        except Exception as exc:  # pragma: no cover - host OpenCL runtime
            raise OpenCLUnavailableError(f"OpenCL platform discovery failed: {exc}") from exc

        gpu_devices, cpu_devices = [], []
        for platform in platforms:
            try:
                devices = platform.get_devices()
            except Exception:
                continue
            for device in devices:
                if device.type & cl.device_type.GPU:
                    gpu_devices.append(device)
                elif device.type & cl.device_type.CPU:
                    cpu_devices.append(device)

        candidates = (gpu_devices + cpu_devices) if prefer_gpu else (cpu_devices + gpu_devices)
        if not allow_cpu_device:
            candidates = gpu_devices
        if not candidates:
            raise OpenCLUnavailableError("No compatible OpenCL device found")

        self.device = candidates[0]
        self.device_name = str(self.device.name).strip()
        self.context = cl.Context([self.device])
        self.queue = cl.CommandQueue(self.context, self.device)

        source_file = Path(__file__).with_name("kernels") / "audio_correlation.cl"
        source = source_file.read_text(encoding="utf-8")
        program = cl.Program(self.context, source)
        try:
            self.program = program.build()
        except Exception as exc:  # pragma: no cover - vendor compiler
            try:
                log = program.get_build_info(self.device, cl.program_build_info.LOG)
            except Exception:
                log = ""
            raise OpenCLUnavailableError(f"OpenCL kernel build failed: {exc}\n{log}") from exc

        max_size = min(int(self.device.max_work_group_size), int(self.device.max_work_item_sizes[0]), 256)
        self.local_size = 1 << (max_size.bit_length() - 1)
        if self.local_size < 1:
            raise OpenCLUnavailableError("OpenCL device reports an invalid work-group size")

    def compare(self, signal: np.ndarray, template: np.ndarray) -> np.ndarray:
        """Return one normalized correlation score per valid offset."""
        cl = self.cl
        x = np.ascontiguousarray(_as_audio_vector(signal, "signal"), dtype=np.float32)
        y = np.ascontiguousarray(_as_audio_vector(template, "template"), dtype=np.float32)
        if y.size > x.size:
            raise ValueError("template cannot be longer than signal")

        count = x.size - y.size + 1
        output = np.empty(count, dtype=np.float32)
        y64 = y.astype(np.float64)
        mean_y = float(np.mean(y64))
        variance_y = max(0.0, float(np.dot(y64, y64) - mean_y * mean_y * y.size))

        mf = cl.mem_flags
        x_buf = cl.Buffer(self.context, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=x)
        y_buf = cl.Buffer(self.context, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=y)
        out_buf = cl.Buffer(self.context, mf.WRITE_ONLY, output.nbytes)
        self.program.normalized_xcorr(
            self.queue,
            (count * self.local_size,),
            (self.local_size,),
            x_buf,
            y_buf,
            out_buf,
            np.int32(x.size),
            np.int32(y.size),
            np.float32(mean_y),
            np.float32(variance_y),
            np.float32(1e-12),
            cl.LocalMemory(self.local_size * 4),
            cl.LocalMemory(self.local_size * 4),
            cl.LocalMemory(self.local_size * 4),
        )
        cl.enqueue_copy(self.queue, output, out_buf).wait()
        return output

    def benchmark(self, signal: np.ndarray, template: np.ndarray, *, repetitions: int = 3):
        """Measure end-to-end CPU/GPU time and numerical agreement."""
        if repetitions < 1:
            raise ValueError("repetitions must be positive")
        cpu_start = perf_counter()
        for _ in range(repetitions):
            cpu_result = normalized_cross_correlation(signal, template)
        cpu_ms = (perf_counter() - cpu_start) * 1000.0 / repetitions

        gpu_start = perf_counter()
        for _ in range(repetitions):
            gpu_result = self.compare(signal, template)
        gpu_ms = (perf_counter() - gpu_start) * 1000.0 / repetitions

        return {
            "device": self.device_name,
            "cpu_ms": cpu_ms,
            "opencl_ms": gpu_ms,
            "speedup": cpu_ms / gpu_ms if gpu_ms > 0 else 0.0,
            "max_absolute_error": float(np.max(np.abs(cpu_result - gpu_result))),
            "repetitions": repetitions,
        }

    def close(self) -> None:
        if getattr(self, "queue", None) is not None:
            self.queue.finish()
            self.queue = None

    def __enter__(self) -> "OpenCLAudioMatcher":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()
