"""Make files with the scripts, in a folder of their own instead of in output/."""

import os
import shutil
import signal
import subprocess
import sys
import time

import paths
import pytest
import saving


def run(folder, script, *args):
    return [sys.executable, folder / "scripts" / script, *args]


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    """A copy of the scripts that started without finished files, and made the pages."""
    folder = tmp_path_factory.mktemp("project")
    scripts = folder / "scripts"
    scripts.mkdir()
    for file in paths.SCRIPTS_DIR.glob("*.py"):
        shutil.copy(file, scripts)
    shutil.copytree(paths.DATA_DIR, scripts / "data")
    for original in (paths.SOURCES_DIR, paths.CHECKS_DIR):
        (scripts / original.name).symlink_to(original)
    subprocess.run(run(folder, "render.py", "pages"), check=True)
    return folder


def find_other_files(folder):
    """Return the files that aren't the same as the finished ones."""
    return [
        file.relative_to(folder).as_posix()
        for file in sorted((folder / "output").rglob("*"))
        if file.is_file()
        and file.suffix != ".tmp"
        and file.read_bytes()
        != (paths.ROOT_DIR / file.relative_to(folder)).read_bytes()
    ]


def test_pages_from_nothing(project):
    output = project / "output"
    assert len(list(output.glob("*/page.svg"))) == 604
    # complete, although the other formats aren't made yet
    assert (output / "surah.json").is_file()
    assert find_other_files(project) == []


def test_lines(project):
    subprocess.run(run(project, "render.py", "lines"), check=True)
    lines = (project / "output").glob("*/[0-9]*.svg")
    assert len(list(lines)) == 2 * 7 + 602 * 15
    assert find_other_files(project) == []
    subprocess.run(run(project, "verify_lines.py"), check=True)


def test_stopped_build_leaves_whole_files(project):
    pages = sorted((project / "output").glob("*/page.svg"))
    before = {file: file.stat().st_mtime_ns for file in pages}

    def find_changed():
        return [file for file in pages if file.stat().st_mtime_ns != before[file]]

    command = run(project, "render.py", "pages")
    process = subprocess.Popen(command, start_new_session=True)
    try:
        while not find_changed():
            assert process.poll() is None
            time.sleep(0.1)
    finally:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    assert len(find_changed()) < len(pages) == 604
    assert find_other_files(project) == []


def test_file_is_only_replaced_when_it_is_complete(tmp_path):
    file = tmp_path / "output" / "surah.json"
    saving.save_text(file, "first")
    (file.parent / "surah.json.tmp").write_text("left by a run that was stopped")
    with pytest.raises(ValueError, match="stopped"):
        with saving.new_file(file) as unfinished:
            assert not unfinished.exists()
            unfinished.write_text("half")
            raise ValueError("stopped")
    assert file.read_text() == "first"
    saving.save_text(file, "second")
    assert file.read_text() == "second"
    assert list(file.parent.iterdir()) == [file]
