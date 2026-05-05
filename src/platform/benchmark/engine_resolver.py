from __future__ import annotations

from src.platform.benchmark.engines.base import BenchmarkAnalysisEngine
from src.utils.settings import settings


GEMINI_DIRECT_ENGINE = "gemini_direct"
LEGACY_QUANT_ENGINE = "legacy_quant"
SUPPORTED_BENCHMARK_ANALYSIS_ENGINES = {GEMINI_DIRECT_ENGINE, LEGACY_QUANT_ENGINE}


def configured_benchmark_analysis_engine_name() -> str:
    name = str(settings.benchmark_analysis_engine or LEGACY_QUANT_ENGINE).strip().lower()
    if name not in SUPPORTED_BENCHMARK_ANALYSIS_ENGINES:
        raise ValueError(
            f"Unsupported BENCHMARK_ANALYSIS_ENGINE={settings.benchmark_analysis_engine!r}; "
            f"expected one of {sorted(SUPPORTED_BENCHMARK_ANALYSIS_ENGINES)}"
        )
    return name


def resolve_benchmark_analysis_engine() -> BenchmarkAnalysisEngine | None:
    name = configured_benchmark_analysis_engine_name()
    if name == LEGACY_QUANT_ENGINE:
        return None
    if name == GEMINI_DIRECT_ENGINE:
        from src.platform.benchmark.engines.gemini_direct_engine import GeminiDirectBenchmarkAnalysisEngine

        return GeminiDirectBenchmarkAnalysisEngine()
    raise AssertionError(f"unreachable benchmark analysis engine: {name}")

