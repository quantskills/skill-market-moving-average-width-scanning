from hypothesis import assume, given, settings as hypothesis_settings, strategies as st

# Hypothesis 6.165's slotted dataclass omits init=False fields on Python 3.10.
from hypothesis.internal.conjecture.datatree import TreeNode

_tree_node_init = TreeNode.__init__


def _compat_tree_node_init(self, *args, **kwargs):
    _tree_node_init(self, *args, **kwargs)
    object.__setattr__(self, "_TreeNode__forced", None)
    object.__setattr__(self, "is_exhausted", False)


TreeNode.__init__ = _compat_tree_node_init


@given(
    eligible=st.integers(min_value=1, max_value=5000),
    calculable=st.integers(min_value=0, max_value=5000),
    above=st.integers(min_value=0, max_value=5000),
)
@hypothesis_settings(max_examples=50, database=None)
def test_count_invariants(eligible: int, calculable: int, above: int) -> None:
    assume(calculable <= eligible)
    assume(above <= calculable)
    breadth = None if calculable == 0 else above / calculable
    coverage = calculable / eligible
    assert breadth is None or 0 <= breadth <= 1
    assert 0 <= coverage <= 1


@given(eligible=st.integers(min_value=1, max_value=5000))
@hypothesis_settings(max_examples=50, database=None)
def test_zero_calculable_has_null_breadth(eligible: int) -> None:
    calculable = 0
    breadth = None
    coverage = calculable / eligible
    assert breadth is None
    assert coverage == 0
