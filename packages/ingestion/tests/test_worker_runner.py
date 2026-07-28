from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from rsi_atlas_document_worker.protocol import WorkerResponseStatus
from rsi_atlas_ingestion.worker_runner import (
    DocumentWorkerRunner,
    DocumentWorkerRunnerError,
    _drain_process_output,
)


def _write_artifact(path: Path, payload: bytes) -> Path:
    path.write_bytes(payload)
    os.chmod(path, 0o600)
    return path


def test_runner_echo_hash_succeeds_under_seatbelt(tmp_path: Path) -> None:
    artifact = _write_artifact(tmp_path / "artifact.bin", b"rsi-atlas-echo")
    run_dir = tmp_path / "run-a"
    result = DocumentWorkerRunner(timeout_seconds=20).run_echo_hash(
        artifact_path=artifact,
        run_directory=run_dir,
        run_id="run-echo-live-001",
    )
    assert result.response.status is WorkerResponseStatus.SUCCEEDED
    assert result.response.artifact_sha256 == hashlib.sha256(b"rsi-atlas-echo").hexdigest()
    assert (run_dir / "echo_hash.json").is_file()
    assert not (run_dir / "echo_hash.json").is_symlink()


def test_runner_does_not_replace_process_low_numbered_descriptors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    artifact = _write_artifact(tmp_path / "artifact.bin", b"descriptor-safety")
    sentinel = _write_artifact(tmp_path / "sentinel.bin", b"sentinel")
    sentinel_fd = os.open(sentinel, os.O_RDONLY)
    observed_at_spawn: list[tuple[int, int]] = []
    real_popen = subprocess.Popen

    try:
        saved_fd_3 = os.dup(3)
    except OSError:
        saved_fd_3 = -1
    try:
        os.dup2(sentinel_fd, 3)
        expected = os.fstat(3)

        def observing_popen(*args: object, **kwargs: object) -> subprocess.Popen[bytes]:
            current = os.fstat(3)
            observed_at_spawn.append((current.st_dev, current.st_ino))
            return real_popen(*args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(subprocess, "Popen", observing_popen)
        result = DocumentWorkerRunner(timeout_seconds=20).run_echo_hash(
            artifact_path=artifact,
            run_directory=tmp_path / "run-low-fd",
            run_id="run-echo-low-fd",
        )

        assert result.response.status is WorkerResponseStatus.SUCCEEDED
        assert observed_at_spawn == [(expected.st_dev, expected.st_ino)]
    finally:
        if saved_fd_3 >= 0:
            os.dup2(saved_fd_3, 3)
            os.close(saved_fd_3)
        else:
            os.close(3)
        os.close(sentinel_fd)


def test_runner_rejects_missing_sandbox_binary(tmp_path: Path) -> None:
    artifact = _write_artifact(tmp_path / "artifact.bin", b"x")
    runner = DocumentWorkerRunner(sandbox_executable=tmp_path / "missing-sandbox-exec")
    with pytest.raises(DocumentWorkerRunnerError) as raised:
        runner.run_echo_hash(
            artifact_path=artifact,
            run_directory=tmp_path / "run-missing",
            run_id="run-echo-live-002",
        )
    assert raised.value.code == "sandbox_unavailable"


def test_runner_kills_process_group_and_cleans_partial_outputs(tmp_path: Path) -> None:
    run_dir = tmp_path / "run-timeout"
    run_dir.mkdir()
    (run_dir / "partial.out").write_bytes(b"partial")

    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        start_new_session=True,
    )
    DocumentWorkerRunner._kill_process_group(process)
    assert process.poll() is not None
    DocumentWorkerRunner._cleanup_partial_outputs(run_dir)
    assert not (run_dir / "partial.out").exists()


def test_runner_drains_output_larger_than_pipe_capacity_while_child_runs() -> None:
    payload_size = 128 * 1024
    process = subprocess.Popen(
        [sys.executable, "-c", f"import os; os.write(1, b'x' * {payload_size})"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    assert process.stdout is not None
    assert process.stderr is not None

    stdout, stderr = _drain_process_output(
        process,
        stdout_fd=process.stdout.fileno(),
        stderr_fd=process.stderr.fileno(),
        max_stdout_bytes=payload_size,
        max_stderr_bytes=1024,
        deadline=time.monotonic() + 5,
    )

    assert process.returncode == 0
    assert stdout == b"x" * payload_size
    assert stderr == b""


def test_concurrent_runs_isolate_directories(tmp_path: Path) -> None:
    artifact = _write_artifact(tmp_path / "artifact.bin", b"concurrent")
    errors: list[BaseException] = []
    results: list[str] = []

    def _worker(index: int) -> None:
        try:
            result = DocumentWorkerRunner(timeout_seconds=20).run_echo_hash(
                artifact_path=artifact,
                run_directory=tmp_path / f"run-concurrent-{index}",
                run_id=f"run-echo-concurrent-{index}",
            )
            results.append(result.response.run_id)
        except BaseException as error:
            errors.append(error)

    threads = [threading.Thread(target=_worker, args=(index,)) for index in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert errors == []
    assert sorted(results) == ["run-echo-concurrent-0", "run-echo-concurrent-1"]
    assert (tmp_path / "run-concurrent-0" / "echo_hash.json").read_bytes() != b""
    assert (tmp_path / "run-concurrent-1" / "echo_hash.json").read_bytes() != b""
    # Directories remain distinct; no cross-write.
    assert "run-echo-concurrent-0" in (tmp_path / "run-concurrent-0" / "echo_hash.json").read_text()
    assert "run-echo-concurrent-1" in (tmp_path / "run-concurrent-1" / "echo_hash.json").read_text()


def test_runner_rejects_symlink_artifact(tmp_path: Path) -> None:
    target = _write_artifact(tmp_path / "real.bin", b"symlink")
    link = tmp_path / "link.bin"
    link.symlink_to(target)
    with pytest.raises(DocumentWorkerRunnerError) as raised:
        DocumentWorkerRunner().run_echo_hash(
            artifact_path=link,
            run_directory=tmp_path / "run-symlink",
            run_id="run-echo-symlink",
        )
    assert raised.value.code == "artifact_symlink_rejected"
