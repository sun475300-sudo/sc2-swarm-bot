#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SC2 AI Arena 업로드용 패키지 생성기

실행: python create_arena_package.py
결과: 지정한 폴더에 대회 제출용 ZIP 생성
"""

import argparse
import os
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

# 설정
PROJECT_DIR = Path(__file__).parent

# Arena에 필요한 파일/폴더
INCLUDE_FILES = [
    "run.py",
    "ladderbots.json",
    "requirements.txt",
]

BOT_DIR = "wicked_zerg_challenger"
ARENA_SOURCES = frozenset(
    (PROJECT_DIR / "arena_sources.txt").read_text(encoding="utf-8").splitlines()
)


def should_exclude(path_str: str) -> bool:
    """패키지에는 검토한 실행 모듈과 설정만 포함한다."""
    path = PurePosixPath(str(path_str).replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts:
        return True
    if path.parts and path.parts[0] in (BOT_DIR, "bot"):
        path = path.relative_to(path.parts[0])
    return path.as_posix() not in ARENA_SOURCES


def _package_inputs():
    sources = [f"{BOT_DIR}/{name}" for name in sorted(ARENA_SOURCES)]
    if any(should_exclude(name) for name in sources):
        raise ValueError("Invalid path in arena_sources.txt")
    inputs = INCLUDE_FILES + sources
    missing = []
    for name in inputs:
        path = PROJECT_DIR / name
        if not path.is_file():
            missing.append(name)
        elif path.resolve() != PROJECT_DIR.resolve() / name:
            raise ValueError(f"Unsafe Arena package path: {name}")
    if missing:
        raise FileNotFoundError("Missing Arena package inputs: " + ", ".join(missing))
    return inputs


def create_arena_zip(output_dir: Path, zip_name: str):
    """Arena 업로드용 ZIP 생성"""
    inputs = _package_inputs()
    zip_path = output_dir / zip_name
    print(f"=" * 60)
    print(f"  SC2 AI Arena 패키지 생성기")
    print(f"  프로젝트: {PROJECT_DIR}")
    print(f"  출력: {zip_path}")
    print(f"=" * 60)

    # CI/Linux 환경에서도 동작하도록 출력 디렉토리를 보장
    output_dir.mkdir(parents=True, exist_ok=True)

    file_count = len(inputs)
    total_size = 0
    with zipfile.ZipFile(
        zip_path, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False
    ) as zf:
        for name in inputs:
            path = PROJECT_DIR / name
            zf.write(path, name)
            total_size += path.stat().st_size

    # 결과 출력
    zip_size = zip_path.stat().st_size
    print(f"\n{'=' * 60}")
    print(f"  DONE! Package created!")
    print(f"  Files: {file_count}")
    print(f"  Original: {total_size / 1024 / 1024:.1f} MB")
    print(f"  ZIP: {zip_size / 1024 / 1024:.1f} MB")
    print(f"  Path: {zip_path}")
    print(f"{'=' * 60}")
    print(f"\n  SC2 AI Arena Upload:")
    print(f"  1. https://aiarena.net")
    print(f"  2. My Bots > Upload Bot")
    print(f"  3. Race: Zerg, Type: Python")
    print(f"  4. Upload: {zip_name}")

    return str(zip_path)


def _default_output_dir() -> Path:
    env_dir = os.getenv("ARENA_OUTPUT_DIR")
    if env_dir:
        return Path(env_dir)
    if os.name == "nt":
        return Path(os.path.expanduser("~")) / "Desktop"
    return PROJECT_DIR / "dist"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SC2 AI Arena 업로드용 패키지 생성")
    parser.add_argument(
        "--output-dir",
        type=str,
        default=str(_default_output_dir()),
        help="ZIP 출력 디렉토리 (기본: Windows=Desktop, 그 외=./dist)",
    )
    parser.add_argument(
        "--name",
        type=str,
        default="",
        help="ZIP 파일명 (미지정 시 타임스탬프 기반 자동 생성)",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="생성 후 폴더 자동 열기 비활성화",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.name:
        zip_name = args.name
        if not zip_name.lower().endswith(".zip"):
            zip_name += ".zip"
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M")
        zip_name = f"WickedZergBotPro_Arena_{timestamp}.zip"

    result = create_arena_zip(out_dir, zip_name)

    # CI/Linux 환경에서는 자동 열기를 생략하고, Windows 로컬 실행 시에만 연다.
    if os.name == "nt" and not args.no_open:
        os.startfile(str(Path(result).parent))
