from tests.fixtures.invariant_core.graph_mor_runtime import (
    EmbeddingArrowMethods,
    IsometryArrowMethods,
)


def embedding_linear_witness(arrow: EmbeddingArrowMethods) -> int:
    return arrow.linear_witness()


def isometry_linear_witness(arrow: IsometryArrowMethods) -> int:
    return arrow.linear_witness()


def isometry_injective_witness(arrow: IsometryArrowMethods) -> int:
    return arrow.injective_witness()
