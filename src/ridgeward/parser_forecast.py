"""Argument definitions for the avalanche forecast command group."""

from __future__ import annotations

from ridgeward import handlers_forecast as h
from ridgeward import vocab
from ridgeward.parser_spec import Leaf, spec_adder

_LEAVES: tuple[Leaf, ...] = (
    ("region-add", "add a forecast region", h.cmd_region_add, "code --name! --zone --notes"),
    (
        "region-list",
        "list forecast regions",
        h.cmd_region_list,
        "--status:FORECAST_REGION_STATUSES",
    ),
    (
        "region-status",
        "activate or suspend a region",
        h.cmd_region_status,
        "code status:FORECAST_REGION_STATUSES",
    ),
    (
        "add",
        "draft a forecast bulletin",
        h.cmd_bulletin_add,
        "code --region! --author! --valid-from! --valid-until! --headline --summary "
        "--no-problem --from>clone_from --notes",
    ),
    (
        "list",
        "list bulletins, newest window first",
        h.cmd_bulletin_list,
        "--region --status:BULLETIN_STATUSES",
    ),
    ("show", "one bulletin with ratings, problems, evidence", h.cmd_bulletin_show, "code"),
    (
        "update",
        "edit a draft or in-review bulletin",
        h.cmd_bulletin_update,
        "code --headline --summary --no-problem --valid-from --valid-until --author",
    ),
    (
        "advance",
        "submit, send back, withdraw, or expire",
        h.cmd_bulletin_advance,
        "code status:BULLETIN_STATUSES",
    ),
    ("publish", "publish after independent review", h.cmd_bulletin_publish, "code --reviewer!"),
    (
        "supersede",
        "replace a published bulletin",
        h.cmd_bulletin_supersede,
        "code --with>with_bulletin! --reviewer!",
    ),
    (
        "rating-set",
        "rate danger for one elevation band",
        h.cmd_rating_set,
        "code --band!:ELEVATION_BANDS --level!:int --trend:steady:DANGER_TRENDS --rationale",
    ),
    (
        "problem-add",
        "name an avalanche problem",
        h.cmd_problem_add,
        "code --type!:AVALANCHE_PROBLEM_TYPES --aspects! --elevation-min-m!:int "
        "--elevation-max-m!:int --likelihood!:PROBLEM_LIKELIHOODS --size!:int --advice!",
    ),
    ("problem-remove", "remove a named problem", h.cmd_problem_remove, "code problem_id:int"),
    (
        "evidence-add",
        "cite snowpack or weather evidence",
        h.cmd_evidence_add,
        "code --kind!:EVIDENCE_KINDS --summary! --observed-at! --source",
    ),
    (
        "current",
        "live bulletin for a region; exits 1 when stale",
        h.cmd_forecast_current,
        "--region! --at --public:flag",
    ),
    ("matrix", "region by elevation-band danger matrix", h.cmd_forecast_matrix, "--at"),
    ("problem-summary", "problem mix across live bulletins", h.cmd_problem_summary, "--at"),
    ("stale", "active regions with no live bulletin; exits 1", h.cmd_forecast_stale, "--at"),
    ("diff", "what changed between two bulletins", h.cmd_forecast_diff, "old new"),
    ("expire", "sweep published bulletins past validity to expired", h.cmd_forecast_expire, "--at"),
    (
        "problem-trends",
        "problem mix trend over a window",
        h.cmd_problem_trends,
        "--at --days:int=30 --region",
    ),
    (
        "danger-trends",
        "danger movement per band",
        h.cmd_danger_trends,
        "--at --days:int=30 --region",
    ),
)

add_forecast_commands = spec_adder(
    "forecast",
    "avalanche forecast bulletins and danger ratings",
    _LEAVES,
    vocab,
)
