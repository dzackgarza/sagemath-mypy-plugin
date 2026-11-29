"""Consumer whose categories take a base ring.

`PointedModules(R)` needs its base ring, so it has no nullary constructor.
Sage's `Category_over_base.an_instance()` supplies the sample object
(`PointedModules(QQ)`), which is how category discovery builds it.
The two explicit field and integral samples are separate selected instances,
not discovery roots.
"""

from __future__ import annotations

from importlib import import_module
from typing import Protocol, cast

import_module("sage.all")
from sage.categories.category import Category
from sage.categories.category_types import Category_over_base_ring
from sage.categories.modules import Modules
from sage.categories.monoids import Monoids
from sage.categories.algebra_functor import AlgebrasCategory
from sage.categories.category_singleton import Category_singleton
from sage.categories.category_with_axiom import CategoryWithAxiom_over_base_ring
from sage.rings.integer_ring import ZZ


class _PointedModuleParent(Protocol):
    def zero(self) -> object: ...


class LocalCategoryOverBaseRing(Category_over_base_ring):
    """Local wrapper base for categories over a base ring."""


class PointedModules(LocalCategoryOverBaseRing):
    """Modules over the base ring with a chosen base point."""

    def super_categories(self) -> list[Category]:
        return [Modules(self.base_ring())]

    class ParentMethods:
        def base_point(self) -> object:
            return cast(_PointedModuleParent, self).zero()

    class FiniteDimensional(CategoryWithAxiom_over_base_ring):
        """An axiom over a category that takes a base ring."""

        class ParentMethods:
            def is_finite_dimensional_pointed(self) -> bool:
                return True


class PointedMonoids(Category_singleton):
    """Monoids with a chosen base point; its algebras are a construction."""

    def super_categories(self) -> list[Category]:
        return [Monoids()]

    class Algebras(AlgebrasCategory):
        """Algebras of pointed monoids over a base ring: a construction category."""


class LeftPointedModules(LocalCategoryOverBaseRing):
    def super_categories(self) -> list[Category]:
        return [PointedModules(self.base_ring())]


    class ParentMethods:
        def left_point(self) -> str:
            return "left"


class RightPointedModules(LocalCategoryOverBaseRing):
    def super_categories(self) -> list[Category]:
        return [PointedModules(self.base_ring())]


    class ParentMethods:
        def right_point(self) -> str:
            return "right"


class TwoSidedPointedModules(LocalCategoryOverBaseRing):
    """The order of the two immediate supercategories depends on the ring.

    So `TwoSidedPointedModules(QQ).parent_class` and
    `TwoSidedPointedModules(ZZ).parent_class` share a name and differ in the
    order of the same providers.
    """

    def super_categories(self) -> list[Category]:
        ring = self.base_ring()
        left, right = LeftPointedModules(ring), RightPointedModules(ring)
        return [left, right] if ring.is_field() else [right, left]

    class ParentMethods:
        def sides(self) -> int:
            return 2


class IntegralTwoSidedPointedModules(LocalCategoryOverBaseRing):
    """Sampled over the integers, so discovery also builds the integral order."""

    @classmethod
    def an_instance(cls) -> IntegralTwoSidedPointedModules:
        return cls(ZZ)

    def super_categories(self) -> list[Category]:
        return [TwoSidedPointedModules(self.base_ring())]

FieldTwoSidedSample = TwoSidedPointedModules.an_instance()
IntegralTwoSidedSample = TwoSidedPointedModules(ZZ)
