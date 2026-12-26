"""The chart picker follows simple rules: number, line, bar or table."""
import pandas as pd

from charts.picker import pick_chart


def test_single_number_gives_number_card():
    chart = pick_chart(pd.DataFrame({"total_revenue": [12345.5]}))
    assert chart["type"] == "number"
    assert chart["figure"] is not None


def test_month_and_value_gives_line():
    df = pd.DataFrame({"month": ["2025-01", "2025-02", "2025-03"], "revenue": [10.0, 20.0, 15.0]})
    assert pick_chart(df)["type"] == "line"


def test_month_city_value_gives_multi_line():
    df = pd.DataFrame({"month": ["2025-01", "2025-01", "2025-02", "2025-02"],
                       "city": ["Lahore", "Karachi", "Lahore", "Karachi"], "revenue": [1, 2, 3, 4]})
    chart = pick_chart(df)
    assert chart["type"] == "line"
    assert len(chart["figure"].data) == 2  # one line per city


def test_category_and_value_gives_sorted_bar():
    df = pd.DataFrame({"city": ["Lahore", "Karachi", "Peshawar"], "revenue": [5.0, 9.0, 1.0]})
    chart = pick_chart(df)
    assert chart["type"] == "bar"
    assert list(chart["figure"].data[0].x) == ["Karachi", "Lahore", "Peshawar"]  # descending


def test_too_many_categories_gives_table():
    df = pd.DataFrame({"name": [f"p{i}" for i in range(31)], "value": range(31)})
    assert pick_chart(df)["type"] == "table"


def test_text_only_gives_table():
    df = pd.DataFrame({"store_name": ["A", "B"], "city": ["Lahore", "Karachi"]})
    assert pick_chart(df) == {"type": "table", "figure": None}


def test_empty_gives_table():
    assert pick_chart(pd.DataFrame())["type"] == "table"
    assert pick_chart(None)["type"] == "table"
