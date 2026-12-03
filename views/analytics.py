"""Сценарий 8. Аналитика группы (преподаватель)."""
import math
import textwrap

import altair as alt
import streamlit as st

from src.results_store import list_targets, load_latest, to_analytics_params
from ui_common import call, concept_label, show_error, show_warnings, show_router_debug


def gap_chart(rows, threshold):
    """Горизонтальная диаграмма: названия концептов слева, доля студентов по оси X."""
    data = [{"label": textwrap.fill(f"{r['term']} ({r['concept_id']})", width=40),
             "term": r["term"],
             "ratio": r["gap_ratio"],
             "students": r["students_with_gap"]}
            for r in rows]

    y = alt.Y("label:N",
              sort=alt.EncodingSortField(field="ratio", op="max", order="descending"),
              title=None,
              axis=alt.Axis(labelAngle=0, labelLimit=320, labelFontSize=13,
                            labelExpr="split(datum.label, '\\n')"))
    x = alt.X("ratio:Q",
              title="Доля студентов с пробелом",
              scale=alt.Scale(domain=[0, 1]),
              axis=alt.Axis(format="%"))

    base = alt.Chart(alt.Data(values=data))
    bars = base.mark_bar(color="#0068c9").encode(
        y=y,
        x=x,
        tooltip=[alt.Tooltip("term:N", title="Концепт"),
                 alt.Tooltip("ratio:Q", title="Доля", format=".0%"),
                 alt.Tooltip("students:Q", title="Студентов с пробелом")])
    values = base.mark_text(align="left", dx=5, fontSize=13, color="gray").encode(
        y=y, x=x, text=alt.Text("ratio:Q", format=".0%"))
    line = alt.Chart(alt.Data(values=[{"threshold": threshold}])).mark_rule(
        color="#e03131", strokeDash=[6, 4], strokeWidth=2).encode(x="threshold:Q")

    return (bars + values + line).properties(height=max(150, 70 * len(data)))


st.title("Аналитика группы")
st.write("Показывает концепты, по которым доля студентов с пробелом не ниже порога. "
         "Данные берутся из результатов диагностики (сценарий 4): учитывается последняя попытка каждого студента.")

targets = list_targets()
if not targets:
    st.info("Результатов диагностики пока нет. Пройдите диагностику на странице «Диагностика».")
    st.stop()

target = st.selectbox("Целевой концепт", sorted(targets), format_func=lambda t: f"{concept_label(t)} — студентов: {targets[t]}")
threshold = st.slider(
    "Порог доли студентов с пробелом (θ)", 0.0, 1.0, 0.5, 0.05,
    help="Минимальная доля студентов группы с пробелом по концепту, при которой концепт считается проблемным. "
         "Например, 0.5 означает «пробел не менее чем у половины группы».")

records = load_latest(target)

# Пересчёт порога из доли в количество студентов
min_students = math.ceil(round(threshold * len(records), 6))
if min_students > 0:
    meaning = (f"Сейчас θ = {threshold:.2f} ({threshold:.0%}): концепт считается проблемным, "
               f"если пробел по нему есть минимум у {min_students} из {len(records)} студентов выборки.")
else:
    meaning = "Сейчас θ = 0: порог не отсеивает ни одного концепта."
st.info(meaning + "\n\nЧем **ниже** порог, тем больше концептов может попасть в список. "
        "Чем **выше** порог, тем вероятнее в нём останутся только самые массовые пробелы.")

resp = call("analytics", to_analytics_params(records, threshold))

if resp["status"] == "error":
    show_error(resp)
else:
    show_warnings(resp)
    rows = resp["data"]
    summary = (resp.get("explanation") or {}).get("summary", "")
    c1, c2 = st.columns(2)
    c1.metric("Студентов в выборке", len(records))
    c2.metric("Проблемных концептов", len(rows),
              help="Концепты, у которых доля студентов с пробелом не ниже порога θ.")
    if rows:
        st.dataframe(
            [{"Концепт": r["term"], "Идентификатор": r["concept_id"], "Раздел": r["topic_id"],
              "Доля студентов с пробелом": r["gap_ratio"], "Студентов с пробелом": r["students_with_gap"]}
             for r in rows],
            column_config={"Концепт": st.column_config.TextColumn(width="large")},
            hide_index=True, use_container_width=True)
        st.subheader("Доля студентов с пробелом по концептам")
        st.altair_chart(gap_chart(rows, threshold), use_container_width=True)
        st.caption("Красная пунктирная линия — выбранный порог θ.")
        st.caption(summary)
    else:
        st.success(summary or "Групповых пробелов выше порога не выявлено.")
    with st.expander("Студенты в выборке"):
        st.table([{"Студент": r["student"], "Время": r["time"], "Пробелов": len(r["gaps"])} for r in records])
show_router_debug(resp)
