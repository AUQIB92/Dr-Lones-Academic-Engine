"""Asset fetcher: identify-then-fetch right after the script is ready.

Runs on ``scene_plan`` (titles + briefs + narration text): reads the
producer plan from script front matter (``assets: auto|off|{icons,photos}``),
suggests concrete real-world visuals with one cheap LLM call when auto,
and downloads top hits via ``freefetch`` into ``build/assets/free/`` with
a manifest + attribution -- BEFORE voice/align/generation start, so every
downstream step can reference exact manifest keys.

Advisory by design (``_default_gate() -> False``): fetch failures,
empty suggestions, and ``assets: off`` only ever produce INFO findings.
A missing network must never break a build; scenes simply render without
fetched imagery, exactly as before this plugin existed.
"""
from __future__ import annotations

from typing import Any

from ...context import SceneContext
from ...finding import Category, Finding, Severity, next_finding_id
from ...plugin import Plugin


class FetcherAssetsPlugin(Plugin):
    name = "fetcher_assets"

    def declare_dependencies(self) -> list[str]:
        return ["scene_plan"]

    def declare_effects(self) -> list[str]:
        return ["check_results"]

    def _default_gate(self) -> bool:
        return False

    def _meta(self, context: SceneContext) -> dict[str, Any]:
        try:
            from ....project import parse_script

            if context.prompt is None:
                return {}
            script = parse_script(context.prompt)
            meta = getattr(script, "meta", None)
            return dict(meta) if isinstance(meta, dict) else {}
        except BaseException:
            # Malformed script.md is another stage's finding to report;
            # this advisory plugin must never kill a build over it.
            return {}

    def _finding(self, stem: str, message: str,
                 severity=Severity.INFO) -> dict[str, Any]:
        return Finding(
            finding_id=next_finding_id("assets"),
            scene_id=stem,
            category=Category.STRUCTURAL,
            severity=severity,
            message=message,
            finding_type="fetched_assets",
        ).as_check_result()

    def run(self, context: SceneContext) -> SceneContext:
        from .... import assetplan
        from .... import cfg as _cfg

        meta = self._meta(context)
        title = ""
        try:
            from ....project import parse_script

            if context.prompt is not None:
                title = str(
                    getattr(parse_script(context.prompt), "title", "") or "")
        except BaseException:
            title = ""

        try:
            summary = assetplan.run_asset_stage(
                context.project_dir, meta,
                list(getattr(context, "scene_plan", []) or []),
                title=title,
                mode=str((self.config or {}).get("assets") or "") or None)
        except Exception as exc:  # noqa: BLE001 -- advisory, never breaks
            context.check_results[self.name] = [
                self._finding("__all__",
                              f"asset stage skipped: {exc}")]
            return context

        findings: list[dict[str, Any]] = []
        mode = summary.get("mode", "auto")
        if summary.get("skipped"):
            findings.append(self._finding(
                "__all__",
                f"asset stage ({mode}): {summary['skipped']}"))
        else:
            fetched = summary.get("fetched", [])
            failed = summary.get("failed", [])
            if fetched:
                keys = ", ".join(
                    str(r.get("key", "?")) for r in fetched)
                findings.append(self._finding(
                    "__all__",
                    f"asset stage ({mode}): fetched {len(fetched)} "
                    f"asset(s): {keys}"))
            if failed:
                reasons = "; ".join(
                    f"{f.get('query')}: {str(f.get('error'))[:120]}"
                    for f in failed)
                findings.append(self._finding(
                    "__all__",
                    f"asset stage ({mode}): {len(failed)} query(ies) "
                    f"failed (build continues without them): {reasons}"))
            if not fetched and not failed:
                findings.append(self._finding(
                    "__all__",
                    f"asset stage ({mode}): nothing to fetch"))
        context.check_results[self.name] = findings

        try:
            _cfg.say(
                f"assets: {summary.get('mode')} -- "
                f"{len(summary.get('fetched', []))} fetched, "
                f"{len(summary.get('failed', []))} failed")
        except Exception:
            pass

        # Blender real-object stage: on by default (CLI `--no-blender` or
        # front matter `blender: off` opts out). Real-object visuals via
        # headless Blender with per-gap Iconify fallback.
        # Same advisory contract as the fetch above: never breaks a build.
        try:
            want_blender = bool((self.config or {}).get("blender", True))
        except Exception:
            want_blender = True
        if want_blender:
            findings.extend(self._run_blender_stage(
                context, meta,
                mode=str((self.config or {}).get("assets") or "") or None))

        context.check_results[self.name] = findings
        return context

    def _run_blender_stage(self, context: SceneContext,
                           meta: dict[str, Any],
                           mode: str | None = None) -> list[dict[str, Any]]:
        """Blender render + Meshy + Iconify fallback; INFO findings only."""
        try:
            from .... import blender_stage as _blender
            from .... import cfg as _cfg
        except (Exception, SystemExit) as exc:  # noqa: BLE001 -- advisory, never breaks
            return [self._finding(
                "__all__", f"blender stage skipped: {exc}")]
        try:
            summary = _blender.run_blender_stage(
                context.project_dir, meta, mode=mode)
        except (Exception, SystemExit) as exc:  # noqa: BLE001 -- advisory, never breaks
            return [self._finding(
                "__all__", f"blender stage skipped: {exc}")]
        if summary.get("skipped"):
            return [self._finding(
                "__all__", f"blender stage: {summary['skipped']}")]
        parts = []
        if summary.get("built"):
            parts.append(f"built {len(summary['built'])}: "
                         + ", ".join(summary["built"]))
        if summary.get("sections"):
            parts.append(
                f"{sum(summary['sections'].values())} still(s) assigned to "
                f"{len(summary['sections'])} section(s): "
                + ", ".join(f"{k}={v}" for k, v in
                            sorted(summary["sections"].items())))
        if summary.get("fallback"):
            parts.append(f"icon fallback {len(summary['fallback'])}: "
                         + ", ".join(f["key"] for f in summary["fallback"]
                                     if f.get("key")))
        meshy = summary.get("meshy") or {}
        if meshy.get("generated"):
            parts.append(f"meshy generated {len(meshy['generated'])}: "
                         + ", ".join(meshy["generated"]))
        if meshy.get("failed"):
            parts.append(f"meshy degraded {len(meshy['failed'])} "
                         "(fell back to Blender/Iconify): "
                         + "; ".join(str(f)[:120] for f in meshy["failed"]))
        if summary.get("failed"):
            parts.append(f"{len(summary['failed'])} gap(s) failed: "
                         + "; ".join(
                             f"{f.get('png')}: "
                             f"{str(f.get('error'))[:120]}"
                             for f in summary["failed"]))
        detail = "; ".join(parts) if parts else "nothing to do"
        try:
            _cfg.say(f"blender: {detail}")
        except Exception:
            pass
        return [self._finding("__all__", f"blender stage: {detail}")]
