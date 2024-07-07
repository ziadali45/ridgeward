"""The leaf-spec language shared by the spec-driven parsers.

Each leaf is one data row: name, help, handler, and an argument
spec string. In a spec, tokens are space-separated; ``--flag!``
is required, ``--flag:int`` is typed,
``--flag:default:CHOICES`` carries a default and a choice tuple
from the group's vocab module, ``--flag:flag`` is a boolean
switch, ``--from>from_on`` states a dest the flag spelling
cannot carry, ``--flag:int=@WINDOW_DAYS`` takes its integer
default from the vocab module so the constant is stated once,
and a bare token is a positional
(``status:SEGMENT_STATUSES`` for a choice positional). The
terrain parser stated this language first; every spec group
now reads it from here instead of from a sibling area.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import Any

Leaf = tuple[str, str, Any, str]


def add_spec_argument(leaf: argparse.ArgumentParser, token: str, vocab: Any) -> None:
    """One spec token as an argument; choice names resolve in ``vocab``.

    Shared with the snowmaking parser so the spec language has one
    implementation instead of a copy per command group.
    """
    name, _, rest = token.partition(":")
    required = name.endswith("!")
    name = name.rstrip("!")
    name, _, dest = name.partition(">")
    kwargs: dict[str, Any] = {}
    if dest:
        kwargs["dest"] = dest
    if required and name.startswith("--"):
        kwargs["required"] = True
    for part in rest.split(":") if rest else ():
        if part == "int" or part.startswith("int="):
            kwargs["type"] = int
            if "=" in part:
                stated = part.split("=", 1)[1]
                from_vocab = stated.startswith("@")
                kwargs["default"] = getattr(vocab, stated[1:]) if from_vocab else int(stated)
        elif part == "flag":
            kwargs["action"] = "store_true"
        elif part.isupper():
            kwargs["choices"] = getattr(vocab, part)
        else:
            kwargs["default"] = part
    leaf.add_argument(name, **kwargs)


def add_spec_leaves(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
    leaves: tuple[Leaf, ...],
    vocab: Any,
) -> None:
    """Attach spec leaves to an existing subparsers action."""
    for leaf_name, leaf_help, handler, spec in leaves:
        leaf = sub.add_parser(leaf_name, help=leaf_help)
        for token in spec.split():
            add_spec_argument(leaf, token, vocab)
        leaf.set_defaults(handler=handler)


def spec_adder(
    name: str,
    help_text: str,
    leaves: tuple[Leaf, ...],
    vocab: Any,
) -> Callable[[argparse._SubParsersAction[argparse.ArgumentParser]], None]:
    """One spec group's adder, bound to its leaves and vocab.

    Every spec group states only its name, help, leaves, and
    vocab module; the dest is always ``<name>_command``, so
    that convention lives here instead of in every parser.
    """

    def add(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
        group = sub.add_parser(name, help=help_text)
        add_spec_leaves(group.add_subparsers(dest=f"{name}_command", required=True), leaves, vocab)

    return add

