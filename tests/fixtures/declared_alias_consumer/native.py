"""A native alias whose target role is inherited, as in projected stubs."""

from typing import TypeAlias

from typing_extensions import TypeVar

from .roles import AliasCategory


class InheritedCategory(AliasCategory):
    pass


T = TypeVar("T", default=int)
NativeRole: TypeAlias = InheritedCategory.ParentMethods[T]
