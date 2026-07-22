"""Compatibility metadata for the macOS system Python's older setuptools."""

from setuptools import find_packages, setup


setup(
    name="agent-trade-emotion",
    version="0.1.0",
    description="Point-in-time, paper-only research runtime for the BTCUSDT absorption system",
    packages=find_packages(include=("trade_system", "trade_system.*")),
    python_requires=">=3.9",
    extras_require={"market": ["websockets>=12,<16"]},
    entry_points={"console_scripts": ["trade-system=trade_system.cli:main"]},
)
