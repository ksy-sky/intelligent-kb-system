"""Общие функции интерфейса. Меняет только владелец каркаса."""
import re
from typing import List, Optional

import streamlit as st

from main import KB_FILES
from src.kb_loader import KnowledgeBaseLoader
from src.solver_router import SolverRouter


@st.cache_resource(show_spinner="Загрузка базы знаний...")
def get_router() -> SolverRouter:
    """БЗ и роутер создаются один раз на запуск приложения, а не при каждом клике."""
    loader = KnowledgeBaseLoader(KB_FILES)
    loader.load()
    return SolverRouter(loader)


def call(action: str, params: Optional[dict] = None) -> dict:
    """Единая точка вызова решателей из интерфейса."""
    return get_router().handle_request({"action": action, "params": params or {}})


ROLE_TEACHER = "Преподаватель"
DEF_PREVIEW = 90   # длина определения в выпадающем списке преподавателя


def is_teacher() -> bool:
    """Роль выбирается в боковой панели (app.py, key="role")."""
    return st.session_state.get("role") == ROLE_TEACHER


def _source(concept: dict) -> str:
    return "практикум" if str(concept.get("topic_id", "")).startswith("L") else "лекции"


def _term_suffix(concept_id: str) -> str:
    """Пометка для понятий, названия которых повторяются.

    Совпадает термин в теории и практикуме -> «(лекции)» / «(практикум)»;
    если и источник одинаков (два раздела практикума) -> «(практикум, L02)».
    Для уникальных терминов — пустая строка.
    """
    loader = get_router().loader
    c = loader.concepts_by_id.get(concept_id, {})
    same = loader.concepts_by_term.get(str(c.get("term", "")).lower(), [])
    if len(same) < 2:
        return ""
    src = _source(c)
    if sum(1 for x in same if _source(x) == src) > 1:
        return f' ({src}, {c.get("topic_id", "")})'
    return f" ({src})"


def concept_label(concept_id: str) -> str:
    """Студент: «термин» (+ «(лекции)»/«(практикум)» при совпадении названий).
    Преподаватель: «термин [ID]»."""
    c = get_router().loader.concepts_by_id.get(concept_id, {})
    term = c.get("term", "?")
    if is_teacher():
        return f"{term} [{concept_id}]{_term_suffix(concept_id)}"
    return f"{term}{_term_suffix(concept_id)}"


def strip_ids(text: str) -> str:
    """Для студента убирает из текста решателя метки « [C071]» / « [CL056]»; у понятий с одинаковым
    названием вместо ID подставляется «(лекции)» / «(практикум)». Преподавателю текст не меняется."""
    if is_teacher() or not text:
        return text
    return re.sub(r" \[(C(?:L)?\d+)\]", lambda m: _term_suffix(m.group(1)), text)


def concept_option_label(concept_id: str) -> str:
    """Подпись в выпадающем списке: у преподавателя дополнительно начало определения."""
    label = concept_label(concept_id)
    if is_teacher():
        d = " ".join(str(get_router().loader.concepts_by_id.get(concept_id, {}).get("definition", "")).split())
        if d:
            label += " — " + (d if len(d) <= DEF_PREVIEW else d[:DEF_PREVIEW].rstrip() + "…")
    return label


def concept_options() -> List[str]:
    """Все concept_id, отсортированные по термину."""
    by_id = get_router().loader.concepts_by_id
    return sorted(by_id, key=lambda i: by_id[i].get("term", "").lower())


def _role_widget_key(key: str) -> str:
    """Ключ виджета с учётом роли и перенос выбора при смене роли.

    Подписи в списке зависят от роли (с ID или без). Чтобы после переключения роли выбранные понятия
    сразу показывались в новом формате и выбор не терялся, у каждой роли свой ключ виджета, а выбор
    хранится отдельно (по concept_id) и копируется в виджет новой роли.
    """
    ss = st.session_state
    wkey = f"{key}__{'teacher' if is_teacher() else 'student'}"
    role = "teacher" if is_teacher() else "student"
    if ss.get(f"{key}__last_role") != role:
        if f"{key}__value" in ss:
            ss[wkey] = ss[f"{key}__value"]
        ss[f"{key}__last_role"] = role
    return wkey


def concept_picker(label: str, key: str, index: int = 0) -> str:
    """Выпадающий список с поиском вместо ручного ввода ID. Возвращает concept_id."""
    wkey = _role_widget_key(key)
    extra = {} if wkey in st.session_state else {"index": index}
    value = st.selectbox(label, concept_options(), key=wkey, format_func=concept_option_label, **extra)
    st.session_state[f"{key}__value"] = value
    return value


def concept_multipicker(label: str, key: str, default: Optional[List[str]] = None) -> List[str]:
    wkey = _role_widget_key(key)
    extra = {} if wkey in st.session_state else {"default": default or []}
    value = st.multiselect(label, concept_options(), key=wkey, format_func=concept_option_label, **extra)
    st.session_state[f"{key}__value"] = value
    return value


def show_error(resp: dict) -> None:
    """Единый вывод ошибки роутера (status == 'error')."""
    err = resp["error"]
    st.error(f'{err["message"]}  (код: `{err["code"]}`)')
    details = err.get("details")
    if isinstance(details, dict):
        if details.get("similar"):
            st.info("Возможно, вы имели в виду: " + ", ".join(details["similar"]))
        if details.get("candidates"):
            st.info("Уточните концепт: " + ", ".join(concept_label(c["concept_id"]) for c in details["candidates"]))
    elif details:
        with st.expander("Подробности"):
            st.code(str(details))


def show_warnings(resp: dict) -> None:
    for w in resp.get("metadata", {}).get("warnings", []):
        st.warning(w)


def show_router_debug(resp: dict) -> None:
    """Ответ роутера целиком: status, explanation, elapsed_ms. Удобно для скриншотов в п. 3.7.
    Содержит служебные идентификаторы, поэтому показывается только преподавателю."""
    if not is_teacher():
        return
    with st.expander("Ответ роутера (для отладки и демонстрации)"):
        st.caption(f'Время решения: {resp.get("metadata", {}).get("elapsed_ms")} мс')
        st.json(resp, expanded=False)