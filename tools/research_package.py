"""Compatibility entry point for the v2.6 source-tree command.

For a standalone handoff copy econspec/research_package.py itself. Its bytes
are identical to those of tools/research_package.py in the v2.6.0 release.
"""

if __name__ == "__main__":
    import runpy
    from pathlib import Path

    runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "econspec/research_package.py"),
        run_name="__main__",
    )
else:
    from econspec.research_package import build, main, verify

    __all__ = ["build", "main", "verify"]
