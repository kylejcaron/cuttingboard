import pytest

from cuttingboard import Metric


@pytest.mark.parametrize(
    ("formula", "tree"),
    [
        (None, "orders"),
        (" a / b ", ["/", "a", "b"]),
        ("(a - b) * 100", ["*", ["-", "a", "b"], 100]),
        ("a - b - c", ["-", ["-", "a", "b"], "c"]),
        ("-a + 1.5", ["+", ["-", 0, "a"], 1.5]),
        ("`orders.count` / `Revenue ($)`", ["/", "orders.count", "Revenue ($)"]),
        ("`a/b` - a", ["-", "a/b", "a"]),
        ("-`a b` * 2", ["*", ["-", 0, "a b"], 2]),
    ],
)
def test_formula_becomes_a_tree(formula, tree):
    assert Metric("orders", formula=formula).tree == tree


@pytest.mark.parametrize(
    "formula",
    [
        "",
        "a +",
        " + ".join(["a"] * 2000),
        "a * " + "1" * 400,
        "f(a)",
        "a.b",
        "a ** b",
        "a[0]",
        "`a",
        "`` + a",
        "`a``b`",
        "`a`.b",
        "_[0] + `a`",
        "'x'",
        "True",
        "a if b else c",
        "__import__('os')",
        "1 / 2",
        "a % b",
        "1e400 * a",
        3,
        # deep enough to overflow the parser's stack, which raises MemoryError
        "-" * 100_000 + "a",
    ],
)
def test_other_formulas_are_refused(formula):
    with pytest.raises(ValueError, match="formula"):
        Metric("m", formula=formula)


def test_a_plain_metric_is_its_own_component_whatever_its_name():
    metric = Metric("Revenue ($)")
    assert metric.tree == "Revenue ($)"
    assert metric.components == ["Revenue ($)"]


def test_components_are_the_columns_of_a_formula_in_order_of_first_use():
    assert Metric("m", formula="a / (a + b)").components == ["a", "b"]


def test_an_unknown_format_is_refused_naming_the_allowed_ones():
    with pytest.raises(ValueError, match="'number', 'percent', 'currency'"):
        Metric("m", format="euros")
