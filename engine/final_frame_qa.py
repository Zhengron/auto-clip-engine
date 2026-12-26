"""Finished-composite frame QA primitives for review-only video candidates.

The current renderer can pass overlay-unit tests while the final MP4 still has
bad hierarchy, overlap, or a broken reference layout.  This module samples the
*composited* MP4, creates a contact-sheet artifact, and keeps the release state
at ``review_required`` until a human records an approval.

OCR, image contrast, overlap detection, and reference-template geometry are
registered as optional checks.  No OCR package is imported here: absent checks
are explicitly reported as ``skipped`` rather than being silently treated as
passes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Callable, Iterable, Mapping, Sequence


QA_SCHEMA_VERSION = "1.0"
DEFAULT_SAMPLE_FRACTIONS: tuple[tuple[str, float], ...] = (
    ("first", 0.12),
    ("middle", 0.50),
    ("end", 0.88),
)
OPTIONAL_CHECK_IDS = ("ocr", "contrast", "overlap", "template_geometry")
_CHECK_STATUSES = frozenset({"pass", "fail", "skipped", "warning"})


class FinalFrameQAError(RuntimeError):
    """Base error for a broken QA plan or unreviewable candidate artifact."""


class FrameExtractionError(FinalFrameQAError):
    """Raised when FFmpeg cannot materialize a requested composite frame."""


class QAApprovalError(FinalFrameQAError):
    """Raised when a failed QA manifest is incorrectly marked approved."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _path_text(path: Path | str | None) -> str | None:
    return str(path) if path is not None else None


def _slug(value: str, fallback: str) -> str:
    """Return an ASCII filename part without losing uniqueness to non-ASCII IDs."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("_.-")
    return cleaned or fallback


@dataclass(frozen=True)
class FrameSample:
    """One requested still from a final, fully composited video scene."""

    frame_id: str
    scene_id: str
    sample_kind: str
    timestamp_seconds: float
    scene_start_seconds: float
    scene_duration_seconds: float
    template_id: str | None = None
    expected: Mapping[str, Any] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "scene_id": self.scene_id,
            "sample_kind": self.sample_kind,
            "timestamp_seconds": round(self.timestamp_seconds, 3),
            "scene_start_seconds": round(self.scene_start_seconds, 3),
            "scene_duration_seconds": round(self.scene_duration_seconds, 3),
            "template_id": self.template_id,
            "expected": dict(self.expected),
        }


@dataclass(frozen=True)
class FinalFrameExtractionPlan:
    """Deterministic first/middle/end extraction plan for a candidate MP4."""

    video_path: Path
    samples: tuple[FrameSample, ...]
    source_scenes: tuple[Mapping[str, Any], ...]

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schema_version": QA_SCHEMA_VERSION,
            "video_path": str(self.video_path),
            "samples": [sample.to_mapping() for sample in self.samples],
            "source_scenes": [dict(scene) for scene in self.source_scenes],
        }


def _coerce_scene_number(scene: Mapping[str, Any], key: str) -> float:
    try:
        value = float(scene[key])
    except (KeyError, TypeError, ValueError) as exc:
        raise FinalFrameQAError(f"scene {scene.get('scene_id', '<unknown>')!r} needs numeric {key}") from exc
    if value < 0 or (key == "duration" and value <= 0):
        qualifier = "positive" if key == "duration" else "non-negative"
        raise FinalFrameQAError(f"scene {scene.get('scene_id', '<unknown>')!r} {key} must be {qualifier}")
    return value


def _coerce_sample_fractions(
    sample_fractions: Sequence[tuple[str, float]] | None,
) -> tuple[tuple[str, float], ...]:
    raw = DEFAULT_SAMPLE_FRACTIONS if sample_fractions is None else sample_fractions
    if not raw:
        raise FinalFrameQAError("at least one frame sample fraction is required")
    normalized: list[tuple[str, float]] = []
    names: set[str] = set()
    for name, fraction in raw:
        name = str(name).strip()
        try:
            fraction = float(fraction)
        except (TypeError, ValueError) as exc:
            raise FinalFrameQAError(f"invalid sample fraction for {name!r}") from exc
        if not name or name in names or not 0 <= fraction <= 1:
            raise FinalFrameQAError("sample names must be unique and fractions must be between 0 and 1")
        names.add(name)
        normalized.append((name, fraction))
    return tuple(normalized)


def build_final_frame_extraction_plan(
    video_path: str | Path,
    scenes: Sequence[Mapping[str, Any]],
    *,
    sample_fractions: Sequence[tuple[str, float]] | None = None,
) -> FinalFrameExtractionPlan:
    """Create a deterministic first/middle/end sampling plan from timed scenes.

    A scene needs ``scene_id``, ``start``, and ``duration``.  ``template_id``
    or ``template_variant`` and ``expected`` are carried forward for geometry
    and OCR plugins, but remain optional for structure-only QA.
    """
    if not scenes:
        raise FinalFrameQAError("final-frame QA requires at least one timed scene")
    fractions = _coerce_sample_fractions(sample_fractions)
    samples: list[FrameSample] = []
    normalized_scenes: list[Mapping[str, Any]] = []
    scene_ids: set[str] = set()
    for index, raw_scene in enumerate(scenes, start=1):
        if not isinstance(raw_scene, Mapping):
            raise FinalFrameQAError(f"scene {index} must be an object")
        scene_id = str(raw_scene.get("scene_id", "")).strip()
        if not scene_id:
            raise FinalFrameQAError(f"scene {index} needs a non-empty scene_id")
        if scene_id in scene_ids:
            raise FinalFrameQAError(f"duplicate scene_id in final-frame plan: {scene_id}")
        scene_ids.add(scene_id)
        start = _coerce_scene_number(raw_scene, "start")
        duration = _coerce_scene_number(raw_scene, "duration")
        expected = raw_scene.get("expected", {})
        if not isinstance(expected, Mapping):
            raise FinalFrameQAError(f"scene {scene_id!r} expected must be an object when supplied")
        template_id = raw_scene.get("template_id", raw_scene.get("template_variant"))
        template_id = str(template_id).strip() if template_id is not None else None
        normalized_scene = dict(raw_scene)
        normalized_scene["scene_id"] = scene_id
        normalized_scene["start"] = start
        normalized_scene["duration"] = duration
        normalized_scenes.append(normalized_scene)
        for kind, fraction in fractions:
            frame_id = f"{scene_id}:{kind}"
            samples.append(
                FrameSample(
                    frame_id=frame_id,
                    scene_id=scene_id,
                    sample_kind=kind,
                    timestamp_seconds=start + duration * fraction,
                    scene_start_seconds=start,
                    scene_duration_seconds=duration,
                    template_id=template_id,
                    expected=dict(expected),
                )
            )
    return FinalFrameExtractionPlan(
        video_path=Path(video_path),
        samples=tuple(samples),
        source_scenes=tuple(normalized_scenes),
    )


def write_frame_extraction_plan(
    plan: FinalFrameExtractionPlan,
    path: str | Path,
) -> Path:
    """Persist the extraction contract used to inspect a specific candidate."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(plan.to_mapping(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target


CommandRunner = Callable[[list[str]], subprocess.CompletedProcess[str]]


def _run_ffmpeg(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def extract_composite_frames(
    plan: FinalFrameExtractionPlan,
    output_dir: str | Path,
    *,
    ffmpeg_bin: str = "ffmpeg",
    runner: CommandRunner | None = None,
) -> dict[str, Path]:
    """Extract actual composited MP4 frames via local FFmpeg.

    The command intentionally reads the final output video rather than source
    clips or transparent overlays.  A caller may inject ``runner`` for tests;
    the production default invokes local ``ffmpeg`` and raises a clear error on
    any failed still.  No frame is skipped or replaced with an empty placeholder.
    """
    video_path = plan.video_path.resolve()
    if not video_path.is_file():
        raise FrameExtractionError(f"cannot extract QA frames; final video does not exist: {video_path}")
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    execute = runner or _run_ffmpeg
    extracted: dict[str, Path] = {}
    for index, sample in enumerate(plan.samples, start=1):
        filename = (
            f"{index:02d}_{_slug(sample.scene_id, f'scene_{index:02d}')}_"
            f"{_slug(sample.sample_kind, 'sample')}.jpg"
        )
        frame_path = destination / filename
        command = [
            ffmpeg_bin,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(video_path),
            "-ss",
            f"{sample.timestamp_seconds:.3f}",
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(frame_path),
        ]
        try:
            result = execute(command)
        except FileNotFoundError as exc:
            raise FrameExtractionError(
                f"FFmpeg executable was not found: {ffmpeg_bin!r}; install FFmpeg or pass ffmpeg_bin"
            ) from exc
        if result.returncode != 0 or not frame_path.is_file() or frame_path.stat().st_size == 0:
            stderr = (result.stderr or "").strip().replace("\n", " ")[-500:]
            raise FrameExtractionError(
                f"FFmpeg failed extracting {sample.frame_id!r} at {sample.timestamp_seconds:.3f}s; "
                f"returncode={result.returncode}; stderr={stderr or '<no stderr>'}"
            )
        extracted[sample.frame_id] = frame_path
    return extracted


@dataclass(frozen=True)
class QACheckResult:
    """One explicit QA decision.  ``skipped`` is never coerced into pass."""

    check_id: str
    status: str
    summary: str
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status not in _CHECK_STATUSES:
            raise FinalFrameQAError(
                f"invalid QA status {self.status!r}; expected one of {sorted(_CHECK_STATUSES)}"
            )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "status": self.status,
            "summary": self.summary,
            "details": dict(self.details),
        }


@dataclass(frozen=True)
class QAContext:
    """Stable input passed to structural and optional finished-frame checks."""

    plan: FinalFrameExtractionPlan
    frame_paths: Mapping[str, Path]
    output_dir: Path


CheckCallable = Callable[[QAContext], QACheckResult | Mapping[str, Any] | bool]


def structure_check(context: QAContext) -> QACheckResult:
    """Validate the final composite sampling contract without image/OCR packages."""
    samples = context.plan.samples
    frame_ids = [sample.frame_id for sample in samples]
    if len(frame_ids) != len(set(frame_ids)):
        return QACheckResult("structure", "fail", "Frame plan contains duplicate frame IDs")
    scene_samples: dict[str, set[str]] = {}
    for sample in samples:
        scene_samples.setdefault(sample.scene_id, set()).add(sample.sample_kind)
        if sample.timestamp_seconds < sample.scene_start_seconds or sample.timestamp_seconds > (
            sample.scene_start_seconds + sample.scene_duration_seconds
        ):
            return QACheckResult(
                "structure",
                "fail",
                f"Frame {sample.frame_id} falls outside its declared scene",
            )
    expected_kinds = {name for name, _ in DEFAULT_SAMPLE_FRACTIONS}
    incomplete = {
        scene_id: sorted(expected_kinds - kinds)
        for scene_id, kinds in scene_samples.items()
        if expected_kinds.issubset({sample.sample_kind for sample in samples}) and not expected_kinds.issubset(kinds)
    }
    if incomplete:
        return QACheckResult(
            "structure",
            "fail",
            "A scene is missing required first/middle/end samples",
            {"missing_samples": incomplete},
        )
    if context.frame_paths:
        missing_files = [
            sample.frame_id
            for sample in samples
            if sample.frame_id not in context.frame_paths
            or not context.frame_paths[sample.frame_id].is_file()
        ]
        if missing_files:
            return QACheckResult(
                "structure",
                "fail",
                "Extracted frame set is incomplete",
                {"missing_frame_ids": missing_files},
            )
        return QACheckResult(
            "structure",
            "pass",
            "Timed composite-frame plan and extracted frame set are complete",
            {"scene_count": len(scene_samples), "frame_count": len(samples)},
        )
    return QACheckResult(
        "structure",
        "pass",
        "Timed composite-frame plan is valid; local frame extraction was not requested",
        {"scene_count": len(scene_samples), "frame_count": len(samples)},
    )


def _skipped_check(check_id: str) -> CheckCallable:
    def check(_: QAContext) -> QACheckResult:
        return QACheckResult(
            check_id,
            "skipped",
            f"{check_id} checker is not configured for this candidate",
            {"action": f"Register a {check_id} plugin before automated release."},
        )

    return check


def _coerce_check_result(check_id: str, value: QACheckResult | Mapping[str, Any] | bool) -> QACheckResult:
    if isinstance(value, QACheckResult):
        if value.check_id != check_id:
            return QACheckResult(check_id, value.status, value.summary, value.details)
        return value
    if isinstance(value, bool):
        return QACheckResult(
            check_id,
            "pass" if value else "fail",
            f"{check_id} plugin returned {value}",
        )
    if isinstance(value, Mapping):
        return QACheckResult(
            check_id,
            str(value.get("status", "fail")),
            str(value.get("summary", f"{check_id} plugin result")),
            value.get("details", {}),
        )
    raise FinalFrameQAError(f"{check_id} plugin returned unsupported result type: {type(value).__name__}")


class QACheckRegistry:
    """Registry for optional final-frame checkers with explicit skipped states."""

    def __init__(self) -> None:
        self._checks: dict[str, CheckCallable] = {
            check_id: _skipped_check(check_id) for check_id in OPTIONAL_CHECK_IDS
        }

    def register(self, check_id: str, checker: CheckCallable) -> None:
        normalized = str(check_id).strip()
        if not normalized:
            raise FinalFrameQAError("QA check_id must be non-empty")
        if not callable(checker):
            raise FinalFrameQAError(f"QA checker for {normalized!r} must be callable")
        self._checks[normalized] = checker

    def run(self, context: QAContext, *, include: Iterable[str] | None = None) -> list[QACheckResult]:
        selected = list(include) if include is not None else list(self._checks)
        results: list[QACheckResult] = [structure_check(context)]
        for check_id in selected:
            try:
                checker = self._checks[check_id]
            except KeyError as exc:
                raise FinalFrameQAError(f"unknown QA check: {check_id}") from exc
            try:
                results.append(_coerce_check_result(check_id, checker(context)))
            except Exception as exc:  # Checker failures must be visible in the manifest.
                results.append(
                    QACheckResult(
                        check_id,
                        "fail",
                        f"{check_id} plugin raised {type(exc).__name__}",
                        {"error": str(exc)},
                    )
                )
        return results


def _contact_sheet_image(
    plan: FinalFrameExtractionPlan,
    frame_paths: Mapping[str, Path],
    output_path: Path,
) -> Path | None:
    """Create a human-review contact sheet when Pillow is locally available."""
    if not frame_paths:
        return None
    try:
        from PIL import Image, ImageDraw, ImageOps
    except ImportError:
        return None
    cards: list[tuple[FrameSample, Any]] = []
    for sample in plan.samples:
        path = frame_paths.get(sample.frame_id)
        if path is None or not path.is_file():
            continue
        with Image.open(path) as image:
            cards.append((sample, image.convert("RGB").copy()))
    if not cards:
        return None
    card_width, card_height, label_height, columns = 270, 480, 42, 3
    rows = (len(cards) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * card_width, rows * (card_height + label_height)), "#151515")
    draw = ImageDraw.Draw(sheet)
    for index, (sample, image) in enumerate(cards):
        column, row = index % columns, index // columns
        x = column * card_width
        y = row * (card_height + label_height)
        fitted = ImageOps.contain(image, (card_width, card_height), method=Image.Resampling.LANCZOS)
        frame = Image.new("RGB", (card_width, card_height), "#000000")
        frame.paste(fitted, ((card_width - fitted.width) // 2, (card_height - fitted.height) // 2))
        sheet.paste(frame, (x, y))
        draw.text((x + 8, y + card_height + 10), f"{sample.scene_id} / {sample.sample_kind}", fill="#ffffff")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, quality=90)
    return output_path


def _with_douyin_playback_ui(frame_paths: Mapping[str, Path], output_dir: Path) -> dict[str, Path]:
    """Create review frames with the supplied real-playback UI, not a mock chrome."""
    if not frame_paths:
        return {}
    from douyin_ui_preview import compose_douyin_ui_preview

    destination = output_dir / "frames_with_douyin_playback_ui"
    return {
        frame_id: compose_douyin_ui_preview(path, destination / f"{frame_id}.png")
        for frame_id, path in frame_paths.items()
    }


def build_contact_sheet_manifest(
    plan: FinalFrameExtractionPlan,
    frame_paths: Mapping[str, Path],
    check_results: Sequence[QACheckResult],
    *,
    plan_path: str | Path | None = None,
    contact_sheet_path: str | Path | None = None,
) -> dict[str, Any]:
    """Build the review record; it remains unreleased until a human signs it."""
    has_failure = any(result.status == "fail" for result in check_results)
    return {
        "schema_version": QA_SCHEMA_VERSION,
        "created_at": _utc_now(),
        "candidate_video": str(plan.video_path),
        "frame_extraction_plan": _path_text(plan_path),
        "contact_sheet": {
            "path": _path_text(contact_sheet_path),
            "status": "created" if contact_sheet_path and Path(contact_sheet_path).is_file() else "not_created",
        },
        "frames": [
            {
                **sample.to_mapping(),
                "path": _path_text(frame_paths.get(sample.frame_id)),
                "exists": bool(
                    frame_paths.get(sample.frame_id) and frame_paths[sample.frame_id].is_file()
                ),
            }
            for sample in plan.samples
        ],
        "checks": [result.to_mapping() for result in check_results],
        "manual_approval": {
            "status": "pending",
            "reviewer": None,
            "reviewed_at": None,
            "notes": None,
        },
        "release_status": "blocked_by_qa" if has_failure else "review_required",
    }


def write_contact_sheet_manifest(payload: Mapping[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def record_manual_approval(
    manifest_path: str | Path,
    *,
    reviewer: str,
    decision: str,
    notes: str = "",
) -> dict[str, Any]:
    """Record an accountable reviewer decision without bypassing failed QA."""
    path = Path(manifest_path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise QAApprovalError(f"QA manifest does not exist: {path}") from exc
    except json.JSONDecodeError as exc:
        raise QAApprovalError(f"QA manifest is invalid JSON: {path}") from exc
    normalized_decision = str(decision).strip().lower()
    reviewer = str(reviewer).strip()
    if normalized_decision not in {"approved", "rejected"}:
        raise QAApprovalError("manual decision must be 'approved' or 'rejected'")
    if not reviewer:
        raise QAApprovalError("manual approval requires a non-empty reviewer")
    has_failure = any(check.get("status") == "fail" for check in payload.get("checks", []))
    if normalized_decision == "approved" and has_failure:
        raise QAApprovalError("cannot approve a candidate while final-frame QA contains failed checks")
    payload["manual_approval"] = {
        "status": normalized_decision,
        "reviewer": reviewer,
        "reviewed_at": _utc_now(),
        "notes": str(notes).strip() or None,
    }
    payload["release_status"] = "approved" if normalized_decision == "approved" else "rejected"
    write_contact_sheet_manifest(payload, path)
    return payload


@dataclass(frozen=True)
class FinalFrameQAResult:
    """Paths and structured decisions generated for one candidate QA run."""

    plan: FinalFrameExtractionPlan
    plan_path: Path
    frame_paths: Mapping[str, Path]
    contact_sheet_path: Path | None
    manifest_path: Path
    check_results: tuple[QACheckResult, ...]


def run_final_frame_qa(
    video_path: str | Path,
    scenes: Sequence[Mapping[str, Any]],
    output_dir: str | Path,
    *,
    extract_frames: bool = True,
    ffmpeg_bin: str = "ffmpeg",
    runner: CommandRunner | None = None,
    registry: QACheckRegistry | None = None,
    include_douyin_playback_ui: bool = True,
) -> FinalFrameQAResult:
    """Plan, extract, inspect, and record a candidate's final-composite QA set.

    ``extract_frames=False`` supports schema validation in environments without
    FFmpeg.  Production callers should leave it enabled so the contact sheet is
    built from actual finished frames, then call ``record_manual_approval``.
    """
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    plan = build_final_frame_extraction_plan(video_path, scenes)
    plan_path = write_frame_extraction_plan(plan, destination / "final_frame_plan.json")
    frame_paths = (
        extract_composite_frames(plan, destination / "frames", ffmpeg_bin=ffmpeg_bin, runner=runner)
        if extract_frames
        else {}
    )
    if include_douyin_playback_ui and frame_paths:
        frame_paths = _with_douyin_playback_ui(frame_paths, destination)
    context = QAContext(plan=plan, frame_paths=frame_paths, output_dir=destination)
    check_results = tuple((registry or QACheckRegistry()).run(context))
    contact_sheet_path = _contact_sheet_image(plan, frame_paths, destination / "contact_sheet.jpg")
    manifest = build_contact_sheet_manifest(
        plan,
        frame_paths,
        check_results,
        plan_path=plan_path,
        contact_sheet_path=contact_sheet_path,
    )
    manifest_path = write_contact_sheet_manifest(manifest, destination / "final_frame_qa_manifest.json")
    return FinalFrameQAResult(
        plan=plan,
        plan_path=plan_path,
        frame_paths=frame_paths,
        contact_sheet_path=contact_sheet_path,
        manifest_path=manifest_path,
        check_results=check_results,
    )


__all__ = [
    "DEFAULT_SAMPLE_FRACTIONS",
    "FinalFrameExtractionPlan",
    "FinalFrameQAError",
    "FinalFrameQAResult",
    "FrameExtractionError",
    "FrameSample",
    "OPTIONAL_CHECK_IDS",
    "QAApprovalError",
    "QACheckRegistry",
    "QACheckResult",
    "QAContext",
    "build_contact_sheet_manifest",
    "build_final_frame_extraction_plan",
    "extract_composite_frames",
    "record_manual_approval",
    "run_final_frame_qa",
    "structure_check",
    "write_contact_sheet_manifest",
    "write_frame_extraction_plan",
]
