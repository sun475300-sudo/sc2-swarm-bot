"""SC2 봇 개선 후 저장소 루트에서 실행하는 로컬 검증."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def run(*command):
    print("+", *command, flush=True)
    subprocess.run(command, check=True)


def verify_archive(archive: Path) -> None:
    sources = Path("arena_sources.txt").read_text(encoding="utf-8").splitlines()
    expected = {"run.py", "requirements.txt", "ladderbots.json"}
    expected.update(f"wicked_zerg_challenger/{source}" for source in sources)
    with ZipFile(archive) as package:
        names = package.namelist()
        if len(names) != len(set(names)) or set(names) != expected:
            raise ValueError("대회 ZIP 파일 목록이 중복되거나 허용 목록과 다릅니다.")
        for name in names:
            if package.read(name) != Path(name).read_bytes():
                raise ValueError(f"원본과 다른 ZIP 파일 {name}")
    print(f"대회 ZIP {len(expected)}개 파일 검증 완료")


def main() -> None:
    if not Path("arena_sources.txt").is_file():
        raise SystemExit("sc2-swarm-bot 저장소 루트에서 실행하세요.")
    run("pnpm", "test")
    run(sys.executable, "-m", "pip", "check")
    run(sys.executable, "-m", "flake8", ".", "--select=E9,F63,F7,F82")
    run(sys.executable, "scripts/check_no_empty_logger_calls.py")
    run("git", "diff", "--check")
    run("git", "diff", "--cached", "--check")
    with TemporaryDirectory() as output:
        archive = Path(output) / "WickedZergBotPro_Arena.zip"
        run(
            sys.executable,
            "create_arena_package.py",
            "--output-dir",
            output,
            "--name",
            archive.name,
            "--no-open",
        )
        verify_archive(archive)


if __name__ == "__main__":
    main()
