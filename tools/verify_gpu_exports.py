"""Проверка подсказок драйверу в главном модуле игрового процесса."""

import sys
from struct import unpack_from

from direct.dist.pefile import PEFile


def verify(path):
    executable = PEFile()
    executable.open(path, "r")
    try:
        for symbol in ("NvOptimusEnablement", "AmdPowerXpressRequestHighPerformance"):
            address = executable.get_export_address(symbol)
            if not address or unpack_from("<I", executable.vmem, address)[0] != 1:
                raise ValueError(f"{path}: missing or disabled {symbol}")
            print(f"{symbol}=1")
    finally:
        executable.close()


if __name__ == "__main__":
    verify(sys.argv[1])
