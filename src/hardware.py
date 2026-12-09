"""Локальная диагностика компьютера и активного контекста Panda3D."""

import ctypes
import os
import platform
import re
import sys
from ctypes import wintypes
from dataclasses import dataclass
from functools import lru_cache

from panda3d.core import Thread


@dataclass(frozen=True)
class Adapter:
    name: str
    dedicated_bytes: int


@dataclass(frozen=True)
class Hardware:
    processor: str
    physical_cores: int | None
    logical_processors: int | None
    available_processors: int | None
    memory_bytes: int | None
    adapters: tuple[Adapter, ...]


@dataclass(frozen=True)
class Graphics:
    renderer: str
    vendor: str
    api: str
    version: str
    features: tuple[str, ...]
    dedicated_bytes: int | None


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.DWORD),
        ("load", wintypes.DWORD),
        ("total", ctypes.c_uint64),
        ("available", ctypes.c_uint64),
        ("page_total", ctypes.c_uint64),
        ("page_available", ctypes.c_uint64),
        ("virtual_total", ctypes.c_uint64),
        ("virtual_available", ctypes.c_uint64),
        ("extended_available", ctypes.c_uint64),
    ]


class _AdapterDescription(ctypes.Structure):
    _fields_ = [
        ("name", wintypes.WCHAR * 128),
        ("vendor", wintypes.UINT),
        ("device", wintypes.UINT),
        ("subsystem", wintypes.UINT),
        ("revision", wintypes.UINT),
        ("dedicated", ctypes.c_size_t),
        ("system", ctypes.c_size_t),
        ("shared", ctypes.c_size_t),
        ("luid", wintypes.DWORD * 2),
        ("flags", wintypes.UINT),
    ]


def _processor_name():
    if sys.platform == "win32":
        import winreg

        try:
            path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    return platform.processor() or platform.machine() or "—"


def _physical_cores(kernel):
    size = wintypes.DWORD()
    query = kernel.GetLogicalProcessorInformationEx
    query(0, None, ctypes.byref(size))  # RelationProcessorCore
    if not size.value:
        return None
    buffer = ctypes.create_string_buffer(size.value)
    if not query(0, buffer, ctypes.byref(size)):
        return None
    offset = count = 0
    while offset + 8 <= size.value:
        relationship, length = (wintypes.DWORD * 2).from_buffer(buffer, offset)
        if length < 8 or offset + length > size.value:
            return None
        count += relationship == 0
        offset += length
    return count or None


def _available_processors(kernel, logical):
    # Маска GetProcessAffinityMask описывает одну группу процессоров.
    if logical is None or logical > ctypes.sizeof(ctypes.c_size_t) * 8:
        process_count = getattr(os, "process_cpu_count", os.cpu_count)
        return process_count()
    process_mask = ctypes.c_size_t()
    system_mask = ctypes.c_size_t()
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    if kernel.GetProcessAffinityMask(
        wintypes.HANDLE(kernel.GetCurrentProcess()), ctypes.byref(process_mask),
        ctypes.byref(system_mask),
    ):
        return process_mask.value.bit_count() or logical
    return logical


def _com_method(interface, slot, result, *arguments):
    table = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))
    return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *arguments)(table[0][slot])


def _adapters():
    try:
        create = ctypes.WinDLL("dxgi").CreateDXGIFactory1
    except (OSError, AttributeError):
        return ()
    # IID_IDXGIFactory1, записанный в порядке байтов GUID Windows.
    iid = bytes.fromhex("78 ae 0a 77 6f f2 ba 4d a8 29 25 3c 83 d1 b3 87")
    factory = ctypes.c_void_p()
    if create(ctypes.c_char_p(iid), ctypes.byref(factory)) < 0:
        return ()
    devices = []
    try:
        enumerate_adapter = _com_method(
            factory, 12, ctypes.c_long, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
        )
        for index in range(64):
            adapter = ctypes.c_void_p()
            if enumerate_adapter(factory, index, ctypes.byref(adapter)) < 0:
                break
            try:
                describe = _com_method(
                    adapter, 10, ctypes.c_long, ctypes.POINTER(_AdapterDescription),
                )
                description = _AdapterDescription()
                if describe(adapter, ctypes.byref(description)) >= 0:
                    if not description.flags & 2:  # DXGI_ADAPTER_FLAG_SOFTWARE
                        devices.append(Adapter(description.name, description.dedicated))
            finally:
                _com_method(adapter, 2, wintypes.ULONG)(adapter)
    finally:
        _com_method(factory, 2, wintypes.ULONG)(factory)
    return tuple(devices)


@lru_cache(maxsize=1)
def inspect_system():
    logical = os.cpu_count()
    if sys.platform != "win32":
        available = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else logical
        return Hardware(_processor_name(), None, logical, available, None, ())
    kernel = ctypes.WinDLL("kernel32")
    memory = _MemoryStatus(length=ctypes.sizeof(_MemoryStatus))
    total = memory.total if kernel.GlobalMemoryStatusEx(ctypes.byref(memory)) else None
    return Hardware(
        _processor_name(), _physical_cores(kernel), logical,
        _available_processors(kernel, logical), total, _adapters(),
    )


def inspect_graphics(gsg, adapters):
    if gsg is None:
        return Graphics("", "", "", "", (), None)
    renderer = gsg.get_driver_renderer()
    def normalize(name):
        return re.sub(r"[^a-z0-9]", "", name.lower())

    active = normalize(renderer.split("/")[0])
    matches = [
        adapter for adapter in adapters
        if active and (normalize(adapter.name) in active or active in normalize(adapter.name))
    ]
    features = tuple(name for name, supported in (
        ("GLSL", gsg.get_supports_glsl()),
        ("depth textures", gsg.get_supports_depth_texture()),
        ("MSAA", gsg.get_supports_multisample()),
        ("timer queries", gsg.get_supports_timer_query()),
        ("instancing", gsg.get_supports_geometry_instancing()),
    ) if supported)
    api = "OpenGL" if gsg.get_supports_glsl() or "gl" in gsg.get_type().get_name().lower() else ""
    return Graphics(
        renderer, gsg.get_driver_vendor(), api, gsg.get_driver_version(), features,
        matches[0].dedicated_bytes or None if len(matches) == 1 else None,
    )


def select_pipeline(requested=None, *, safe=False):
    # На проверенных WGL-конфигурациях оставляем нулевую задержку конвейера.
    if safe or not requested or not Thread.is_true_threads():
        return ""
    return requested
