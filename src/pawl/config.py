"""Load and validate ``pawl.toml``."""

from __future__ import annotations

import math
import shlex
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pawl.environment import EnvironmentPolicyError
from pawl.errors import ConfigError
from pawl.runner import ExecutionError, ExecutionLimits

CONFIG_NAME = "pawl.toml"
ADAPTERS = ("pytest", "junit", "jest", "vitest", "go", "cargo")
IDENTITY_MODES = ("ids", "count")
DIRECTIONS = ("down", "up")

# Gate definition, gate code, the pawl workflow, and the runner config that
# decides what a test is. `protected` replaces this tuple; `extra_protected`
# appends to it.
DEFAULT_PROTECTED = (
    "pawl.toml",
    "pawl.baseline.json",
    "pawl.contracts.json",
    "pawl.replay-migration.json",
    ".github/workflows/**",
    ".github/workflows/pawl.yml",
    ".github/CODEOWNERS",
    "CODEOWNERS",
    "src/pawl/**",
    "**/conftest.py",
    "pytest.ini",
    "**/pytest.ini",
    "**/.pytest.ini",
    "**/pytest.toml",
    "**/.pytest.toml",
    "pyproject.toml",
    "**/pyproject.toml",
    "package.json",
    "**/package.json",
    "vitest.config.*",
    "**/vitest.config.*",
    "jest.config.*",
    "**/jest.config.*",
    "tox.ini",
    "**/sitecustomize.py",
    "**/usercustomize.py",
    "**/*.pth",
    ".pawl/hooks/**",
)

DEFAULT_TESTS = (
    "tests/**",
    "test/**",
    "**/test_*.py",
    "**/*_test.py",
    "**/*_test.go",
    "**/*.test.[jt]s",
    "**/*.test.[jt]sx",
    "**/*.spec.[jt]s",
    "**/*.spec.[jt]sx",
    "**/__tests__/**",
)

# What an agent reviewer may never approve: the gate job, the review job, and who
# owns them. A change to the [guard] table of pawl.toml counts as well.
DEFAULT_OWNER_ONLY = (
    ".github/workflows/pawl*.yml",
    ".github/workflows/pawl*.yaml",
    ".github/CODEOWNERS",
    "CODEOWNERS",
)

DEFAULT_CONTRACTS = (
    "specs/**",
    "docs/requirements/**",
    "docs/adr/**",
    "contracts/**",
)


@dataclass(frozen=True)
class SuiteConfig:
    """One test suite whose failures and collection are ratcheted."""

    name: str
    adapter: str
    command: tuple[str, ...]
    identity: str = "ids"
    isolate_max: int = 10
    timeout: float = 3600.0
    junit_path: str | None = None
    ci_only: bool = False
    check_orders: int = 1
    order_args: tuple[tuple[str, ...], ...] = ()
    cwd: str = "."
    execution: ExecutionLimits = field(default_factory=ExecutionLimits)


@dataclass(frozen=True)
class MetricConfig:
    """A numeric metric (lint count, type errors, coverage) with a direction."""

    name: str
    command: tuple[str, ...]
    direction: str
    extract: str
    timeout: float = 1800.0
    ci_only: bool = False
    ok_exit_codes: tuple[int, ...] = (0,)
    cwd: str = "."
    tolerance: float = 0.0
    execution: ExecutionLimits = field(default_factory=ExecutionLimits)


@dataclass(frozen=True)
class ImportCheck:
    """Preflight: ``module`` must resolve under ``expect_under``."""

    module: str
    expect_under: str


@dataclass(frozen=True)
class PreflightConfig:
    """Checks that run before any suite. Any failure stops the gate."""

    python: str = "python"
    imports: tuple[ImportCheck, ...] = ()
    commands: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class GuardConfig:
    """Tamper guard settings."""

    protected: tuple[str, ...] = DEFAULT_PROTECTED
    contracts: tuple[str, ...] = DEFAULT_CONTRACTS
    tests: tuple[str, ...] = DEFAULT_TESTS
    approval_label: str = "pawl-approved"
    approvers: tuple[str, ...] = ()
    refuse_pr_author: bool = False
    agent_reviewers: tuple[str, ...] = ()
    owner_only: tuple[str, ...] = DEFAULT_OWNER_ONLY
    fail_on_suspicious: bool = False


@dataclass(frozen=True)
class Config:
    """The whole gate definition."""

    root: Path
    baseline: str = "pawl.baseline.json"
    debt_log: str = "PAWL_DEBT.md"
    lock_in_ci: bool = True
    quarantine_max_days: int = 30
    suites: tuple[SuiteConfig, ...] = ()
    metrics: tuple[MetricConfig, ...] = ()
    preflight: PreflightConfig = field(default_factory=PreflightConfig)
    guard: GuardConfig = field(default_factory=GuardConfig)
    source: str = CONFIG_NAME
    execution: ExecutionLimits = field(default_factory=ExecutionLimits)

    @property
    def baseline_path(self) -> Path:
        return self.root / self.baseline

    @property
    def debt_log_path(self) -> Path:
        return self.root / self.debt_log


def _command(value: Any, where: str) -> tuple[str, ...]:
    if isinstance(value, str):
        parts = shlex.split(value)
    elif isinstance(value, list) and all(isinstance(v, str) for v in value):
        parts = list(value)
    else:
        raise ConfigError(f"{where}: command must be a string or a list of strings")
    if not parts:
        raise ConfigError(f"{where}: command is empty")
    return tuple(parts)


def _str(table: dict[str, Any], key: str, where: str, default: str | None = None) -> str:
    value = table.get(key, default)
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{where}: '{key}' must be a non-empty string")
    return value


def _check_keys(table: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {', '.join(unknown)}")


def _timeout(value: Any) -> float:
    try:
        valid = type(value) in (int, float) and math.isfinite(value) and value > 0
    except OverflowError:
        valid = False
    if not valid:
        raise ConfigError("timeout must be a finite positive number")
    return float(value)


def _parse_suite(raw: Any, index: int) -> SuiteConfig:
    where = f"suite[{index}]"
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: must be a table")
    _check_keys(
        raw,
        {
            "name",
            "adapter",
            "command",
            "identity",
            "isolate_max",
            "timeout",
            "junit_path",
            "ci_only",
            "check_orders",
            "order_args",
            "cwd",
        },
        where,
    )
    name = _str(raw, "name", where)
    adapter = _str(raw, "adapter", where)
    if adapter not in ADAPTERS:
        raise ConfigError(f"{where}: adapter must be one of {', '.join(ADAPTERS)}")
    identity = _str(raw, "identity", where, "ids")
    if identity not in IDENTITY_MODES:
        raise ConfigError(f"{where}: identity must be 'ids' or 'count'")
    junit_path = raw.get("junit_path")
    if adapter == "junit" and not isinstance(junit_path, str):
        raise ConfigError(f"{where}: the junit adapter needs 'junit_path'")
    order_args_raw = raw.get("order_args", [])
    if not isinstance(order_args_raw, list):
        raise ConfigError(f"{where}: order_args must be a list of commands")
    check_orders = int(raw.get("check_orders", 1))
    if check_orders < 1:
        raise ConfigError(f"{where}: check_orders must be at least 1")
    return SuiteConfig(
        name=name,
        adapter=adapter,
        command=_command(raw.get("command"), where),
        identity=identity,
        isolate_max=int(raw.get("isolate_max", 10)),
        timeout=_timeout(raw.get("timeout", 3600)),
        junit_path=junit_path if isinstance(junit_path, str) else None,
        ci_only=bool(raw.get("ci_only", False)),
        check_orders=check_orders,
        order_args=tuple(_command(a, f"{where}.order_args") for a in order_args_raw),
        cwd=str(raw.get("cwd", ".")),
    )


def _parse_metric(raw: Any, index: int) -> MetricConfig:
    where = f"metric[{index}]"
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: must be a table")
    _check_keys(
        raw,
        {
            "name",
            "command",
            "direction",
            "extract",
            "timeout",
            "ci_only",
            "ok_exit_codes",
            "cwd",
            "tolerance",
        },
        where,
    )
    direction = _str(raw, "direction", where)
    if direction not in DIRECTIONS:
        raise ConfigError(f"{where}: direction must be 'down' or 'up'")
    extract = _str(raw, "extract", where)
    if not extract.startswith(("regex:", "count-regex:", "json:", "count-lines")):
        raise ConfigError(
            f"{where}: extract must start with regex:, count-regex:, json: or be count-lines"
        )
    return MetricConfig(
        name=_str(raw, "name", where),
        command=_command(raw.get("command"), where),
        direction=direction,
        extract=extract,
        timeout=_timeout(raw.get("timeout", 1800)),
        ci_only=bool(raw.get("ci_only", False)),
        ok_exit_codes=_exit_codes(raw.get("ok_exit_codes", [0]), where),
        cwd=_str(raw, "cwd", where, "."),
        tolerance=_tolerance(raw.get("tolerance", 0), where),
    )


def _exit_codes(value: Any, where: str) -> tuple[int, ...]:
    """Exit codes that mean the metric command ran. Any other code is an error."""
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(v, int) and not isinstance(v, bool) for v in value)
    ):
        raise ConfigError(f"{where}: ok_exit_codes must be a non-empty list of integers")
    return tuple(value)


def finite(value: float) -> bool:
    """True for a number a float can hold. JSON and TOML integers have no size limit."""
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _tolerance(value: Any, where: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not finite(value)
        or value < 0
    ):
        raise ConfigError(f"{where}: tolerance must be a finite number >= 0")
    return float(value)


def _parse_preflight(raw: Any) -> PreflightConfig:
    if raw is None:
        return PreflightConfig()
    if not isinstance(raw, dict):
        raise ConfigError("preflight: must be a table")
    _check_keys(raw, {"python", "imports", "commands"}, "preflight")
    imports: list[ImportCheck] = []
    for i, item in enumerate(raw.get("imports", [])):
        if not isinstance(item, dict):
            raise ConfigError(f"preflight.imports[{i}]: must be a table")
        imports.append(
            ImportCheck(
                module=_str(item, "module", f"preflight.imports[{i}]"),
                expect_under=_str(item, "expect_under", f"preflight.imports[{i}]", "."),
            )
        )
    commands = tuple(
        _command(c, f"preflight.commands[{i}]") for i, c in enumerate(raw.get("commands", []))
    )
    return PreflightConfig(
        python=_str(raw, "python", "preflight", "python"),
        imports=tuple(imports),
        commands=commands,
    )


def _str_list(raw: dict[str, Any], key: str) -> tuple[str, ...]:
    value = raw.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f"guard.{key} must be a list of strings")
    return tuple(value)


def _parse_guard(raw: Any) -> GuardConfig:
    if raw is None:
        return GuardConfig()
    if not isinstance(raw, dict):
        raise ConfigError("guard: must be a table")
    _check_keys(
        raw,
        {
            "protected",
            "extra_protected",
            "contracts",
            "extra_contracts",
            "tests",
            "approval_label",
            "approvers",
            "refuse_pr_author",
            "agent_reviewers",
            "owner_only",
            "fail_on_suspicious",
        },
        "guard",
    )
    approvers_raw = raw.get("approvers", [])
    if not isinstance(approvers_raw, list) or not all(isinstance(a, str) for a in approvers_raw):
        raise ConfigError("guard.approvers must be a list of GitHub logins")
    refuse_pr_author = raw.get("refuse_pr_author", False)
    if not isinstance(refuse_pr_author, bool):
        raise ConfigError("guard.refuse_pr_author must be true or false")
    agent_reviewers = _str_list(raw, "agent_reviewers")
    both = sorted(set(agent_reviewers) & set(approvers_raw))
    if both:
        raise ConfigError(f"guard: {', '.join(both)} cannot be both approver and agent reviewer")
    protected = tuple(raw.get("protected", DEFAULT_PROTECTED)) + tuple(
        raw.get("extra_protected", [])
    )
    contracts = tuple(raw.get("contracts", DEFAULT_CONTRACTS)) + tuple(
        raw.get("extra_contracts", [])
    )
    return GuardConfig(
        protected=protected,
        contracts=contracts,
        tests=tuple(raw.get("tests", DEFAULT_TESTS)),
        approval_label=str(raw.get("approval_label", "pawl-approved")),
        approvers=tuple(approvers_raw),
        refuse_pr_author=refuse_pr_author,
        agent_reviewers=agent_reviewers,
        # Additive: a repository can widen what stays with the owner, not narrow it.
        owner_only=DEFAULT_OWNER_ONLY + _str_list(raw, "owner_only"),
        fail_on_suspicious=bool(raw.get("fail_on_suspicious", False)),
    )


def _parse_execution(raw: Any) -> ExecutionLimits:
    if raw is None:
        return ExecutionLimits()
    if not isinstance(raw, dict):
        raise ConfigError("[execution] must be a table")
    _check_keys(
        raw,
        {
            "max_output_bytes",
            "terminate_grace_seconds",
            "max_report_bytes",
            "max_test_records",
            "max_parse_depth",
            "environment",
            "pass_env",
        },
        "[execution]",
    )
    raw = dict(raw)
    if "pass_env" in raw:
        if not isinstance(raw["pass_env"], list):
            raise ConfigError("pass_env must be an array of exact variable names")
        raw["pass_env"] = tuple(raw["pass_env"])
    limits = ExecutionLimits(**raw)
    try:
        limits.validate()
    except (ExecutionError, EnvironmentPolicyError) as exc:
        raise ConfigError(str(exc)) from exc
    return limits


def parse_config(text: str, root: Path, source: str = CONFIG_NAME) -> Config:
    """Parse config text. Raises ConfigError on any problem (fail closed)."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{source}: invalid TOML: {exc}") from exc
    _check_keys(data, {"pawl", "suite", "metric", "preflight", "guard", "execution"}, source)
    execution = _parse_execution(data.get("execution"))
    top = data.get("pawl", {})
    if not isinstance(top, dict):
        raise ConfigError("[pawl] must be a table")
    _check_keys(top, {"baseline", "debt_log", "lock_in_ci", "quarantine_max_days"}, "[pawl]")
    suites = tuple(
        replace(_parse_suite(s, i), execution=execution)
        for i, s in enumerate(data.get("suite", []))
    )
    metrics = tuple(
        replace(_parse_metric(m, i), execution=execution)
        for i, m in enumerate(data.get("metric", []))
    )
    names = [s.name for s in suites] + [m.name for m in metrics]
    if len(names) != len(set(names)):
        raise ConfigError("suite and metric names must be unique")
    if not names:
        raise ConfigError(f"{source}: define at least one [[suite]] or [[metric]]")
    return Config(
        root=root,
        baseline=str(top.get("baseline", "pawl.baseline.json")),
        debt_log=str(top.get("debt_log", "PAWL_DEBT.md")),
        lock_in_ci=bool(top.get("lock_in_ci", True)),
        quarantine_max_days=int(top.get("quarantine_max_days", 30)),
        suites=suites,
        metrics=metrics,
        preflight=_parse_preflight(data.get("preflight")),
        guard=_parse_guard(data.get("guard")),
        source=source,
        execution=execution,
    )


def load_config(root: Path, path: Path | None = None) -> Config:
    """Load ``pawl.toml`` from ``root`` (or an explicit path)."""
    cfg_path = path or root / CONFIG_NAME
    if not cfg_path.is_file():
        raise ConfigError(f"no {CONFIG_NAME} at {cfg_path}; run 'pawl init'")
    return parse_config(cfg_path.read_text(encoding="utf-8"), root, str(cfg_path.name))
