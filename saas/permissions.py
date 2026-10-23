"""
saas/permissions.py
────────────────────
Core access-control rules for the NoviSentra multi-tenant hierarchy.

Deliberately written as PURE functions — no database session, no Flask
request, nothing. Every function here takes plain values (paths, booleans,
IDs already fetched) and returns a plain answer. This means:

  1. The single most security-critical part of the whole system can be
     unit-tested completely in isolation (see test_permissions.py — no
     database, no mocking, just plain asserts).
  2. The exact same functions are usable from the future Flask API layer,
     from a batch/reporting job, or from a CLI admin tool, without any of
     them needing to know how the data got fetched.

The org hierarchy is represented here as dotted path strings, e.g.:
    "icici.rajasthan.jaipur.branch_147"
This mirrors exactly how Postgres ltree stores org_units.path — in
production these strings ARE the ltree values (converted via str()). The
subtree-containment check below (`is_subtree_of`) is the same relationship
Postgres' `<@` ltree operator expresses; it is reimplemented here in plain
Python specifically so it can be tested without a live database.
"""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class UserScope:
    """
    Everything a permission check needs to know about the acting user.
    Built once (from the users + org_units tables) at the start of a
    request and passed around — never re-derived mid-request.
    """
    user_id: str
    is_novtek_super_admin: bool   # organization_id IS NULL in the DB
    organization_id: Optional[str]
    org_unit_path: Optional[str]  # None only for a Novtek super-admin, or
                                   # an organization's top-level org admin
                                   # who sits above every unit in their org
    is_admin: bool                # can this user create org_units/users?


def is_subtree_of(candidate_path: str, root_path: str) -> bool:
    """
    True if `candidate_path` is root_path itself or anywhere underneath it.
    "icici.rajasthan.jaipur.branch_147" is a subtree of "icici.rajasthan".
    "icici.gujarat.ahmedabad" is NOT a subtree of "icici.rajasthan".

    Mirrors Postgres' ltree `<@` operator exactly — this is what makes the
    Python version here a faithful, testable stand-in for the real query.
    """
    if candidate_path == root_path:
        return True
    return candidate_path.startswith(root_path + ".")


def can_view_org_unit(scope: UserScope, target_organization_id: str,
                       target_path: str) -> bool:
    """
    Can this user see data (alerts/snapshots/cameras) belonging to the
    given org_unit? This is the single check that every dashboard/API
    query must apply before returning any row.
    """
    if scope.is_novtek_super_admin:
        return True   # Novtek sees every tenant, unrestricted.

    if scope.organization_id != target_organization_id:
        return False  # Different tenant entirely — always denied.

    if scope.org_unit_path is None:
        return True   # This user is the org-wide admin for this tenant.

    return is_subtree_of(target_path, scope.org_unit_path)


def can_create_org_unit(scope: UserScope, target_organization_id: str,
                         parent_path: Optional[str]) -> bool:
    """
    Can this user create a NEW org_unit as a child of `parent_path`
    (None = a top-level unit directly under the organization root)?

    Rule: only admins can create units at all, and only inside their own
    visible subtree (or, for the org-wide admin, anywhere in their org).
    An operator (is_admin=False) can never create anything, at any level.
    """
    if not scope.is_admin and not scope.is_novtek_super_admin:
        return False

    if scope.is_novtek_super_admin:
        return True  # Novtek can bootstrap structure for any tenant.

    if scope.organization_id != target_organization_id:
        return False

    if scope.org_unit_path is None:
        return True  # Org-wide admin: any unit in their own org is fair game.

    if parent_path is None:
        return False  # Not the org-wide admin, so can't create a top-level unit.

    return is_subtree_of(parent_path, scope.org_unit_path)


def can_create_user(scope: UserScope, target_organization_id: str,
                     target_org_unit_path: Optional[str],
                     new_user_is_admin: bool) -> bool:
    """
    Can this user create a new login scoped to `target_org_unit_path`?

    This is the rule that makes the whole delegation chain safe: a branch
    manager cannot create another branch manager somewhere else, a state
    admin cannot reach into a different state, and nobody can create a
    user at or above their own level — only strictly below it in the tree.
    """
    if not scope.is_admin and not scope.is_novtek_super_admin:
        return False  # Operators can never create anyone.

    if scope.is_novtek_super_admin:
        # Novtek can create the top-level org admin for any tenant (that's
        # target_org_unit_path=None), or reach anywhere inside any tenant.
        return True

    if scope.organization_id != target_organization_id:
        return False  # Can never create a user in a different tenant.

    if scope.org_unit_path is None:
        # Org-wide admin: can create anyone anywhere in their own org,
        # EXCEPT another org-wide admin (target_org_unit_path must be set —
        # a real node, not None) to prevent silently minting a peer admin.
        return target_org_unit_path is not None

    if target_org_unit_path is None:
        return False  # Nobody below the org-wide admin can create one.

    if target_org_unit_path == scope.org_unit_path:
        # Creating another user at your OWN node is allowed (e.g. a branch
        # manager adding a second operator at the same branch), but that
        # new user must not be an admin — otherwise it's a same-level peer,
        # which only the level above is allowed to create.
        return not new_user_is_admin

    return is_subtree_of(target_org_unit_path, scope.org_unit_path)


def visible_org_unit_prefix(scope: UserScope) -> Optional[str]:
    """
    Returns the ltree path prefix this user's queries should be scoped to,
    for building the actual database query (`WHERE path <@ prefix` in
    Postgres, or `WHERE path = prefix OR path LIKE prefix || '.%'` in the
    SQLite test fallback). None means "no restriction" — only valid for a
    Novtek super-admin or an org-wide admin scoped by organization_id alone.
    """
    if scope.is_novtek_super_admin:
        return None
    return scope.org_unit_path  # None here means "whole organization"
