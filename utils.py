import pandas as pd
import io


def items_to_dataframe(items: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(items)
    if df.empty:
        return df
    df["stock_status"] = df.apply(
        lambda r: "Out of stock" if r["qty"] == 0
        else ("Low stock" if r["qty"] <= r["threshold"] else "In stock"),
        axis=1,
    )
    return df


def get_low_stock_items(items: list[dict]) -> list[dict]:
    return [i for i in items if i["qty"] <= i["threshold"]]


def get_out_of_stock_items(items: list[dict]) -> list[dict]:
    return [i for i in items if i["qty"] == 0]


def inventory_value(items: list[dict]) -> float:
    return sum(i["qty"] * i["price"] for i in items)


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_csv(buf, index=False)
    return buf.getvalue()


def sales_to_dataframe(sales: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(sales)


def total_revenue(sales: list[dict]) -> float:
    return sum(s["total"] for s in sales)
