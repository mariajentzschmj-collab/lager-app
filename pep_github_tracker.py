import streamlit as st
import pandas as pd
from datetime import datetime, date


def _calc_clock_hours(row, deduct_break=False):
    """Считает часы смены по времени прихода (time_in) и ухода (time_out)."""
    t_in_str = row.get("time_in")
    t_out_str = row.get("time_out")
    if t_in_str and t_out_str:
        try:
            t_in = datetime.strptime(str(t_in_str).strip()[:5], "%H:%M")
            t_out = datetime.strptime(str(t_out_str).strip()[:5], "%H:%M")
            if t_out > t_in:
                hours = (t_out - t_in).total_seconds() / 3600.0
                if deduct_break and hours > 6.0:
                    hours -= 0.75
                return round(max(0.0, hours), 2)
        except Exception:
            pass
    try:
        return round(float(row.get("total_hours") or 0.0), 2)
    except Exception:
        return 0.0


def init_time_tracker_widget(supabase_client, github_file_path=None):
    """
    Универсальный модуль: читает график с GitHub и выводит виджет Zeiterfassung внизу страницы.
    Имя файла для текущего месяца формируется автоматически!
    """
    if not github_file_path:
        current_date = datetime.now()
        github_file_path = f"pep {current_date.strftime('%m.%Y')}.xlsx"

    try:
        if github_file_path.endswith(".csv"):
            pep_df = pd.read_csv(github_file_path)
        else:
            pep_df = pd.read_excel(github_file_path)
    except Exception:
        pep_df = None

    st.markdown("---")
    st.markdown("### ⏱️ Zeiterfassung & Arbeitszeitkontrolle")

    current_user = (
        st.session_state.get("user_name")
        or st.session_state.get("user_fullname")
        or st.session_state.get("username")
        or st.session_state.get("view_emp_selectbox")
        or "Unbekannt"
    )

    today = date.today()
    col1, col2 = st.columns(2)

    with col1:
        st.write(f"**Mitarbeiter:** {current_user}")
        st.write(f"**Datum:** {today.strftime('%d.%m.%Y')}")

        existing_record = None
        try:
            res = (
                supabase_client.table("time_tracking")
                .select("*")
                .eq("employee_name", current_user)
                .eq("work_date", str(today))
                .execute()
            )
            if res.data:
                existing_record = res.data[0]
        except Exception as e:
            st.error(f"Fehler beim Laden der Zeiterfassungsdaten: {e}")

        default_in = (
            datetime.strptime(existing_record["time_in"][:5], "%H:%M").time()
            if existing_record and existing_record.get("time_in")
            else datetime.now().time()
        )
        default_out = (
            datetime.strptime(existing_record["time_out"][:5], "%H:%M").time()
            if existing_record and existing_record.get("time_out")
            else datetime.now().time()
        )

        t_in = st.time_input("Kommenszeit:", value=default_in, key="tt_in")
        t_out = st.time_input("Gehenszeit:", value=default_out, key="tt_out")

        deduct_break = st.checkbox("Pause abziehen (45 Minuten)", value=False, key="tt_break")

        if st.button("💾 Arbeitszeit speichern", type="primary", key="tt_save"):
            datetime_in = datetime.combine(today, t_in)
            datetime_out = datetime.combine(today, t_out)

            if datetime_out > datetime_in:
                duration_hours = (datetime_out - datetime_in).total_seconds() / 3600.0
                if deduct_break and duration_hours > 6.0:
                    duration_hours -= 0.75
                duration_hours = round(max(0.0, duration_hours), 2)
            else:
                duration_hours = 0.0

            data_to_save = {
                "employee_name": current_user,
                "work_date": str(today),
                "time_in": t_in.strftime("%H:%M"),
                "time_out": t_out.strftime("%H:%M"),
                "total_hours": duration_hours,
            }

            try:
                if existing_record:
                    supabase_client.table("time_tracking").update(data_to_save).eq(
                        "id", existing_record["id"]
                    ).execute()
                else:
                    supabase_client.table("time_tracking").insert(data_to_save).execute()
                st.success(f"Erfolgreich gespeichert: {duration_hours} Std. für heute!")
                st.rerun()
            except Exception as err:
                st.error(f"Fehler beim Speichern: {err}")

    with col2:
        st.write("📊 **Monatsübersicht (Aktueller Monat)**")
        current_month_str = today.strftime("%Y-%m")

        soll_st = st.number_input(
            "Soll St (Planstunden):",
            min_value=0.0,
            max_value=400.0,
            value=float(st.session_state.get("tt_soll_st", 0.0)),
            step=0.5,
            key="tt_soll_st",
        )

        try:
            res_month = (
                supabase_client.table("time_tracking")
                .select("*")
                .eq("employee_name", current_user)
                .gte("work_date", f"{current_month_str}-01")
                .execute()
            )

            if res_month.data:
                df_month = pd.DataFrame(res_month.data)
                # Считаем часы из внесённого времени прихода и ухода
                df_month["berechnete_std"] = df_month.apply(
                    lambda r: _calc_clock_hours(r, deduct_break=deduct_break), axis=1
                )
                total_worked_hours = round(float(df_month["berechnete_std"].sum()), 2)
                diff_soll_st = round(total_worked_hours - float(soll_st), 2)
                days_worked = len(df_month)

                st.metric("Geleistete Stunden in diesem Monat", f"{total_worked_hours:.2f} Std.")
                st.metric("Soll St", f"{float(soll_st):.2f} Std.")
                st.metric(
                    "Differenz (Ist - Soll St)",
                    f"{diff_soll_st:+.2f} Std.",
                    delta=f"{diff_soll_st:+.2f} Std.",
                )
                st.metric("Gearbeitete Tage", f"{days_worked}")

                st.dataframe(
                    df_month[["work_date", "time_in", "time_out", "berechnete_std"]].rename(
                        columns={
                            "work_date": "Datum",
                            "time_in": "Kommen",
                            "time_out": "Gehen",
                            "berechnete_std": "Stunden (Kommen/Gehen)",
                        }
                    ),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                diff_soll_st = round(0.0 - float(soll_st), 2)
                st.metric("Geleistete Stunden in diesem Monat", "0.00 Std.")
                st.metric("Soll St", f"{float(soll_st):.2f} Std.")
                st.metric("Differenz (Ist - Soll St)", f"{diff_soll_st:+.2f} Std.")
                st.info("Bislang keine Einträge in diesem Monat vorhanden.")
        except Exception as e:
            st.error(f"Monatsbericht konnte nicht geladen werden: {e}")

    return pep_df
