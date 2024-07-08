"""Shared record plumbing for domain modules, in three layers.

``records_core`` holds the primitives (identifiers, row shapes,
fetch-by-code, transition checks), ``records_queries`` the query
mechanics (inserts, filtered lists, getter factories), and
``records_updates`` the audited write mechanics (status moves,
field corrections). This module re-exports every name so domain
modules keep one namespace; their literal SQL and rules stay local.
"""

from __future__ import annotations

from ridgeward.records_core import Connection as Connection
from ridgeward.records_core import Row as Row
from ridgeward.records_core import dict_list as dict_list
from ridgeward.records_core import dict_value as dict_value
from ridgeward.records_core import ensure_code_available as ensure_code_available
from ridgeward.records_core import fetch_by_code as fetch_by_code
from ridgeward.records_core import field_tuple as field_tuple
from ridgeward.records_core import int_dict as int_dict
from ridgeward.records_core import int_field as int_field
from ridgeward.records_core import record_id as record_id
from ridgeward.records_core import require_identifier as require_identifier
from ridgeward.records_core import require_status as require_status
from ridgeward.records_core import require_transition as require_transition
from ridgeward.records_core import row_dict as row_dict
from ridgeward.records_core import row_mapper as row_mapper
from ridgeward.records_core import row_totals as row_totals
from ridgeward.records_core import set_value as set_value
from ridgeward.records_queries import code_getter as code_getter
from ridgeward.records_queries import filtered_rows as filtered_rows
from ridgeward.records_queries import id_filter as id_filter
from ridgeward.records_queries import insert as insert
from ridgeward.records_queries import list_rows as list_rows
from ridgeward.records_updates import append_note as append_note
from ridgeward.records_updates import apply_status as apply_status
from ridgeward.records_updates import apply_updates as apply_updates
from ridgeward.records_updates import audited_update as audited_update
from ridgeward.records_updates import require_status_change as require_status_change
from ridgeward.records_updates import status_guard as status_guard
from ridgeward.records_updates import status_setter as status_setter
