"""Area helper factories for the test suites.

Split from ``cli_support``, which keeps the CLI runner and
seed mechanics. Each area states its ok/error/answer
wrappers and flag seeds through these factories instead of
restating the wrapper bodies; ``conftest`` re-exports them.
"""

from collections.abc import Callable

from cli_support import Cli, answer, flags


def area_ok(area: str) -> Callable[..., object]:
    """The ok wrapper for one command area: ``ok(cli, leaf, *args)``."""

    def ok(cli: Cli, *args: str) -> object:
        return cli.ok(area, *args)

    return ok


def area_error(area: str) -> Callable[..., None]:
    """The error wrapper for one area, asserting the exact code."""

    def error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
        assert cli.error(area, *args, exit_code=exit_code) == expected

    return error


def validation_error(error: Callable[..., object]) -> Callable[..., object]:
    """The exit-2 form of an area error wrapper.

    Validation refusals are the exit-2 half of the error
    contract, as with ``Cli.validation_error``; wrapping the
    area error once keeps suites from restating the exit code.
    """

    def wrapper(cli: Cli, expected: str, *args: object, **kwargs: object) -> object:
        return error(cli, expected, *args, exit_code=2, **kwargs)

    return wrapper


def area_raw_error(area: str) -> Callable[..., str]:
    """The raw error wrapper for one area, returning the code."""

    def raw_error(cli: Cli, *args: str, exit_code: int = 1) -> str:
        return cli.error(area, *args, exit_code=exit_code)

    return raw_error


def area_answer(area: str) -> Callable[..., object]:
    """The answer wrapper for one area, exit code part of the answer."""

    def answer_in(cli: Cli, expected: int, *args: str) -> object:
        return answer(cli, expected, area, *args)

    return answer_in


def leaf_helpers(
    area: str,
) -> tuple[Callable[..., object], Callable[..., None], Callable[..., object]]:
    """Ok/error/answer for leaves taking an optional code plus flags."""

    def ok(cli: Cli, leaf: str, code: str | None = None, **overrides: str) -> object:
        args = (code,) if code else ()
        return cli.ok(area, leaf, *args, *flags(**overrides))

    def error(
        cli: Cli,
        expected: str,
        leaf: str,
        code: str | None = None,
        *,
        exit_code: int = 1,
        **overrides: str,
    ) -> None:
        args = (code,) if code else ()
        assert cli.error(area, leaf, *args, *flags(**overrides), exit_code=exit_code) == expected

    def answer_in(
        cli: Cli, expected: int, leaf: str, code: str | None = None, **overrides: str | bool
    ) -> object:
        args = (code,) if code else ()
        return answer(cli, expected, area, leaf, *args, *flags(**overrides))

    return ok, error, answer_in


def coded_seed(
    area: str, leaf: str, default_code: str | None, **defaults: str | bool | None
) -> Callable[..., object]:
    """A register seed builder: coded leaf, exact defaults, overrides.

    Support modules state each seed once as data through here
    instead of repeating the defaults-plus-``_seed`` body per leaf.
    A default string may carry ``{code}`` for the record code, as
    in ``name="Lot {code}"``; overrides win and None omits a flag.
    """

    def seed(cli: Cli, code: str | None = default_code, **overrides: str | bool | None) -> object:
        assert code is not None, f"{area} {leaf} seed needs a code"
        values: dict[str, str | bool | None] = {
            key: (value.format(code=code) if isinstance(value, str) else value)
            for key, value in defaults.items()
        }
        values.update(overrides)
        return cli.ok(area, leaf, code, *flags(**values))

    return seed


def area_helpers(
    area: str,
) -> tuple[Callable[..., object], Callable[..., None], Callable[..., object], Callable[..., str]]:
    """Ok, error, answer, and raw-error wrappers for one area.

    Support modules unpack the wrappers they expose, so each area
    states its command prefix once instead of defining four
    near-identical forwarding functions.
    """
    return area_ok(area), area_error(area), area_answer(area), area_raw_error(area)


def flag_error_factory(error: Callable[..., object]) -> Callable[..., None]:
    """A refused-leaf helper stated as flag keywords, not raw argv."""

    def flag_error(
        cli: Cli,
        expected: str,
        leaf: str,
        code: str | None = None,
        exit_code: int = 1,
        **kw: str,
    ) -> None:
        args = (code,) if code else ()
        error(cli, expected, leaf, *args, *flags(**kw), exit_code=exit_code)

    return flag_error


def refused_factory(
    error: Callable[..., object],
) -> Callable[[str, dict[str, str]], Callable[..., None]]:
    """Refused-leaf helpers stating only what differs from a seed."""

    def refused(leaf: str, defaults: dict[str, str]) -> Callable[..., None]:
        def refuse(cli: Cli, expected: str, code: str, exit_code: int = 1, **kw: str) -> None:
            error(cli, expected, leaf, code, *flags(**{**defaults, **kw}), exit_code=exit_code)

        return refuse

    return refused


def flag_seed(area: str, leaf: str, **defaults: str | bool | None) -> Callable[..., object]:
    """A codeless seed builder: exact flag defaults, overrides win."""

    def seed(cli: Cli, **overrides: str | bool | None) -> object:
        values: dict[str, str | bool | None] = {**defaults, **overrides}
        return cli.ok(area, leaf, *flags(**values))

    return seed
