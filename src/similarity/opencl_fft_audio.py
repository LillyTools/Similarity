"""OpenCL backend for independent block-FFT normalized audio correlation."""

from __future__ import annotations

from pathlib import Path
from time import perf_counter

import numpy as np

from .audio_correlation import _as_audio_vector
from .fft_correlation import fft_normalized_cross_correlation, _window_statistics
from .opencl_audio import OpenCLUnavailableError


class OpenCLFFTAudioMatcher:
    """GPU-accelerated normalized cross-correlation using 512-point FFT blocks.

    This is an independently written implementation of standard FFT
    convolution/correlation mathematics. It is not the vendor kernel or a
    complete recreation of the application's audio fingerprint pipeline.
    """

    FFT_SIZE = 512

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
        source_path = Path(__file__).with_name("kernels") / "fft_correlation.cl"
        program = cl.Program(self.context, source_path.read_text(encoding="utf-8"))
        try:
            self.program = program.build(options=["-cl-std=CL1.2"])
        except Exception as exc:  # pragma: no cover - vendor compiler
            try:
                build_log = program.get_build_info(self.device, cl.program_build_info.LOG)
            except Exception:
                build_log = ""
            raise OpenCLUnavailableError(f"FFT OpenCL kernel build failed: {exc}\n{build_log}") from exc

        max_size = min(
            int(self.device.max_work_group_size),
            int(self.device.max_work_item_sizes[0]),
            256,
        )
        self.local_size = 1 << (max_size.bit_length() - 1)
        if self.local_size < 1:
            raise OpenCLUnavailableError("OpenCL device reports an invalid work-group size")

    def cross_correlate(self, signal: np.ndarray, template: np.ndarray) -> np.ndarray:
        """Return raw sliding dot products calculated by the OpenCL FFT kernels.

        The result contains len(signal)-len(template)+1 values. It can be
        passed to native_pearson.correlate_pearson_candidates(..., dot_products=)
        to apply the recovered Pearson normalization and native [-1.0, 1.25] clamp.
        This method returns only the cross-product stage, not normalized scores.
        """
        cl = self.cl
        x = np.ascontiguousarray(_as_audio_vector(signal, "signal"), dtype=np.float32)
        y = np.ascontiguousarray(_as_audio_vector(template, "template"), dtype=np.float32)
        if y.size > x.size:
            raise ValueError("template cannot be longer than signal")
        if y.size > self.FFT_SIZE:
            raise ValueError(f"template cannot be longer than {self.FFT_SIZE} samples")

        output_count = int(x.size - y.size + 1)
        step = self.FFT_SIZE - int(y.size) + 1
        block_count = (output_count + step - 1) // step
        dots = np.empty(output_count, dtype=np.float32)

        mf = cl.mem_flags
        signal_buf = cl.Buffer(self.context, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=x)
        template_buf = cl.Buffer(self.context, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=y)
        template_real_buf = cl.Buffer(self.context, mf.READ_WRITE, self.FFT_SIZE * 4)
        template_imag_buf = cl.Buffer(self.context, mf.READ_WRITE, self.FFT_SIZE * 4)
        dots_buf = cl.Buffer(self.context, mf.WRITE_ONLY, dots.nbytes)

        self.program.prepare_reversed_template_fft(
            self.queue,
            (self.local_size,),
            (self.local_size,),
            template_buf,
            np.int32(y.size),
            template_real_buf,
            template_imag_buf,
        )
        self.program.correlate_fft_blocks(
            self.queue,
            (block_count * self.local_size,),
            (self.local_size,),
            signal_buf,
            np.int32(x.size),
            np.int32(y.size),
            template_real_buf,
            template_imag_buf,
            dots_buf,
        )
        cl.enqueue_copy(self.queue, dots, dots_buf).wait()
        return dots

    def compare(self, signal: np.ndarray, template: np.ndarray) -> np.ndarray:
        """Return one Pearson-normalized score for each valid alignment."""
        cl = self.cl
        x = np.ascontiguousarray(_as_audio_vector(signal, "signal"), dtype=np.float32)
        y = np.ascontiguousarray(_as_audio_vector(template, "template"), dtype=np.float32)
        if y.size > x.size:
            raise ValueError("template cannot be longer than signal")
        if y.size > self.FFT_SIZE:
            raise ValueError(f"template cannot be longer than {self.FFT_SIZE} samples")

        output_count = int(x.size - y.size + 1)
        step = self.FFT_SIZE - int(y.size) + 1
        block_count = (output_count + step - 1) // step
        output = np.empty(output_count, dtype=np.float32)

        sums64, variances64 = _window_statistics(x, int(y.size))
        y64 = y.astype(np.float64, copy=False)
        sum_y = float(np.sum(y64, dtype=np.float64))
        mean_y = sum_y / y.size
        variance_y = max(0.0, float(np.dot(y64, y64) - sum_y * sum_y / y.size))

        sums = np.ascontiguousarray(sums64, dtype=np.float32)
        variances = np.ascontiguousarray(variances64, dtype=np.float32)
        mf = cl.mem_flags
        signal_buf = cl.Buffer(self.context, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=x)
        template_buf = cl.Buffer(self.context, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=y)
        template_real_buf = cl.Buffer(self.context, mf.READ_WRITE, self.FFT_SIZE * 4)
        template_imag_buf = cl.Buffer(self.context, mf.READ_WRITE, self.FFT_SIZE * 4)
        dots_buf = cl.Buffer(self.context, mf.READ_WRITE, output.nbytes)
        sums_buf = cl.Buffer(self.context, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=sums)
        variances_buf = cl.Buffer(self.context, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=variances)
        scores_buf = cl.Buffer(self.context, mf.WRITE_ONLY, output.nbytes)

        self.program.prepare_reversed_template_fft(
            self.queue,
            (self.local_size,),
            (self.local_size,),
            template_buf,
            np.int32(y.size),
            template_real_buf,
            template_imag_buf,
        )
        self.program.correlate_fft_blocks(
            self.queue,
            (block_count * self.local_size,),
            (self.local_size,),
            signal_buf,
            np.int32(x.size),
            np.int32(y.size),
            template_real_buf,
            template_imag_buf,
            dots_buf,
        )
        global_normalize = ((output_count + self.local_size - 1) // self.local_size) * self.local_size
        self.program.normalize_fft_correlations(
            self.queue,
            (global_normalize,),
            (self.local_size,),
            dots_buf,
            sums_buf,
            variances_buf,
            np.float32(mean_y),
            np.float32(variance_y),
            np.int32(output_count),
            np.float32(1e-12),
            scores_buf,
        )
        cl.enqueue_copy(self.queue, output, scores_buf).wait()
        return output

    def benchmark(self, signal: np.ndarray, template: np.ndarray, *, repetitions: int = 3):
        """Compare CPU and GPU FFT routes including host/device data transfers."""
        if repetitions < 1:
            raise ValueError("repetitions must be positive")
        # Warm both routes once so first-use FFT/allocator overhead does not
        # dominate the measured steady-state runs.
        cpu_result = fft_normalized_cross_correlation(signal, template)
        gpu_result = self.compare(signal, template)

        cpu_start = perf_counter()
        for _ in range(repetitions):
            cpu_result = fft_normalized_cross_correlation(signal, template)
        cpu_ms = (perf_counter() - cpu_start) * 1000.0 / repetitions

        gpu_start = perf_counter()
        for _ in range(repetitions):
            gpu_result = self.compare(signal, template)
        gpu_ms = (perf_counter() - gpu_start) * 1000.0 / repetitions

        return {
            "device": self.device_name,
            "cpu_fft_ms": cpu_ms,
            "opencl_fft_ms": gpu_ms,
            "speedup": cpu_ms / gpu_ms if gpu_ms > 0 else 0.0,
            "max_absolute_error": float(np.max(np.abs(cpu_result - gpu_result))),
            "repetitions": repetitions,
        }

    def close(self) -> None:
        if getattr(self, "queue", None) is not None:
            self.queue.finish()
            self.queue = None

    def __enter__(self) -> "OpenCLFFTAudioMatcher":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()
