"""Command-line access to the standalone study builder and portable ZIP packer."""

import csv
import hashlib
from decimal import InvalidOperation
from pathlib import Path
from zipfile import BadZipFile

from .model import SpecError


def register(commands):
    cmd = commands.add_parser("study", help="Build, reproduce or package a multi-scenario study.")
    modes = cmd.add_subparsers(dest="operation", required=True)
    make = modes.add_parser("build", help="Compile a reviewed study and save its evidence.")
    make.add_argument("study", type=Path)
    make.add_argument("--output", type=Path, required=True)
    check = modes.add_parser("verify", help="Recompute each scenario and check all files.")
    check.add_argument("directory", type=Path)
    check.add_argument("--manifest-sha256", help="Expected SHA-256 from the producer.")
    pack = modes.add_parser("pack", help="Bundle the study, current verifier and a pinned wheel.")
    pack.add_argument("directory", type=Path)
    pack.add_argument("--manifest-sha256", required=True)
    pack.add_argument("--wheel", type=Path, required=True)
    pack.add_argument("--wheel-sha256", required=True)
    pack.add_argument("--output", type=Path, required=True)


def run(args):
    from . import portable_study, research_package

    try:
        if args.operation == "build":
            return research_package.build(args.study, args.output)
        if args.operation == "verify":
            return research_package.verify(args.directory, manifest_sha256=args.manifest_sha256)
        # Verify against our own trusted installation. Never import a module
        # from the producer's directory or execute the supplied wheel.
        research_package.verify(args.directory, manifest_sha256=args.manifest_sha256)
        runner = Path(research_package.__file__)
        return portable_study.build(
            args.directory,
            args.wheel,
            runner,
            args.output,
            wheel_sha256=args.wheel_sha256,
            manifest_sha256=args.manifest_sha256,
            runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
        )
    except SpecError:
        raise
    except (
        ValueError,
        TypeError,
        RecursionError,
        InvalidOperation,
        BadZipFile,
        csv.Error,
        NotImplementedError,
    ) as exc:
        raise SpecError("invalid_study", "study", str(exc)) from None
