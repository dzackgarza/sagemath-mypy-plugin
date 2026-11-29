from __future__ import annotations

from typing import assert_type, override

from sage.categories.category import Category
from sage.categories.covariant_functorial_construction import (
    FunctorialConstructionCategory,
)
from sage.categories.modules import Modules
from sage.structure.parent import Parent

from tests.fixtures.invariant_core.local_wrapper import LocalCategoryBase


class Issue2Root(LocalCategoryBase):
    @override
    def super_categories(self) -> list[Category]:
        return []

    def root_category_surface(self) -> int:
        return 3

    class ParentMethods:
        def source_backed_parent_method(self) -> int:
            return 1

    class SubcategoryMethods:
        def BoundSubcategory(self) -> Category:
            return self

        def category_self_argument(self) -> Category:
            return FunctorialConstructionCategory.category_of(self)

        def category_self_attribute(self) -> Category:
            return self.base_category()

        def category_specific_self_attribute(self) -> int:
            return self.root_category_surface()


class Issue2Child(LocalCategoryBase):
    @override
    def super_categories(self) -> list[Category]:
        return [Issue2Root()]

    class ParentMethods:
        @override
        def source_backed_parent_method(self) -> int:
            return 2

        def parent_self_surface(self) -> Category:
            return self.category()

        def parent_self_delegate(self) -> Parent:
            return self.an_element().parent()

        def classcall_private_keyword_surface(self, base_ring: Parent) -> Category:
            return Modules(base_ring, dispatch=False)

    class SubcategoryMethods:
        def category_self_attribute_child(self) -> Category:
            return self.base_category()


def uses_projected_subcategory_method(category: Issue2Root) -> Category:
    return category.BoundSubcategory()


class RootAssignedParentMethods:
    def assigned_parent_method(self) -> int:
        return 1


class RefinedAssignedParentMethods:
    def refined_parent_method(self) -> int:
        return 2


class Issue2AssignedRoot(LocalCategoryBase):
    @override
    def super_categories(self) -> list[Category]:
        return []

    ParentMethods: type[RootAssignedParentMethods] = RootAssignedParentMethods


class Issue2AssignedChild(Issue2AssignedRoot):
    @override
    def super_categories(self) -> list[Category]:
        return [Issue2AssignedRoot()]

    ParentMethods = RefinedAssignedParentMethods


class DeclaredReceiverOverride(LocalCategoryBase):
    @override
    def super_categories(self) -> list[Category]:
        return []

    class ParentMethods:
        def an_element(self) -> int:
            return 7


def declared_receiver_override_value(
    parent: DeclaredReceiverOverride.ParentMethods,
) -> int:
    return assert_type(parent.an_element(), int)


class InheritedReceiverOverride(LocalCategoryBase):
    @override
    def super_categories(self) -> list[Category]:
        return [DeclaredReceiverOverride()]

    class ParentMethods:
        def receiver_only_value(self) -> Category:
            return self.category()


def inherited_receiver_override_value(
    parent: InheritedReceiverOverride.ParentMethods,
) -> int:
    return assert_type(parent.an_element(), int)


class ReceiverCategoryOverride(LocalCategoryBase):
    @override
    def super_categories(self) -> list[Category]:
        return []

    class ParentMethods:
        def category(self) -> ReceiverCategoryOverride:
            return ReceiverCategoryOverride()


class FixtureRing(Parent):
    pass


class ReceiverRingOverride(LocalCategoryBase):
    @override
    def super_categories(self) -> list[Category]:
        return []

    class ParentMethods:
        def base_ring(self) -> FixtureRing:
            return FixtureRing()


class JoinedReceiverOverride(LocalCategoryBase):
    @override
    def super_categories(self) -> list[Category]:
        return [ReceiverRingOverride(), ReceiverCategoryOverride()]

    class ParentMethods:
        def joined_value(self) -> int:
            return 2


def joined_receiver_override_value(
    parent: JoinedReceiverOverride.ParentMethods,
) -> tuple[ReceiverCategoryOverride, FixtureRing]:
    return (
        assert_type(parent.category(), ReceiverCategoryOverride),
        assert_type(parent.base_ring(), FixtureRing),
    )
