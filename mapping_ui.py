"""
Streamlit app — the human side of the automation.

Run with: streamlit run mapping_ui.py

Shows any files currently awaiting column mapping. Click one to claim it
and fill out the same mapping + row-filter form as the original manual
tool. On submit, saves configs/<file>.yaml and marks it done so nobody
else gets prompted for the same file.
"""
import yaml
import streamlit as st
import pandas as pd
from pathlib import Path

import pending
import processing

st.set_page_config(page_title="CSV Mapping Inbox", layout="centered")

with open("config.yaml") as f:
    CONFIG = yaml.safe_load(f)

INPUT_FOLDER = Path(CONFIG["input_folder"])
CONFIGS_FOLDER = Path(CONFIG["configs_folder"])
PENDING_FOLDER = Path(CONFIG.get("pending_folder", "./pending"))
CONFIGS_FOLDER.mkdir(parents=True, exist_ok=True)
PENDING_FOLDER.mkdir(parents=True, exist_ok=True)

TARGET_FIELDS = [
    "full name", "email", "company", "city", "state",
    "country", "phone", "linkedin url", "company website",
]
OPERATORS = ["is_empty", "is_not_empty", "equals", "not_equals",
             "contains", "greater_than", "less_than"]

# A simple stand-in for "who is this" until real auth exists.
# Swap for a login system later if multiple people share this deployment.
if "user_name" not in st.session_state:
    st.session_state.user_name = ""

st.title("CSV Mapping Inbox")

if not st.session_state.user_name:
    st.session_state.user_name = st.text_input("Your name (so claims are attributed to you)")
    if not st.session_state.user_name:
        st.stop()

# ── Deep link: ?file=leads.csv opens that file's form directly ─────────────
query_params = st.query_params
requested_file = query_params.get("file")


def render_mapping_form(filename, entry):
    file_path = INPUT_FOLDER / filename
    if not file_path.exists():
        st.error(f"Source file '{filename}' no longer exists in the input folder.")
        return

    df = processing.read_file(file_path)
    st.write(f"**{filename}** — {len(df)} rows, {len(df.columns)} columns")
    st.dataframe(df.head(5))

    st.subheader("1. Map columns")
    all_columns = df.columns.tolist()
    mapping = {}
    for target in TARGET_FIELDS:
        options = ["None"] + all_columns
        # try to preselect an exact/close name match to save clicks
        default_index = 0
        for i, col in enumerate(all_columns):
            if col.strip().lower() == target:
                default_index = i + 1
                break
        # key is namespaced per filename so switching files doesn't reuse
        # a stale selection from a previously-mapped file's column list
        selected = st.selectbox(f"Source column for '{target}'", options,
                                 index=default_index, key=f"map_{filename}_{target}")
        if selected != "None":
            mapping[selected] = target
    # for debug
    st.subheader("2. Row filters (optional)")
    st.caption("Add rules to delete or keep rows based on a column's value.")
    filter_rules_key = f"filter_rules_{filename}"
    if filter_rules_key not in st.session_state:
        st.session_state[filter_rules_key] = []

    with st.form(f"add_filter_form_{filename}", clear_on_submit=True):
        fcol1, fcol2, fcol3, fcol4 = st.columns(4)
        with fcol1:
            f_column = st.selectbox("Column", all_columns, key=f"new_filter_col_{filename}")
        with fcol2:
            f_operator = st.selectbox("Operator", OPERATORS, key=f"new_filter_op_{filename}")
        with fcol3:
            f_value = st.text_input("Value (if needed)", key=f"new_filter_val_{filename}")
        with fcol4:
            f_action = st.selectbox("Action", ["delete", "keep"], key=f"new_filter_action_{filename}")
        add_rule = st.form_submit_button("Add rule")
        if add_rule:
            st.session_state[filter_rules_key].append({
                "column": f_column, "operator": f_operator,
                "value": f_value or None, "action": f_action,
            })

    if st.session_state[filter_rules_key]:
        st.write("Current rules:")
        for i, rule in enumerate(st.session_state[filter_rules_key]):
            rcol1, rcol2 = st.columns([5, 1])
            with rcol1:
                st.code(f"{rule['action']} rows where {rule['column']} {rule['operator']} {rule['value'] or ''}")
            with rcol2:
                if st.button("Remove", key=f"remove_rule_{filename}_{i}"):
                    st.session_state[filter_rules_key].pop(i)
                    st.rerun()

    st.divider()
    if st.button("Save mapping and finish", type="primary"):
        if not mapping:
            st.warning("Map at least one column before saving.")
            return

        file_config = {
            "source_columns_at_setup": all_columns,
            "column_mapping": mapping,
            "row_filters": st.session_state[filter_rules_key],
        }
        config_path = CONFIGS_FOLDER / f"{filename}.yaml"
        config_path.write_text(yaml.dump(file_config, sort_keys=False))

        pending.complete(PENDING_FOLDER, filename, st.session_state.user_name)
        st.session_state[filter_rules_key] = []
        st.success(f"Saved. '{filename}' will be picked up on the next automation run.")
        st.balloons()


if requested_file:
    st.subheader(f"Mapping request: {requested_file}")
    entry = pending.get_status(PENDING_FOLDER, requested_file)

    if entry is None:
        st.info("No pending mapping request found for this file (it may already be processed).")
    else:
        # Streamlit reruns this whole script on every widget interaction
        # (selecting a dropdown, typing, etc.) — so pending.claim() must
        # only be called ONCE per file per session. If it ran on every
        # rerun, the second rerun would see the file's own now-"in_progress"
        # status and (without extra logic to recognize it's the same
        # claimant) treat it as someone else holding it, making the form
        # disappear the instant the user touched anything.
        claim_state_key = f"claim_result_{requested_file}"
        if claim_state_key not in st.session_state:
            success, _, message = pending.claim(
                PENDING_FOLDER, requested_file, st.session_state.user_name
            )
            st.session_state[claim_state_key] = (success, message)

        success, message = st.session_state[claim_state_key]
        if not success:
            st.warning(message)
        else:
            st.caption(message)
            render_mapping_form(requested_file, entry)

    if st.button("⟵ Back to inbox"):
        # Drop the cached claim result too, so reopening this file later
        # (a fresh visit, not a leftover mid-form rerun) re-checks status
        # from disk instead of trusting a stale in-session claim.
        st.session_state.pop(f"claim_result_{requested_file}", None)
        st.query_params.clear()
        st.rerun()

else:
    st.subheader("Files awaiting mapping")
    awaiting = pending.list_pending(PENDING_FOLDER, status_filter="awaiting_mapping")
    in_progress = pending.list_pending(PENDING_FOLDER, status_filter="in_progress")

    if not awaiting and not in_progress:
        st.info("Nothing waiting right now. New files dropped into the input folder will show up here.")

    for entry in awaiting:
        col1, col2 = st.columns([4, 1])
        with col1:
            st.write(f"📄 **{entry['file']}**")
        with col2:
            if st.button("Map it", key=f"open_{entry['file']}"):
                st.query_params["file"] = entry["file"]
                st.rerun()

    if in_progress:
        st.divider()
        st.caption("Currently being mapped by someone else:")
        for entry in in_progress:
            st.write(f"🔒 {entry['file']} — claimed by {entry['claimed_by']}")

    if st.button("Refresh"):
        st.rerun()
