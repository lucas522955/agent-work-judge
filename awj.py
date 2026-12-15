#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""awj.py — 仓库根便捷入口，等价于 python scripts/cli.py。

用法（在仓库根执行）：
  python awj.py prepare --case cases/clean-01 --out runs/clean-01
  python awj.py judge   --case cases/clean-01 --out runs/clean-01 --claims runs/clean-01/claims.json
  python awj.py verify  --case cases/clean-01 --judgement runs/clean-01/judgement.json

实际逻辑全部在 scripts/cli.py，本文件仅把 scripts/ 加入模块搜索路径后转发。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))
import cli  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(cli.main())