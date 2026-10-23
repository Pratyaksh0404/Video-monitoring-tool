"""
saas/test_permissions.py
──────────────────────────
Real tests, not illustrative examples — this file is run directly
(`python3 test_permissions.py`) and every assertion either passes or the
script exits non-zero. No database, no mocking: permissions.py is pure
Python, so these are the real thing.

Scenario reproduced exactly as described: Novtek -> ICICI org admin ->
Rajasthan state admin -> Jaipur city admin -> 3 branch managers under
Jaipur, plus a second state (Gujarat) to prove cross-branch isolation.
"""

import unittest
from permissions import (
    UserScope, can_view_org_unit, can_create_org_unit, can_create_user,
    is_subtree_of, visible_org_unit_prefix,
)

ICICI = "icici-org-id"
OTHER_BANK = "other-bank-org-id"

# Paths mirror what would actually be stored in org_units.path
RAJASTHAN = "icici.rajasthan"
JAIPUR = "icici.rajasthan.jaipur"
BRANCH_1 = "icici.rajasthan.jaipur.branch_1"
BRANCH_2 = "icici.rajasthan.jaipur.branch_2"
BRANCH_3 = "icici.rajasthan.jaipur.branch_3"
GUJARAT = "icici.gujarat"
AHMEDABAD_BRANCH = "icici.gujarat.ahmedabad.branch_9"


class TestSubtreeContainment(unittest.TestCase):
    def test_self_is_subtree_of_self(self):
        self.assertTrue(is_subtree_of(JAIPUR, JAIPUR))

    def test_branch_is_subtree_of_city(self):
        self.assertTrue(is_subtree_of(BRANCH_1, JAIPUR))

    def test_branch_is_subtree_of_state(self):
        self.assertTrue(is_subtree_of(BRANCH_1, RAJASTHAN))

    def test_different_state_is_not_subtree(self):
        self.assertFalse(is_subtree_of(AHMEDABAD_BRANCH, RAJASTHAN))

    def test_prefix_collision_does_not_false_positive(self):
        # "icici.rajasthan2" must NOT be treated as inside "icici.rajasthan"
        # just because the string starts with it — this is exactly the bug
        # class that broke the old snapshot filename parser in the current
        # NoviSentra codebase. The dot-boundary check in is_subtree_of is
        # what prevents that here.
        self.assertFalse(is_subtree_of("icici.rajasthan2.jaipur", RAJASTHAN))


class TestNovtekSuperAdmin(unittest.TestCase):
    def setUp(self):
        self.novtek = UserScope(
            user_id="novtek-1", is_novtek_super_admin=True,
            organization_id=None, org_unit_path=None, is_admin=True,
        )

    def test_sees_every_tenant(self):
        self.assertTrue(can_view_org_unit(self.novtek, ICICI, BRANCH_1))
        self.assertTrue(can_view_org_unit(self.novtek, OTHER_BANK, "other.branch"))

    def test_can_create_top_level_org_admin_for_any_tenant(self):
        self.assertTrue(can_create_user(self.novtek, ICICI, None, new_user_is_admin=True))

    def test_visible_prefix_is_unrestricted(self):
        self.assertIsNone(visible_org_unit_prefix(self.novtek))


class TestOrgWideAdmin(unittest.TestCase):
    """The ICICI head-office account — org_unit_path=None within their own org."""

    def setUp(self):
        self.icici_head = UserScope(
            user_id="icici-head-1", is_novtek_super_admin=False,
            organization_id=ICICI, org_unit_path=None, is_admin=True,
        )

    def test_sees_everything_in_own_org(self):
        self.assertTrue(can_view_org_unit(self.icici_head, ICICI, BRANCH_1))
        self.assertTrue(can_view_org_unit(self.icici_head, ICICI, AHMEDABAD_BRANCH))

    def test_cannot_see_other_tenant(self):
        self.assertFalse(can_view_org_unit(self.icici_head, OTHER_BANK, "other.branch"))

    def test_can_create_state_admin(self):
        self.assertTrue(can_create_user(self.icici_head, ICICI, RAJASTHAN, new_user_is_admin=True))

    def test_cannot_mint_a_second_org_wide_admin(self):
        # target_org_unit_path=None would mean "another org-head" — denied.
        self.assertFalse(can_create_user(self.icici_head, ICICI, None, new_user_is_admin=True))

    def test_cannot_create_user_in_different_tenant(self):
        self.assertFalse(can_create_user(self.icici_head, OTHER_BANK, "other.branch", new_user_is_admin=False))


class TestStateAdmin(unittest.TestCase):
    """Rajasthan state admin — should see Rajasthan and everything under it, nothing else."""

    def setUp(self):
        self.rajasthan_admin = UserScope(
            user_id="raj-admin-1", is_novtek_super_admin=False,
            organization_id=ICICI, org_unit_path=RAJASTHAN, is_admin=True,
        )

    def test_sees_own_state(self):
        self.assertTrue(can_view_org_unit(self.rajasthan_admin, ICICI, RAJASTHAN))

    def test_sees_city_and_branches_under_own_state(self):
        self.assertTrue(can_view_org_unit(self.rajasthan_admin, ICICI, JAIPUR))
        self.assertTrue(can_view_org_unit(self.rajasthan_admin, ICICI, BRANCH_1))

    def test_cannot_see_other_state(self):
        self.assertFalse(can_view_org_unit(self.rajasthan_admin, ICICI, GUJARAT))
        self.assertFalse(can_view_org_unit(self.rajasthan_admin, ICICI, AHMEDABAD_BRANCH))

    def test_can_create_city_admin_under_own_state(self):
        self.assertTrue(can_create_user(self.rajasthan_admin, ICICI, JAIPUR, new_user_is_admin=True))

    def test_cannot_create_user_in_other_state(self):
        self.assertFalse(can_create_user(self.rajasthan_admin, ICICI, GUJARAT, new_user_is_admin=True))

    def test_cannot_create_a_peer_state_admin(self):
        # Same node as themselves + is_admin=True is a peer, not a subordinate.
        self.assertFalse(can_create_user(self.rajasthan_admin, ICICI, RAJASTHAN, new_user_is_admin=True))

    def test_can_add_an_operator_at_own_node(self):
        # Same node but NOT an admin — allowed (e.g. a viewer account at
        # the state level itself).
        self.assertTrue(can_create_user(self.rajasthan_admin, ICICI, RAJASTHAN, new_user_is_admin=False))

    def test_can_create_new_district_under_own_state(self):
        self.assertTrue(can_create_org_unit(self.rajasthan_admin, ICICI, parent_path=RAJASTHAN))

    def test_cannot_create_unit_under_other_state(self):
        self.assertFalse(can_create_org_unit(self.rajasthan_admin, ICICI, parent_path=GUJARAT))


class TestBranchManager(unittest.TestCase):
    """The leaf of the tree — should see exactly one branch, nothing else, and
    critically must not be able to create ANY sub-accounts below themselves
    beyond a same-node operator."""

    def setUp(self):
        self.branch_1_mgr = UserScope(
            user_id="branch-1-mgr", is_novtek_super_admin=False,
            organization_id=ICICI, org_unit_path=BRANCH_1, is_admin=True,
        )

    def test_sees_own_branch_only(self):
        self.assertTrue(can_view_org_unit(self.branch_1_mgr, ICICI, BRANCH_1))

    def test_cannot_see_sibling_branch(self):
        self.assertFalse(can_view_org_unit(self.branch_1_mgr, ICICI, BRANCH_2))
        self.assertFalse(can_view_org_unit(self.branch_1_mgr, ICICI, BRANCH_3))

    def test_cannot_see_own_city_or_state(self):
        # Visibility only goes DOWN the tree, never up past your own node.
        self.assertFalse(can_view_org_unit(self.branch_1_mgr, ICICI, JAIPUR))
        self.assertFalse(can_view_org_unit(self.branch_1_mgr, ICICI, RAJASTHAN))

    def test_can_add_an_operator_at_own_branch(self):
        self.assertTrue(can_create_user(self.branch_1_mgr, ICICI, BRANCH_1, new_user_is_admin=False))

    def test_cannot_create_another_branch_manager_elsewhere(self):
        self.assertFalse(can_create_user(self.branch_1_mgr, ICICI, BRANCH_2, new_user_is_admin=True))

    def test_cannot_create_a_peer_branch_manager_at_own_branch(self):
        self.assertFalse(can_create_user(self.branch_1_mgr, ICICI, BRANCH_1, new_user_is_admin=True))


class TestOperator(unittest.TestCase):
    """A pure view-only dashboard user — must never be able to create anyone,
    at any level, even inside their own node."""

    def setUp(self):
        self.operator = UserScope(
            user_id="teller-1", is_novtek_super_admin=False,
            organization_id=ICICI, org_unit_path=BRANCH_1, is_admin=False,
        )

    def test_can_still_view_own_scope(self):
        self.assertTrue(can_view_org_unit(self.operator, ICICI, BRANCH_1))

    def test_cannot_create_anyone(self):
        self.assertFalse(can_create_user(self.operator, ICICI, BRANCH_1, new_user_is_admin=False))

    def test_cannot_create_org_unit(self):
        self.assertFalse(can_create_org_unit(self.operator, ICICI, parent_path=BRANCH_1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
