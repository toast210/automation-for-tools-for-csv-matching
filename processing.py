"""
Core CSV/Excel cleaning logic — same rules as the Streamlit app,
minus the UI, so it can run headless from the watcher.
"""
import pandas as pd
from pathlib import Path


def read_file(path):
    """Read a CSV or Excel file into a DataFrame, with encoding fallback for CSVs."""
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(path)

    try:
        return pd.read_csv(path, encoding="utf-8", on_bad_lines="skip", sep=",")
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="latin1", on_bad_lines="skip", sep=",")


def apply_column_mapping(df, mapping):
    """
    mapping: {source_column_name: target_field_name}
    Renames matched columns and drops everything not in the mapping.
    """
    existing_mapping = {src: tgt for src, tgt in mapping.items() if src in df.columns}
    missing = [src for src in mapping if src not in df.columns]
    if missing:
        print(f"  [warn] expected source columns not found, skipping: {missing}")

    df = df.rename(columns=existing_mapping)
    keep_columns = list(existing_mapping.values())
    return df[keep_columns]


def _build_mask(df, column, operator, value):
    col_data = df[column]
    if operator == "is_empty":
        return col_data.isna() | (col_data.astype(str).str.strip() == "")
    elif operator == "is_not_empty":
        return ~(col_data.isna() | (col_data.astype(str).str.strip() == ""))
    elif operator == "equals":
        return col_data.astype(str) == str(value)
    elif operator == "not_equals":
        return col_data.astype(str) != str(value)
    elif operator == "contains":
        return col_data.astype(str).str.contains(str(value), case=False, na=False)
    elif operator == "greater_than":
        return pd.to_numeric(col_data, errors="coerce") > pd.to_numeric(value, errors="coerce")
    elif operator == "less_than":
        return pd.to_numeric(col_data, errors="coerce") < pd.to_numeric(value, errors="coerce")
    else:
        raise ValueError(f"Unknown operator: {operator}")


def apply_row_filters(df, filters):
    """
    filters: list of {column, operator, value (optional), action: "delete"|"keep"}
    Applied in order; each filter operates on the result of the previous one.
    """
    for rule in filters:
        column = rule["column"]
        if column not in df.columns:
            print(f"  [warn] filter column '{column}' not present after mapping, skipping rule")
            continue

        mask = _build_mask(df, column, rule["operator"], rule.get("value"))
        before = len(df)
        if rule["action"] == "delete":
            df = df[~mask]
        elif rule["action"] == "keep":
            df = df[mask]
        else:
            raise ValueError(f"Unknown action: {rule['action']}")
        print(f"  [filter] {column} {rule['operator']} {rule.get('value', '')} "
              f"({rule['action']}): {before} -> {len(df)} rows")
    return df


def apply_facebook_template(df):
    """Expects standard field names already in place: full name, phone, city, state, country."""
    df = df.copy()
    if "full name" not in df.columns:
        print("  [warn] 'full name' column missing, cannot build Facebook template")
        return None

    df["fn"] = df["full name"].apply(lambda x: x.split(" ")[0] if pd.notna(x) else "")
    df["ln"] = df["full name"].apply(
        lambda x: " ".join(x.split(" ")[1:]) if pd.notna(x) and len(x.split(" ")) > 1 else ""
    )
    df = df.rename(columns={"city": "ct", "state": "st"})

    facebook_columns = ["fn", "ln", "phone", "ct", "st", "country"]
    available = [c for c in facebook_columns if c in df.columns]
    missing = [c for c in facebook_columns if c not in df.columns]
    if missing:
        print(f"  [warn] facebook template missing columns, leaving out: {missing}")

    return df[available]


def process_dataframe(df, file_config):
    """Apply column mapping then row filters, per that file's saved config."""
    df = apply_column_mapping(df, file_config["column_mapping"])
    df = apply_row_filters(df, file_config.get("row_filters", []))
    return df
