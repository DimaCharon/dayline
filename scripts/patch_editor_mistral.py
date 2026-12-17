#!/usr/bin/env python3
"""DAYLINE: universal widget appearance editor + Mistral AI schedule photo import.

Run AFTER scripts/patch_widgets.py from the repository root.
Adds:
  1. Per-instance widget styling for all 8 widget types: font family, style,
     size, color, letter spacing, gravity (position), visibility, background
     color, photo background and padding — with a full editor UI in the app.
  2. Mistral AI: send a photo of a schedule, the model reads it and fills the
     lessons into the selected day / the whole week.
"""
from pathlib import Path
import json
import urllib.request

PROJECT = Path("dayline-android-project")
JAVA = PROJECT / "app/src/main/java/ru/charon/dayline"
WIDGETS = JAVA / "widgets"
RES = PROJECT / "app/src/main/res"
ASSETS = PROJECT / "app/src/main/assets"


def replace_once(text: str, old: str, new: str, where: str) -> str:
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{where}: expected 1 occurrence, found {count}: {old[:90]!r}")
    return text.replace(old, new, 1)


# --------------------------------------------------------------------------- #
# 1. Fonts
# --------------------------------------------------------------------------- #
SYSTEM_FONTS = [
    ("sans", "Roboto", "sans-serif"),
    ("condensed", "Roboto Condensed", "sans-serif-condensed"),
    ("light", "Roboto Light", "sans-serif-light"),
    ("medium", "Roboto Medium", "sans-serif-medium"),
    ("black", "Roboto Black", "sans-serif-black"),
    ("mono", "Моноширинный", "monospace"),
    ("serif", "Serif", "serif"),
]

BUNDLED_FONTS = [
    {
        "id": "montserrat",
        "label": "Montserrat",
        "files": {
            "regular": "https://raw.githubusercontent.com/JulietaUla/Montserrat/master/fonts/ttf/Montserrat-Regular.ttf",
            "bold": "https://raw.githubusercontent.com/JulietaUla/Montserrat/master/fonts/ttf/Montserrat-Bold.ttf",
            "italic": "https://raw.githubusercontent.com/JulietaUla/Montserrat/master/fonts/ttf/Montserrat-Italic.ttf",
            "bolditalic": "https://raw.githubusercontent.com/JulietaUla/Montserrat/master/fonts/ttf/Montserrat-BoldItalic.ttf",
        },
    },
    {
        "id": "jetbrains",
        "label": "JetBrains Mono",
        "files": {
            "regular": "https://raw.githubusercontent.com/JetBrains/JetBrainsMono/master/fonts/ttf/JetBrainsMono-Regular.ttf",
            "bold": "https://raw.githubusercontent.com/JetBrains/JetBrainsMono/master/fonts/ttf/JetBrainsMono-Bold.ttf",
            "italic": "https://raw.githubusercontent.com/JetBrains/JetBrainsMono/master/fonts/ttf/JetBrainsMono-Italic.ttf",
            "bolditalic": "https://raw.githubusercontent.com/JetBrains/JetBrainsMono/master/fonts/ttf/JetBrainsMono-BoldItalic.ttf",
        },
    },
]

WEIGHT_TAG = {"regular": "normal", "bold": "bold", "italic": "italic", "bolditalic": "bold|italic"}


def download_fonts():
    """Fetch bundled fonts into res/font (for widgets) and assets/fonts (preview)."""
    available = []
    res_font = RES / "font"
    assets_font = ASSETS / "fonts"
    for family in BUNDLED_FONTS:
        got = {}
        for weight, url in family["files"].items():
            try:
                with urllib.request.urlopen(url, timeout=25) as response:
                    data = response.read()
                if len(data) < 8000 or data[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf"):
                    continue
                res_font.mkdir(parents=True, exist_ok=True)
                (res_font / f"{family['id']}_{weight}.ttf").write_bytes(data)
                assets_font.mkdir(parents=True, exist_ok=True)
                (assets_font / f"{family['id']}-{weight}.ttf").write_bytes(data)
                got[weight] = True
            except Exception:
                pass
        if got.get("regular"):
            # Family XML with whatever weights we managed to fetch.
            entries = []
            for weight in ("regular", "bold", "italic", "bolditalic"):
                if got.get(weight):
                    # In font-family XML: fontStyle is only normal|italic, weight carries bold.
                    style = "italic" if weight in ("italic", "bolditalic") else "normal"
                    weight_attr = "700" if weight in ("bold", "bolditalic") else "400"
                    entries.append(
                        f'    <font android:fontStyle="{style}" android:fontWeight="{weight_attr}" '
                        f'android:font="@font/{family["id"]}_{weight}" />'
                    )
            family_xml = (
                '<?xml version="1.0" encoding="utf-8"?>\n'
                '<font-family xmlns:android="http://schemas.android.com/apk/res/android">\n'
                + "\n".join(entries)
                + "\n</font-family>\n"
            )
            (res_font / f"{family['id']}_family.xml").write_text(family_xml, encoding="utf-8")
            available.append((family["id"], family["label"], f"@font/{family['id']}_family", True))
            print(f"  fonts: {family['label']} ({len(got)} files)")
        else:
            print(f"  fonts: {family['label']} unavailable, skipped")
    return available


# --------------------------------------------------------------------------- #
# 2. Shared data: types, roles, default styles, editor defaults
# --------------------------------------------------------------------------- #
# role -> default typeface style straight from the layout (b = bold, n = normal)
ROLE_STYLE = {
    "now_next": {"brand": "b", "status": "b", "label_current": "b", "current": "b",
                 "current_meta": "n", "label_next": "b", "next": "b", "next_meta": "n"},
    "next_lesson": {"caption": "b", "subject": "b", "room": "n", "time": "b", "timer": "n", "state": "b"},
    "compact": {"caption": "b", "subject": "b", "room": "n", "state": "b", "time": "b", "timer": "n"},
    "timer": {"brand": "b", "caption": "b", "timer": "b", "details": "b", "time": "n"},
    "today": {"title": "b", "time": "b", "name": "b", "room": "n", "empty": "n"},
    "week": {"title": "b", "day": "n"},
    "notes": {"title": "b", "note": "n", "empty": "n"},
    "summary": {"title": "b", "value": "b", "label": "n"},
}

# Java registry: type -> role -> view ids (must match layouts exactly)
JAVA_ROLES = """
        role("now_next", "brand", R.id.widget_brand);
        role("now_next", "status", R.id.widget_status);
        role("now_next", "label_current", R.id.widget_label_current);
        role("now_next", "current", R.id.widget_current);
        role("now_next", "current_meta", R.id.widget_current_meta);
        role("now_next", "label_next", R.id.widget_label_next);
        role("now_next", "next", R.id.widget_next);
        role("now_next", "next_meta", R.id.widget_next_meta);

        role("next_lesson", "caption", R.id.widget_caption);
        role("next_lesson", "subject", R.id.widget_subject);
        role("next_lesson", "room", R.id.widget_room);
        role("next_lesson", "time", R.id.widget_start);
        role("next_lesson", "timer", R.id.widget_chronometer, R.id.widget_timer_fallback);
        role("next_lesson", "state", R.id.widget_state);

        role("compact", "caption", R.id.widget_caption);
        role("compact", "subject", R.id.widget_subject);
        role("compact", "room", R.id.widget_room);
        role("compact", "state", R.id.widget_state);
        role("compact", "time", R.id.widget_start);
        role("compact", "timer", R.id.widget_chronometer, R.id.widget_timer_fallback);

        role("timer", "brand", R.id.widget_brand);
        role("timer", "caption", R.id.widget_caption);
        role("timer", "timer", R.id.widget_chronometer, R.id.widget_timer_fallback);
        role("timer", "details", R.id.widget_details);
        role("timer", "time", R.id.widget_time);

        role("today", "title", R.id.widget_title);
        role("today", "time", R.id.row1_time, R.id.row2_time, R.id.row3_time, R.id.row4_time);
        role("today", "name", R.id.row1_name, R.id.row2_name, R.id.row3_name, R.id.row4_name);
        role("today", "room", R.id.row1_room, R.id.row2_room, R.id.row3_room, R.id.row4_room);
        role("today", "empty", R.id.widget_empty);

        role("week", "title", R.id.widget_title);
        role("week", "day", R.id.week_mon, R.id.week_tue, R.id.week_wed, R.id.week_thu,
                R.id.week_fri, R.id.week_sat, R.id.week_sun);

        role("notes", "title", R.id.widget_title);
        role("notes", "note", R.id.note1, R.id.note2, R.id.note3, R.id.note4);
        role("notes", "empty", R.id.widget_empty);

        role("summary", "title", R.id.widget_title);
        role("summary", "value", R.id.widget_lessons, R.id.widget_duration,
                R.id.widget_breaks, R.id.widget_first_last);
        role("summary", "label", R.id.widget_unit1, R.id.widget_unit2, R.id.widget_unit3, R.id.widget_unit4);
"""


def element_default(color, size, ls=0, gv="top"):
    return {"color": color, "size": size, "show": True, "gh": "left", "gv": gv,
            "ls": ls, "font": "inherit", "style": "inherit"}


WE_TYPES = {
    "next_lesson": {"label": "Следующий урок", "roles": [
        ["caption", "Заголовок"], ["subject", "Предмет"], ["room", "Кабинет"],
        ["time", "Время"], ["timer", "Таймер"], ["state", "Строка состояния"]]},
    "compact": {"label": "Компактный 2×1", "roles": [
        ["caption", "Заголовок"], ["subject", "Предмет"], ["room", "Кабинет"],
        ["state", "Статус"], ["time", "Время"], ["timer", "Таймер"]]},
    "now_next": {"label": "Сейчас и следующий", "roles": [
        ["brand", "Бренд"], ["status", "Статус"], ["label_current", "Подпись «текущий»"],
        ["current", "Текущий урок"], ["current_meta", "Мета текущего"],
        ["label_next", "Подпись «следующий»"], ["next", "Следующий урок"], ["next_meta", "Мета следующего"]]},
    "timer": {"label": "Таймер урока", "roles": [
        ["brand", "Бренд"], ["caption", "Заголовок"], ["timer", "Таймер"],
        ["details", "Детали"], ["time", "Подпись времени"]]},
    "today": {"label": "Расписание на сегодня", "roles": [
        ["title", "Заголовок"], ["time", "Время"], ["name", "Названия"],
        ["room", "Кабинеты"], ["empty", "Подпись внизу"]]},
    "week": {"label": "Неделя", "roles": [["title", "Заголовок"], ["day", "Дни недели"]]},
    "notes": {"label": "Заметки", "roles": [
        ["title", "Заголовок"], ["note", "Заметки"], ["empty", "Подпись внизу"]]},
    "summary": {"label": "Сводка дня", "roles": [
        ["title", "Заголовок"], ["value", "Числа"], ["label", "Подписи"]]},
}
WE_ORDER = ["next_lesson", "compact", "now_next", "timer", "today", "week", "notes", "summary"]

WE_DEFAULTS = {
    "now_next": {"padding": 12, "bg": "#FDFEFC", "font": "default", "style": "inherit",
                 "photoOpacity": 0.85, "elements": {
                     "brand": element_default("#9AA493", 9, 0.16),
                     "status": element_default("#829174", 9),
                     "label_current": element_default("#A0A99B", 8),
                     "current": element_default("#354035", 14),
                     "current_meta": element_default("#929D8D", 9),
                     "label_next": element_default("#A0A99B", 8),
                     "next": element_default("#354035", 14),
                     "next_meta": element_default("#929D8D", 9)}},
    "next_lesson": {"padding": 13, "bg": "#FDFEFC", "font": "default", "style": "inherit",
                    "photoOpacity": 0.85, "elements": {
                        "caption": element_default("#98A28F", 9, 0.13),
                        "subject": element_default("#354035", 17),
                        "room": element_default("#909B8A", 10),
                        "time": element_default("#52624A", 21),
                        "timer": element_default("#89957F", 10),
                        "state": element_default("#A0A99B", 8)}},
    "compact": {"padding": 6, "bg": "#F5F7F1", "font": "default", "style": "inherit",
                "photoOpacity": 0.85, "elements": {
                    "caption": element_default("#849080", 7, 0.05),
                    "subject": element_default("#354035", 12),
                    "room": element_default("#849080", 8),
                    "state": element_default("#849080", 7),
                    "time": element_default("#718568", 10),
                    "timer": element_default("#849080", 9)}},
    "timer": {"padding": 15, "bg": "#FDFEFC", "font": "default", "style": "inherit",
              "photoOpacity": 0.85, "elements": {
                  "brand": element_default("#A0A99B", 9, 0.13),
                  "caption": element_default("#7E8F70", 9),
                  "timer": element_default("#354035", 36),
                  "details": element_default("#485344", 13),
                  "time": element_default("#9AA493", 10)}},
    "today": {"padding": 13, "bg": "#FDFEFC", "font": "default", "style": "inherit",
              "photoOpacity": 0.85, "elements": {
                  "title": element_default("#8D9985", 9, 0.13),
                  "time": element_default("#89957F", 10),
                  "name": element_default("#354035", 12),
                  "room": element_default("#9AA493", 9),
                  "empty": element_default("#9AA493", 9)}},
    "week": {"padding": 14, "bg": "#FDFEFC", "font": "default", "style": "inherit",
             "photoOpacity": 0.85, "elements": {
                 "title": element_default("#8D9985", 9, 0.13),
                 "day": element_default("#354035", 11, 0, "center")}},
    "notes": {"padding": 13, "bg": "#FDFEFC", "font": "default", "style": "inherit",
              "photoOpacity": 0.85, "elements": {
                  "title": element_default("#8D9985", 9, 0.13),
                  "note": element_default("#4D5849", 10, 0, "center"),
                  "empty": element_default("#A2AA9D", 8)}},
    "summary": {"padding": 13, "bg": "#FDFEFC", "font": "default", "style": "inherit",
                "photoOpacity": 0.85, "elements": {
                    "title": element_default("#8D9985", 9, 0.13),
                    "value": element_default("#354035", 17),
                    "label": element_default("#8D9985", 9)}},
}


# --------------------------------------------------------------------------- #
# 3. Layouts: wrap into FrameLayout with a photo layer, add missing ids
# --------------------------------------------------------------------------- #
def wrap_layout(inner: str, orientation: str, padding: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<FrameLayout xmlns:android="http://schemas.android.com/apk/res/android"\n'
        '    android:id="@+id/widget_root" android:layout_width="match_parent" android:layout_height="match_parent"\n'
        '    android:background="@drawable/widget_card_bg" android:clipToOutline="true">\n'
        '    <ImageView android:id="@+id/widget_background" android:layout_width="match_parent"\n'
        '        android:layout_height="match_parent" android:scaleType="centerCrop" android:visibility="gone" />\n'
        f'    <LinearLayout android:id="@+id/widget_content" android:layout_width="match_parent"\n'
        f'        android:layout_height="match_parent" android:orientation="{orientation}" android:padding="{padding}">\n'
        f'{inner}\n'
        '    </LinearLayout>\n'
        '</FrameLayout>\n'
    )


LAYOUTS = {
    "widget_now_next.xml": wrap_layout("""        <LinearLayout android:layout_width="match_parent" android:layout_height="wrap_content"
            android:gravity="center_vertical">
            <TextView android:id="@+id/widget_brand" android:layout_width="0dp" android:layout_height="wrap_content"
                android:layout_weight="1" android:text="DAYLINE" android:textColor="#9AA493" android:textSize="9sp"
                android:letterSpacing="0.16" android:textStyle="bold" />
            <TextView android:id="@+id/widget_status" android:layout_width="wrap_content" android:layout_height="wrap_content"
                android:text="СЕЙЧАС" android:textColor="#829174" android:textSize="9sp" android:textStyle="bold" />
        </LinearLayout>
        <LinearLayout android:layout_width="match_parent" android:layout_height="0dp" android:layout_weight="1"
            android:orientation="horizontal" android:gravity="center_vertical" android:paddingTop="4dp">
            <LinearLayout android:layout_width="0dp" android:layout_height="wrap_content" android:layout_weight="1"
                android:orientation="vertical">
                <TextView android:id="@+id/widget_label_current" android:layout_width="wrap_content"
                    android:layout_height="wrap_content" android:text="ТЕКУЩИЙ УРОК" android:textColor="#A0A99B"
                    android:textSize="8sp" android:textStyle="bold" />
                <TextView android:id="@+id/widget_current" android:layout_width="match_parent"
                    android:layout_height="wrap_content" android:text="Свободно" android:textColor="#354035"
                    android:textSize="14sp" android:textStyle="bold" android:maxLines="1" android:ellipsize="end"
                    android:paddingTop="3dp" />
                <TextView android:id="@+id/widget_current_meta" android:layout_width="match_parent"
                    android:layout_height="wrap_content" android:text="Добавь уроки" android:textColor="#929D8D"
                    android:textSize="9sp" android:maxLines="1" android:ellipsize="end" />
            </LinearLayout>
            <View android:layout_width="1dp" android:layout_height="match_parent"
                android:layout_marginHorizontal="10dp" android:background="#E9EDE6" />
            <LinearLayout android:layout_width="0dp" android:layout_height="wrap_content" android:layout_weight="1"
                android:orientation="vertical">
                <TextView android:id="@+id/widget_label_next" android:layout_width="wrap_content"
                    android:layout_height="wrap_content" android:text="СЛЕДУЮЩИЙ" android:textColor="#A0A99B"
                    android:textSize="8sp" android:textStyle="bold" />
                <TextView android:id="@+id/widget_next" android:layout_width="match_parent"
                    android:layout_height="wrap_content" android:text="Нет урока" android:textColor="#354035"
                    android:textSize="14sp" android:textStyle="bold" android:maxLines="1" android:ellipsize="end"
                    android:paddingTop="3dp" />
                <TextView android:id="@+id/widget_next_meta" android:layout_width="match_parent"
                    android:layout_height="wrap_content" android:text="—" android:textColor="#929D8D"
                    android:textSize="9sp" android:maxLines="1" android:ellipsize="end" />
            </LinearLayout>
        </LinearLayout>""", "vertical", "12dp"),

    "widget_next_lesson.xml": wrap_layout("""        <TextView android:id="@+id/widget_caption" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="СЛЕДУЮЩИЙ УРОК" android:textColor="#98A28F"
            android:textSize="9sp" android:textStyle="bold" android:letterSpacing="0.13" />
        <LinearLayout android:layout_width="match_parent" android:layout_height="0dp" android:layout_weight="1"
            android:gravity="center_vertical" android:orientation="horizontal">
            <LinearLayout android:layout_width="0dp" android:layout_height="wrap_content" android:layout_weight="1"
                android:orientation="vertical">
                <TextView android:id="@+id/widget_subject" android:layout_width="match_parent"
                    android:layout_height="wrap_content" android:text="Русский" android:textColor="#354035"
                    android:textSize="17sp" android:textStyle="bold" android:maxLines="1" android:ellipsize="end" />
                <TextView android:id="@+id/widget_room" android:layout_width="match_parent"
                    android:layout_height="wrap_content" android:text="кабинет 38" android:textColor="#909B8A"
                    android:textSize="10sp" android:maxLines="1" android:ellipsize="end" android:paddingTop="3dp" />
            </LinearLayout>
            <LinearLayout android:layout_width="wrap_content" android:layout_height="wrap_content"
                android:orientation="vertical" android:gravity="end">
                <TextView android:id="@+id/widget_start" android:layout_width="wrap_content"
                    android:layout_height="wrap_content" android:text="10:25" android:textColor="#52624A"
                    android:textSize="21sp" android:textStyle="bold" />
                <Chronometer android:id="@+id/widget_chronometer" android:layout_width="wrap_content"
                    android:layout_height="wrap_content" android:format="%s" android:textColor="#89957F"
                    android:textSize="10sp" android:visibility="gone" />
                <TextView android:id="@+id/widget_timer_fallback" android:layout_width="wrap_content"
                    android:layout_height="wrap_content" android:text="через 12 мин" android:textColor="#89957F"
                    android:textSize="10sp" />
            </LinearLayout>
        </LinearLayout>
        <TextView android:id="@+id/widget_state" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="НАЧАЛО В 10:25" android:textColor="#A0A99B"
            android:textSize="8sp" android:textStyle="bold" />""", "vertical", "13dp"),

    "widget_timer.xml": wrap_layout("""        <TextView android:id="@+id/widget_brand" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="DAYLINE · LIVE" android:textColor="#A0A99B"
            android:textSize="9sp" android:textStyle="bold" android:letterSpacing="0.13" />
        <TextView android:id="@+id/widget_caption" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="ДО КОНЦА ПЕРЕМЕНЫ" android:textColor="#7E8F70"
            android:textSize="9sp" android:textStyle="bold" android:paddingTop="12dp" />
        <Chronometer android:id="@+id/widget_chronometer" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:format="%s" android:textColor="#354035"
            android:textSize="36sp" android:textStyle="bold" android:paddingTop="3dp" android:visibility="gone" />
        <TextView android:id="@+id/widget_timer_fallback" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="12:00" android:textColor="#354035"
            android:textSize="36sp" android:textStyle="bold" android:paddingTop="3dp" />
        <View android:layout_width="match_parent" android:layout_height="1dp" android:background="#E9EDE6"
            android:layout_marginTop="7dp" android:layout_marginBottom="8dp" />
        <TextView android:id="@+id/widget_details" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="Следующий урок · Русский" android:textColor="#485344"
            android:textSize="13sp" android:textStyle="bold" android:maxLines="2" android:ellipsize="end" />
        <TextView android:id="@+id/widget_time" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="Кабинет 38 · 10:25" android:textColor="#9AA493"
            android:textSize="10sp" android:paddingTop="3dp" />""", "vertical", "15dp"),

    "widget_today.xml": wrap_layout("""        <TextView android:id="@+id/widget_title" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="СЕГОДНЯ · 6 УРОКОВ" android:textColor="#8D9985"
            android:textSize="9sp" android:textStyle="bold" android:letterSpacing="0.13" android:paddingBottom="6dp" />
        <LinearLayout android:id="@+id/row1" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:gravity="center_vertical" android:orientation="horizontal">
            <TextView android:id="@+id/row1_time" android:layout_width="45dp" android:layout_height="wrap_content"
                android:text="08:30" android:textColor="#89957F" android:textSize="10sp" android:textStyle="bold" />
            <TextView android:id="@+id/row1_name" android:layout_width="0dp" android:layout_height="wrap_content"
                android:layout_weight="1" android:text="Математика" android:textColor="#354035" android:textSize="12sp"
                android:textStyle="bold" android:maxLines="1" android:ellipsize="end" />
            <TextView android:id="@+id/row1_room" android:layout_width="wrap_content" android:layout_height="wrap_content"
                android:text="каб. 12" android:textColor="#9AA493" android:textSize="9sp" />
        </LinearLayout>
        <View android:layout_width="match_parent" android:layout_height="1dp" android:background="#EEF1EC" />
        <LinearLayout android:id="@+id/row2" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:gravity="center_vertical" android:orientation="horizontal">
            <TextView android:id="@+id/row2_time" android:layout_width="45dp" android:layout_height="wrap_content"
                android:text="09:25" android:textColor="#89957F" android:textSize="10sp" android:textStyle="bold" />
            <TextView android:id="@+id/row2_name" android:layout_width="0dp" android:layout_height="wrap_content"
                android:layout_weight="1" android:text="Физика" android:textColor="#354035" android:textSize="12sp"
                android:textStyle="bold" android:maxLines="1" android:ellipsize="end" />
            <TextView android:id="@+id/row2_room" android:layout_width="wrap_content" android:layout_height="wrap_content"
                android:text="каб. 31" android:textColor="#9AA493" android:textSize="9sp" />
        </LinearLayout>
        <View android:layout_width="match_parent" android:layout_height="1dp" android:background="#EEF1EC" />
        <LinearLayout android:id="@+id/row3" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:gravity="center_vertical" android:orientation="horizontal">
            <TextView android:id="@+id/row3_time" android:layout_width="45dp" android:layout_height="wrap_content"
                android:text="10:20" android:textColor="#89957F" android:textSize="10sp" android:textStyle="bold" />
            <TextView android:id="@+id/row3_name" android:layout_width="0dp" android:layout_height="wrap_content"
                android:layout_weight="1" android:text="Русский" android:textColor="#354035" android:textSize="12sp"
                android:textStyle="bold" android:maxLines="1" android:ellipsize="end" />
            <TextView android:id="@+id/row3_room" android:layout_width="wrap_content" android:layout_height="wrap_content"
                android:text="каб. 38" android:textColor="#9AA493" android:textSize="9sp" />
        </LinearLayout>
        <View android:layout_width="match_parent" android:layout_height="1dp" android:background="#EEF1EC" />
        <LinearLayout android:id="@+id/row4" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:gravity="center_vertical" android:orientation="horizontal">
            <TextView android:id="@+id/row4_time" android:layout_width="45dp" android:layout_height="wrap_content"
                android:text="11:15" android:textColor="#89957F" android:textSize="10sp" android:textStyle="bold" />
            <TextView android:id="@+id/row4_name" android:layout_width="0dp" android:layout_height="wrap_content"
                android:layout_weight="1" android:text="История" android:textColor="#354035" android:textSize="12sp"
                android:textStyle="bold" android:maxLines="1" android:ellipsize="end" />
            <TextView android:id="@+id/row4_room" android:layout_width="wrap_content" android:layout_height="wrap_content"
                android:text="каб. 18" android:textColor="#9AA493" android:textSize="9sp" />
        </LinearLayout>
        <TextView android:id="@+id/widget_empty" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="" android:textColor="#9AA493" android:textSize="9sp"
            android:paddingTop="3dp" />""", "vertical", "13dp"),

    "widget_week.xml": wrap_layout("""        <TextView android:id="@+id/widget_title" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="РАСПИСАНИЕ НА НЕДЕЛЮ" android:textColor="#8D9985"
            android:textSize="9sp" android:textStyle="bold" android:letterSpacing="0.13" android:paddingBottom="8dp" />
        <TextView android:id="@+id/week_mon" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:gravity="center_vertical" android:text="ПН     5 уроков"
            android:textColor="#354035" android:textSize="11sp" />
        <View android:layout_width="match_parent" android:layout_height="1dp" android:background="#EEF1EC" />
        <TextView android:id="@+id/week_tue" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:gravity="center_vertical" android:text="ВТ     6 уроков"
            android:textColor="#354035" android:textSize="11sp" />
        <View android:layout_width="match_parent" android:layout_height="1dp" android:background="#EEF1EC" />
        <TextView android:id="@+id/week_wed" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:gravity="center_vertical" android:text="СР     4 урока"
            android:textColor="#354035" android:textSize="11sp" />
        <View android:layout_width="match_parent" android:layout_height="1dp" android:background="#EEF1EC" />
        <TextView android:id="@+id/week_thu" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:gravity="center_vertical" android:text="ЧТ     5 уроков"
            android:textColor="#354035" android:textSize="11sp" />
        <View android:layout_width="match_parent" android:layout_height="1dp" android:background="#EEF1EC" />
        <TextView android:id="@+id/week_fri" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:gravity="center_vertical" android:text="ПТ     4 урока"
            android:textColor="#354035" android:textSize="11sp" />
        <View android:layout_width="match_parent" android:layout_height="1dp" android:background="#EEF1EC" />
        <TextView android:id="@+id/week_sat" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:gravity="center_vertical" android:text="СБ     нет уроков"
            android:textColor="#354035" android:textSize="11sp" />
        <View android:layout_width="match_parent" android:layout_height="1dp" android:background="#EEF1EC" />
        <TextView android:id="@+id/week_sun" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:gravity="center_vertical" android:text="ВС     нет уроков"
            android:textColor="#354035" android:textSize="11sp" />""", "vertical", "14dp"),

    "widget_notes.xml": wrap_layout("""        <TextView android:id="@+id/widget_title" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="ЗАМЕТКИ · СЕГОДНЯ" android:textColor="#8D9985"
            android:textSize="9sp" android:textStyle="bold" android:letterSpacing="0.13" android:paddingBottom="8dp" />
        <TextView android:id="@+id/note1" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:text="• Сделать домашнее задание" android:textColor="#4D5849"
            android:textSize="10sp" android:maxLines="2" android:ellipsize="end" android:gravity="center_vertical" />
        <TextView android:id="@+id/note2" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:text="• Подготовиться к контрольной" android:textColor="#4D5849"
            android:textSize="10sp" android:maxLines="2" android:ellipsize="end" android:gravity="center_vertical" />
        <TextView android:id="@+id/note3" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:text="" android:textColor="#4D5849"
            android:textSize="10sp" android:maxLines="2" android:ellipsize="end" android:gravity="center_vertical" />
        <TextView android:id="@+id/note4" android:layout_width="match_parent" android:layout_height="0dp"
            android:layout_weight="1" android:text="" android:textColor="#4D5849"
            android:textSize="10sp" android:maxLines="2" android:ellipsize="end" android:gravity="center_vertical" />
        <TextView android:id="@+id/widget_empty" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="Удалятся после окончания дня" android:textColor="#A2AA9D"
            android:textSize="8sp" android:paddingTop="5dp" />""", "vertical", "13dp"),

    "widget_summary.xml": wrap_layout("""        <TextView android:id="@+id/widget_title" android:layout_width="match_parent"
            android:layout_height="wrap_content" android:text="МОЙ УЧЕБНЫЙ ДЕНЬ" android:textColor="#8D9985"
            android:textSize="9sp" android:textStyle="bold" android:letterSpacing="0.13" android:paddingBottom="10dp" />
        <LinearLayout android:layout_width="match_parent" android:layout_height="0dp" android:layout_weight="1"
            android:orientation="horizontal">
            <LinearLayout android:layout_width="0dp" android:layout_height="match_parent" android:layout_weight="1"
                android:background="@drawable/widget_accent_bg" android:padding="9dp" android:orientation="vertical"
                android:gravity="center_vertical">
                <TextView android:id="@+id/widget_lessons" android:layout_width="wrap_content"
                    android:layout_height="wrap_content" android:text="6" android:textColor="#354035"
                    android:textSize="24sp" android:textStyle="bold" />
                <TextView android:id="@+id/widget_unit1" android:layout_width="wrap_content"
                    android:layout_height="wrap_content" android:text="уроков" android:textColor="#8D9985"
                    android:textSize="9sp" />
            </LinearLayout>
            <View android:layout_width="8dp" android:layout_height="1dp" />
            <LinearLayout android:layout_width="0dp" android:layout_height="match_parent" android:layout_weight="1"
                android:background="@drawable/widget_accent_bg" android:padding="9dp" android:orientation="vertical"
                android:gravity="center_vertical">
                <TextView android:id="@+id/widget_duration" android:layout_width="wrap_content"
                    android:layout_height="wrap_content" android:text="4 ч 30 мин" android:textColor="#354035"
                    android:textSize="17sp" android:textStyle="bold" />
                <TextView android:id="@+id/widget_unit2" android:layout_width="wrap_content"
                    android:layout_height="wrap_content" android:text="учёба" android:textColor="#8D9985"
                    android:textSize="9sp" />
            </LinearLayout>
        </LinearLayout>
        <LinearLayout android:layout_width="match_parent" android:layout_height="wrap_content"
            android:orientation="horizontal" android:paddingTop="9dp">
            <TextView android:id="@+id/widget_unit3" android:layout_width="0dp" android:layout_height="wrap_content"
                android:layout_weight="1" android:text="Перемены" android:textColor="#9AA493" android:textSize="9sp" />
            <TextView android:id="@+id/widget_breaks" android:layout_width="wrap_content"
                android:layout_height="wrap_content" android:text="45 мин" android:textColor="#56634F"
                android:textSize="9sp" android:textStyle="bold" />
        </LinearLayout>
        <LinearLayout android:layout_width="match_parent" android:layout_height="wrap_content"
            android:orientation="horizontal" android:paddingTop="3dp">
            <TextView android:id="@+id/widget_unit4" android:layout_width="0dp" android:layout_height="wrap_content"
                android:layout_weight="1" android:text="Учебный день" android:textColor="#9AA493" android:textSize="9sp" />
            <TextView android:id="@+id/widget_first_last" android:layout_width="wrap_content"
                android:layout_height="wrap_content" android:text="08:30–14:00" android:textColor="#56634F"
                android:textSize="9sp" android:textStyle="bold" />
        </LinearLayout>""", "vertical", "13dp"),
}


# --------------------------------------------------------------------------- #
# 4. Java: WidgetStyler
# --------------------------------------------------------------------------- #
def java_style_res(available_fonts) -> str:
    cases = []
    for font_id, _label, _fam, _bundled in available_fonts:
        sub = "".join(f'case "{st}": return R.style.WF_{font_id}_{st};' for st in ("n", "b", "i", "bi"))
        cases.append(f'case "{font_id}": switch (style) {{ {sub} }} break;')
    return "\n            ".join(cases)


def java_is_bundled(available_fonts) -> str:
    ids = [f[0] for f in available_fonts if f[3]]
    if not ids:
        return "false"
    return " || ".join(f'"{i}".equals(font)' for i in ids)
def java_role_style() -> str:
    lines = []
    for type_key, roles in ROLE_STYLE.items():
        for role, style in roles.items():
            lines.append(f'ROLE_STYLE.put("{type_key}.{role}", "{style}");')
    return "\n        ".join(lines)


WIDGET_STYLER = '''package ru.charon.dayline.widgets;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.os.Build;
import android.util.TypedValue;
import android.widget.RemoteViews;

import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import ru.charon.dayline.R;

/**
 * Flexible per-instance widget appearance: font family, typeface style, text
 * size, color, letter spacing, gravity (position of the letters), visibility,
 * background color, photo background and padding for every text role.
 *
 * Style keys live in SharedPreferences "dayline_widget_styles":
 *   tstyle_<type>_<id>  — per widget instance (id 0 = default for new widgets)
 * Values are merged over the built-in layout defaults; only keys present in the
 * JSON are applied, so untouched elements keep their dynamic behavior
 * (e.g. the "current lesson" highlight).
 */
public final class WidgetStyler {
    private static final String PREFS = "dayline_widget_styles";
    private static final Map<String, Class<?>> PROVIDERS = new LinkedHashMap<>();
    private static final Map<String, Map<String, int[]>> ROLES = new LinkedHashMap<>();
    private static final Map<String, String> ROLE_STYLE = new LinkedHashMap<>();

    static {
        PROVIDERS.put("now_next", NowNextWidgetProvider.class);
        PROVIDERS.put("next_lesson", NextLessonWidgetProvider.class);
        PROVIDERS.put("compact", CompactNextLessonWidgetProvider.class);
        PROVIDERS.put("timer", BreakWidgetProvider.class);
        PROVIDERS.put("today", TodayWidgetProvider.class);
        PROVIDERS.put("week", WeekWidgetProvider.class);
        PROVIDERS.put("notes", NotesWidgetProvider.class);
        PROVIDERS.put("summary", SummaryWidgetProvider.class);
__JAVA_ROLES__
        __JAVA_ROLE_STYLE__
    }

    private WidgetStyler() {}

    public static Class<?> providerFor(String type) {
        return type == null ? null : PROVIDERS.get(type);
    }

    public static void applyFor(Context c, RemoteViews v, Class<?> provider, int id) {
        if (provider == null) return;
        String type = null;
        for (Map.Entry<String, Class<?>> e : PROVIDERS.entrySet()) {
            if (e.getValue() == provider) { type = e.getKey(); break; }
        }
        if (type == null) return;
        try {
            apply(c, v, type, id);
        } catch (Exception ignored) {
            // Never break widget updates because of styling issues.
        }
    }

    private static void role(String type, String name, int... ids) {
        Map<String, int[]> map = ROLES.get(type);
        if (map == null) { map = new LinkedHashMap<>(); ROLES.put(type, map); }
        map.put(name, ids);
    }

    private static void apply(Context c, RemoteViews v, String type, int id) {
        Map<String, int[]> roles = ROLES.get(type);
        if (roles == null) return;
        JSONObject eff = effective(c, type, id);

        String font = eff.optString("font", "default");
        String style = eff.optString("style", "inherit");
        boolean widgetLevel = !("default".equals(font) && "inherit".equals(style));
        if (widgetLevel) {
            for (Map.Entry<String, int[]> entry : roles.entrySet()) {
                String resolved = resolveStyle("inherit", style, type, entry.getKey());
                applyAppearance(v, entry.getValue(), font, resolved);
            }
        }

        if (eff.has("padding")) {
            int dp = Math.max(0, Math.min(40, eff.optInt("padding", 13)));
            int px = Math.round(dp * c.getResources().getDisplayMetrics().density);
            v.setViewPadding(R.id.widget_content, px, px, px, px);
        }
        if (eff.has("bg")) {
            Integer bg = parseColor(eff.optString("bg", ""));
            if (bg != null) v.setInt(R.id.widget_root, "setBackgroundColor", bg);
        }
        applyPhoto(c, v, type, id, eff);

        JSONObject els = eff.optJSONObject("elements");
        if (els == null) return;
        for (Map.Entry<String, int[]> entry : roles.entrySet()) {
            String roleName = entry.getKey();
            JSONObject e = els.optJSONObject(roleName);
            if (e == null) continue;
            int[] ids = entry.getValue();
            boolean isTimer = "timer".equals(roleName);

            if (e.has("show")) {
                boolean show = e.optBoolean("show", true);
                if (!show) {
                    for (int vid : ids) v.setViewVisibility(vid, android.view.View.GONE);
                } else if (!isTimer) {
                    // The chronometer role stays dynamic: setChronometer() owns it.
                    for (int vid : ids) v.setViewVisibility(vid, android.view.View.VISIBLE);
                }
            }
            Integer color = e.has("color") ? parseColor(e.optString("color", "")) : null;
            if (color != null) for (int vid : ids) v.setTextColor(vid, color);
            if (e.has("size")) {
                float sp = (float) Math.max(5, Math.min(48, e.optDouble("size", 12)));
                for (int vid : ids) v.setTextViewTextSize(vid, TypedValue.COMPLEX_UNIT_SP, sp);
            }
            if (e.has("ls") && Build.VERSION.SDK_INT >= 26) {
                float ls = (float) Math.max(-0.15, Math.min(0.8, e.optDouble("ls", 0)));
                for (int vid : ids) v.setFloat(vid, "setLetterSpacing", ls);
            }
            if (e.has("gh") || e.has("gv")) {
                int gravity = gravityOf(e.optString("gh", ""), e.optString("gv", ""));
                if (gravity != 0) for (int vid : ids) v.setInt(vid, "setGravity", gravity);
            }
            String eFont = e.optString("font", "");
            String eStyle = e.optString("style", "");
            if (!eFont.isEmpty() || !eStyle.isEmpty()) {
                String useFont = (eFont.isEmpty() || "inherit".equals(eFont)) ? font : eFont;
                String resolved = resolveStyle(eStyle, style, type, roleName);
                applyAppearance(v, ids, useFont, resolved);
            }
        }
    }

    /** element style > widget style > layout default for this role. */
    private static String resolveStyle(String elementStyle, String widgetStyle, String type, String role) {
        if (elementStyle != null && !elementStyle.isEmpty() && !"inherit".equals(elementStyle)) return elementStyle;
        if (widgetStyle != null && !widgetStyle.isEmpty() && !"inherit".equals(widgetStyle)) return widgetStyle;
        String def = ROLE_STYLE.get(type + "." + role);
        return def == null ? "n" : def;
    }

    private static void applyAppearance(RemoteViews v, int[] ids, String font, String style) {
        if (font == null || font.isEmpty()) font = "default";
        if (style == null || style.isEmpty() || "inherit".equals(style)) style = "n";
        int res = styleRes(font, style);
        if (res == 0) return;
        if (isBundled(font) && Build.VERSION.SDK_INT < 26) return;
        for (int vid : ids) v.setInt(vid, "setTextAppearance", res);
    }

    private static int styleRes(String font, String style) {
        try {
            switch (font) {
                __JAVA_STYLE_RES__
                default: return 0;
            }
        } catch (Exception ignored) {
            return 0;
        }
        return 0;
    }

    private static boolean isBundled(String font) {
        return __JAVA_IS_BUNDLED__;
    }

    private static int gravityOf(String gh, String gv) {
        int g = 0;
        if ("left".equals(gh)) g |= android.view.Gravity.LEFT;
        else if ("center".equals(gh)) g |= android.view.Gravity.CENTER_HORIZONTAL;
        else if ("right".equals(gh)) g |= android.view.Gravity.RIGHT;
        if ("top".equals(gv)) g |= android.view.Gravity.TOP;
        else if ("center".equals(gv)) g |= android.view.Gravity.CENTER_VERTICAL;
        else if ("bottom".equals(gv)) g |= android.view.Gravity.BOTTOM;
        return g;
    }

    private static Integer parseColor(String value) {
        try { return Color.parseColor(value); } catch (Exception ignored) { return null; }
    }

    private static JSONObject effective(Context c, String type, int id) {
        SharedPreferences prefs = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        JSONObject base = parse(prefs.getString("tstyle_" + type + "_0", ""));
        if (id != 0) base = merge(base, parse(prefs.getString("tstyle_" + type + "_" + id, "")));
        if (base.length() == 0 && "compact".equals(type)) {
            String legacy = prefs.getString("style_" + id, prefs.getString("style_0", ""));
            if (legacy != null && legacy.length() > 2) base = migrateLegacy(legacy);
        }
        return base;
    }

    private static JSONObject parse(String raw) {
        try { return raw == null || raw.isEmpty() ? new JSONObject() : new JSONObject(raw); }
        catch (Exception ignored) { return new JSONObject(); }
    }

    private static JSONObject merge(JSONObject base, JSONObject over) {
        JSONObject out = new JSONObject();
        try {
            Iterator<String> it = base.keys();
            while (it.hasNext()) { String k = it.next(); out.put(k, base.get(k)); }
            it = over.keys();
            while (it.hasNext()) {
                String k = it.next();
                if ("elements".equals(k)) {
                    JSONObject merged = new JSONObject();
                    copyRoles(out.optJSONObject("elements"), merged);
                    copyRoles(over.optJSONObject("elements"), merged);
                    out.put("elements", merged);
                } else {
                    out.put(k, over.get(k));
                }
            }
        } catch (Exception ignored) { }
        return out;
    }

    private static void copyRoles(JSONObject from, JSONObject into) {
        if (from == null) return;
        try {
            Iterator<String> it = from.keys();
            while (it.hasNext()) {
                String role = it.next();
                JSONObject src = from.optJSONObject(role);
                JSONObject dst = into.optJSONObject(role);
                if (src == null) continue;
                if (dst == null) { into.put(role, src); continue; }
                Iterator<String> fit = src.keys();
                while (fit.hasNext()) { String f = fit.next(); dst.put(f, src.get(f)); }
            }
        } catch (Exception ignored) { }
    }

    /** Old per-instance compact editor format -> new schema. */
    private static JSONObject migrateLegacy(String raw) {
        try {
            JSONObject o = new JSONObject(raw);
            JSONObject out = new JSONObject();
            if (o.has("bgColor")) out.put("bg", o.optString("bgColor", "#F5F7F1"));
            if (o.has("padding")) out.put("padding", o.optInt("padding", 6));
            if (o.has("photoOpacity")) out.put("photoOpacity", o.optDouble("photoOpacity", 0.85));
            String fg = o.optString("textColor", "#354035");
            String muted = o.optString("mutedColor", "#849080");
            String accent = o.optString("accentColor", "#718568");
            String align = o.optString("align", "left");
            if (!"left".equals(align) && !"center".equals(align) && !"right".equals(align)) align = "left";
            JSONObject els = new JSONObject();
            els.put("subject", new JSONObject().put("color", fg).put("size", o.optInt("subjectSize", 12)).put("gh", align));
            els.put("caption", new JSONObject().put("color", muted).put("size", o.optInt("captionSize", 7)).put("gh", align).put("show", o.optBoolean("showCaption", true)));
            els.put("room", new JSONObject().put("color", muted).put("size", 8).put("gh", align).put("show", o.optBoolean("showRoom", false)));
            els.put("state", new JSONObject().put("color", muted).put("size", 7).put("gh", align).put("show", o.optBoolean("showState", false)));
            els.put("time", new JSONObject().put("color", accent).put("size", o.optInt("metaSize", 10)));
            els.put("timer", new JSONObject().put("color", muted).put("size", Math.max(7, o.optInt("metaSize", 10) - 1)).put("show", o.optBoolean("showTimer", true)));
            out.put("elements", els);
            return out;
        } catch (Exception ignored) {
            return new JSONObject();
        }
    }

    private static void applyPhoto(Context c, RemoteViews v, String type, int id, JSONObject eff) {
        SharedPreferences prefs = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String path = prefs.getString("image_" + type + "_" + id, null);
        if (path == null && id != 0) path = prefs.getString("image_" + type + "_0", null);
        if (path == null && "compact".equals(type)) path = prefs.getString("image_" + id, null);
        if (path != null) {
            Bitmap bitmap = BitmapFactory.decodeFile(path);
            if (bitmap != null) {
                v.setImageViewBitmap(R.id.widget_background, bitmap);
                v.setViewVisibility(R.id.widget_background, android.view.View.VISIBLE);
                float alpha = (float) eff.optDouble("photoOpacity", 0.85);
                v.setFloat(R.id.widget_background, "setAlpha", Math.max(0.1f, Math.min(1f, alpha)));
                return;
            }
        }
        v.setViewVisibility(R.id.widget_background, android.view.View.GONE);
    }

    public static String readImagePath(Context c, String type, int id) {
        SharedPreferences prefs = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String path = prefs.getString("image_" + type + "_" + id, null);
        if (path == null && id != 0) path = prefs.getString("image_" + type + "_0", null);
        if (path == null && "compact".equals(type)) path = prefs.getString("image_" + id, null);
        return path;
    }

    public static String imageToBase64(String path) {
        try {
            File file = new File(path);
            if (!file.exists()) return "";
            byte[] data = new byte[(int) file.length()];
            try (FileInputStream in = new FileInputStream(file)) {
                int off = 0;
                while (off < data.length) {
                    int read = in.read(data, off, data.length - off);
                    if (read < 0) break;
                    off += read;
                }
            }
            return android.util.Base64.encodeToString(data, android.util.Base64.NO_WRAP);
        } catch (Exception ignored) {
            return "";
        }
    }
}
'''

# --------------------------------------------------------------------------- #
# 5. Java: MistralClient
# --------------------------------------------------------------------------- #
MISTRAL_CLIENT = r'''package ru.charon.dayline;

import android.app.Activity;
import android.webkit.WebView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.regex.Pattern;

/**
 * Reads a schedule photo with the Mistral vision API (chat completions).
 * The result is delivered back to the page via window.__daylineMistralCb(...).
 */
public final class MistralClient {
    private static final String ENDPOINT = "https://api.mistral.ai/v1/chat/completions";
    private static final String MODELS_ENDPOINT = "https://api.mistral.ai/v1/models";
    private static final String DEFAULT_MODEL = "mistral-medium-latest";
    /** Модели, которые умеют читать изображения (vision). */
    private static final Pattern VISION = Pattern.compile(
            "^(mistral-(large|medium|small)|pixtral|ministral-(3b|8b|14b)|magistral|"
                    + "glm-5[.-]4|glm-5[.-]3-flash|deepseek-v4|voxtral)", Pattern.CASE_INSENSITIVE);
    private static final String PROMPT =
            "Ты — точный парсер фотографий школьного расписания уроков. На фото — расписание занятий (один день или вся неделя), возможно рукописное. "
            + "Верни ТОЛЬКО JSON без markdown и пояснений, строго по схеме. "
            + "Если на фото один день: {\"scope\":\"day\",\"lessons\":[{\"name\":\"Алгебра\",\"start\":\"08:30\",\"end\":\"09:15\",\"room\":\"12\",\"teacher\":\"\"}]}. "
            + "Если на фото вся неделя: {\"scope\":\"week\",\"days\":[[...понедельник...],[...вторник...],[...среда...],[...четверг...],[...пятница...],[...суббота...],[...воскресенье...]]}, "
            + "где каждый элемент days — массив уроков этого дня (пустой массив, если уроков нет). "
            + "Если на фото нет расписания уроков: {\"scope\":\"none\"}. "
            + "Правила: время строго в 24-часовом формате HH:MM (например 08:30, 13:45); end строго позже start; "
            + "room (кабинет) и teacher (учитель) — только если реально видно на фото, иначе пустая строка; "
            + "не выдумывай уроки и не угадывай; неразборчивые строки пропускай; названия предметов — как на фото, без переводов; "
            + "уроки перечисляй по возрастанию времени начала.";

    private MistralClient() {}

    public static void analyze(Activity activity, WebView webView, String apiKey, String model, String imageBase64) {
        final String key = apiKey == null ? "" : apiKey.trim();
        final String useModel = model == null || model.trim().isEmpty() ? DEFAULT_MODEL : model.trim();
        final String image = imageBase64 == null ? "" : imageBase64;
        new Thread(() -> {
            JSONObject result;
            try {
                result = run(key, useModel, image);
            } catch (Exception e) {
                result = new JSONObject();
                try {
                    result.put("ok", false);
                    result.put("error", humanError(e));
                } catch (Exception ignored) { }
            }
            final String js = "window.__daylineMistralCb&&window.__daylineMistralCb("
                    + result.toString().replace("\u2028", "\\u2028").replace("\u2029", "\\u2029") + ");";
            if (activity == null) return;
            activity.runOnUiThread(() -> {
                if (webView != null) webView.evaluateJavascript(js, null);
            });
        }, "dayline-mistral").start();
    }

    private static JSONObject run(String apiKey, String model, String imageBase64) throws Exception {
        if (apiKey.isEmpty()) return fail("Нужен API-ключ Mistral (platform.mistral.ai → API Keys).");
        if (imageBase64.isEmpty()) return fail("Фото не получено.");

        String data = imageBase64.trim();
        if (data.startsWith("data:")) {
            int comma = data.indexOf(',');
            if (comma > 0) data = data.substring(comma + 1);
        }
        data = data.replaceAll("\\s+", "");
        String mime = "image/jpeg";
        String head = data.length() >= 8 ? data.substring(0, 8) : data;
        if (head.startsWith("iVBORw0K")) mime = "image/png";
        else if (head.startsWith("UklGR")) mime = "image/webp";
        JSONObject imagePart = new JSONObject();
        imagePart.put("type", "image_url");
        imagePart.put("image_url", "data:" + mime + ";base64," + data);
        JSONObject textPart = new JSONObject();
        textPart.put("type", "text");
        textPart.put("text", PROMPT);
        JSONArray content = new JSONArray();
        content.put(textPart);
        content.put(imagePart);
        JSONObject message = new JSONObject();
        message.put("role", "user");
        message.put("content", content);
        JSONArray messages = new JSONArray();
        messages.put(message);
        JSONObject body = new JSONObject();
        body.put("model", model);
        body.put("temperature", 0.1);
        body.put("max_tokens", 8192);
        body.put("messages", messages);

        HttpURLConnection connection = (HttpURLConnection) new URL(ENDPOINT).openConnection();
        try {
            connection.setConnectTimeout(20000);
            connection.setReadTimeout(180000);
            connection.setRequestMethod("POST");
            connection.setDoOutput(true);
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setRequestProperty("Authorization", "Bearer " + apiKey);
            try (OutputStream out = connection.getOutputStream()) {
                out.write(body.toString().getBytes(StandardCharsets.UTF_8));
            }
            int code = connection.getResponseCode();
            String raw = readAll(code >= 400 ? connection.getErrorStream() : connection.getInputStream());
            if (code != 200) {
                return fail("Mistral HTTP " + code + ": " + apiMessage(raw));
            }
            JSONObject parsed = new JSONObject(raw);
            JSONArray choices = parsed.optJSONArray("choices");
            JSONObject first = choices != null && choices.length() > 0 ? choices.optJSONObject(0) : null;
            JSONObject msg = first != null ? first.optJSONObject("message") : null;
            Object answer = msg != null ? msg.opt("content") : null;
            String text = null;
            if (answer instanceof String) {
                text = (String) answer;
            } else if (answer instanceof JSONArray) {
                StringBuilder sb = new StringBuilder();
                JSONArray parts = (JSONArray) answer;
                for (int i = 0; i < parts.length(); i++) {
                    JSONObject part = parts.optJSONObject(i);
                    if (part != null && "text".equals(part.optString("type"))) sb.append(part.optString("text"));
                }
                text = sb.toString();
            }
            if (text == null || text.trim().isEmpty()) return fail("Mistral вернул пустой ответ.");
            JSONObject ok = new JSONObject();
            ok.put("ok", true);
            ok.put("content", text);
            return ok;
        } finally {
            connection.disconnect();
        }
    }

    /** Список моделей, доступных ключу: GET /v1/models -> window.__daylineModelsCb. */
    public static void listModels(Activity activity, WebView webView, String apiKey) {
        final String key = apiKey == null ? "" : apiKey.trim();
        new Thread(() -> {
            JSONObject result = new JSONObject();
            try {
                if (key.isEmpty()) {
                    result.put("ok", false);
                    result.put("error", "Введи API-ключ Mistral — и приложение подтянет все модели твоего ключа.");
                } else {
                    HttpURLConnection connection = (HttpURLConnection) new URL(MODELS_ENDPOINT).openConnection();
                    try {
                        connection.setConnectTimeout(20000);
                        connection.setReadTimeout(45000);
                        connection.setRequestMethod("GET");
                        connection.setRequestProperty("Authorization", "Bearer " + key);
                        connection.setRequestProperty("Accept", "application/json");
                        int code = connection.getResponseCode();
                        String raw = readAll(code >= 400 ? connection.getErrorStream() : connection.getInputStream());
                        if (code != 200) {
                            result.put("ok", false);
                            result.put("error", "Mistral HTTP " + code + ": " + apiMessage(raw));
                        } else {
                            JSONObject parsed = new JSONObject(raw);
                            JSONArray data = parsed.optJSONArray("data");
                            JSONArray models = new JSONArray();
                            if (data != null) {
                                for (int i = 0; i < data.length(); i++) {
                                    JSONObject m = data.optJSONObject(i);
                                    if (m == null) continue;
                                    String id = m.optString("id", "").trim();
                                    if (id.isEmpty()) continue;
                                    JSONObject item = new JSONObject();
                                    item.put("id", id);
                                    item.put("vision", isVision(m));
                                    models.put(item);
                                }
                            }
                            result.put("ok", true);
                            result.put("models", models);
                        }
                    } finally {
                        connection.disconnect();
                    }
                }
            } catch (Exception e) {
                try {
                    result.put("ok", false);
                    result.put("error", humanError(e));
                } catch (Exception ignored) { }
            }
            final String js = "window.__daylineModelsCb&&window.__daylineModelsCb("
                    + result.toString().replace("\u2028", "\\u2028").replace("\u2029", "\\u2029") + ");";
            if (activity == null) return;
            activity.runOnUiThread(() -> {
                if (webView != null) webView.evaluateJavascript(js, null);
            });
        }, "dayline-mistral-models").start();
    }

    /** Умеет ли модель читать изображения: сначала capabilities из API, потом эвристика по id. */
    private static boolean isVision(JSONObject model) {
        JSONObject caps = model.optJSONObject("capabilities");
        if (caps != null && caps.has("vision")) return caps.optBoolean("vision");
        return VISION.matcher(model.optString("id", "")).find();
    }

    private static JSONObject fail(String message) throws Exception {
        JSONObject out = new JSONObject();
        out.put("ok", false);
        out.put("error", message);
        return out;
    }

    private static String apiMessage(String raw) {
        try {
            JSONObject parsed = new JSONObject(raw);
            if (parsed.has("message")) return parsed.optString("message");
            JSONObject detail = parsed.optJSONObject("detail");
            if (detail != null && detail.has("message")) return detail.optString("message");
            return raw.length() > 300 ? raw.substring(0, 300) : raw;
        } catch (Exception ignored) {
            return raw != null && raw.length() > 300 ? raw.substring(0, 300) : String.valueOf(raw);
        }
    }

    private static String readAll(InputStream stream) throws Exception {
        if (stream == null) return "";
        java.io.ByteArrayOutputStream buffer = new java.io.ByteArrayOutputStream();
        byte[] chunk = new byte[8192];
        int read;
        while ((read = stream.read(chunk)) != -1) buffer.write(chunk, 0, read);
        stream.close();
        return buffer.toString("UTF-8");
    }

    private static String humanError(Exception e) {
        String name = e.getClass().getSimpleName();
        String message = e.getMessage() == null ? name : e.getMessage();
        if (name.contains("Timeout")) return "Таймаут: Mistral не ответил за 3 минуты. Попробуй ещё раз.";
        if (name.contains("UnknownHost") || message.contains("Unable to resolve")) return "Нет доступа в интернет.";
        if (name.contains("SSL") || name.contains("Cert")) return "Ошибка защищённого соединения.";
        return "Ошибка запроса: " + message;
    }
}
'''

# --------------------------------------------------------------------------- #
# 6. Web UI: CSS + JS
# --------------------------------------------------------------------------- #
EDITOR_CSS = """
/* Widget editor + Mistral AI import */
@font-face{font-family:'Montserrat';src:url('./fonts/montserrat-regular.ttf');font-weight:400;font-style:normal}
@font-face{font-family:'Montserrat';src:url('./fonts/montserrat-bold.ttf');font-weight:700;font-style:normal}
@font-face{font-family:'Montserrat';src:url('./fonts/montserrat-italic.ttf');font-weight:400;font-style:italic}
@font-face{font-family:'Montserrat';src:url('./fonts/montserrat-bolditalic.ttf');font-weight:700;font-style:italic}
@font-face{font-family:'JetBrains Mono';src:url('./fonts/jetbrains-regular.ttf');font-weight:400;font-style:normal}
@font-face{font-family:'JetBrains Mono';src:url('./fonts/jetbrains-bold.ttf');font-weight:700;font-style:normal}
@font-face{font-family:'JetBrains Mono';src:url('./fonts/jetbrains-italic.ttf');font-weight:400;font-style:italic}
@font-face{font-family:'JetBrains Mono';src:url('./fonts/jetbrains-bolditalic.ttf');font-weight:700;font-style:italic}
.we-types{display:flex;flex-wrap:wrap;gap:7px;margin:0 0 15px}
.we-chip{border:1px solid var(--line2);background:#fff;border-radius:999px;padding:8px 13px;font-size:10px;font-weight:750;color:#5d675a;transition:.15s}
.we-chip.active{background:var(--graphite);color:#fff;border-color:var(--graphite)}
.we-preview-wrap{background:#e9ede5;border:1px solid #dfe5da;border-radius:18px;padding:16px;margin-bottom:14px}
.we-card{position:relative;border-radius:14px;overflow:hidden;min-height:84px;box-shadow:0 5px 16px #34402b18}
.we-photo{position:absolute;inset:0;background-size:cover;background-position:center;pointer-events:none}
.we-card-body{position:relative}
.we-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px}
.we-ctrl{background:#fff;border:1px solid #e8ece4;border-radius:13px;padding:12px;min-width:0}
.we-ctrl.full{grid-column:1/-1}
.we-ctrl label.t{display:block;font-size:9px;font-weight:800;color:#78836f;margin-bottom:7px;letter-spacing:.05em}
.we-ctrl input[type=color]{width:100%;height:34px;border:0;background:transparent;padding:0}
.we-ctrl input[type=range]{width:100%;accent-color:#829174}
.we-ctrl select{width:100%;min-height:34px;border:1px solid #e2e8dd;border-radius:9px;padding:6px;background:#fafbf8;font-size:11px;color:#354035}
.we-details{border:1px solid #e8ece4;border-radius:13px;background:#fff;margin-bottom:8px;overflow:hidden}
.we-details summary{cursor:pointer;padding:11px 13px;font-size:11px;font-weight:780;color:#4f5b49;list-style:none;display:flex;justify-content:space-between;align-items:center}
.we-details summary::-webkit-details-marker{display:none}
.we-details summary:after{content:'▾';color:#a6ada4;font-size:10px}
.we-details[open] summary{border-bottom:1px solid #edf0ea}
.we-details[open] summary:after{content:'▴'}
.we-fields{padding:11px 13px;display:grid;grid-template-columns:1fr 1fr;gap:10px 12px}
.we-field label{display:block;font-size:9px;font-weight:800;color:#8d978b;margin-bottom:5px}
.we-field input[type=color]{width:100%;height:30px;border:0;background:transparent;padding:0}
.we-field input[type=range]{width:100%;accent-color:#829174}
.we-field select{width:100%;min-height:31px;border:1px solid #e2e8dd;border-radius:8px;padding:5px;background:#fafbf8;font-size:11px;color:#354035}
.we-switch{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:11px;color:#4f5b49;padding:4px 0}
.we-switch input{accent-color:#81916f;width:17px;height:17px}
.we-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:13px}
.we-note{font-size:10px;color:#8a9484;line-height:1.5;margin:9px 0 0}
.ai-grid{display:grid;grid-template-columns:1fr 1fr;gap:11px}
.ai-full{grid-column:1/-1}
.ai-status{font-size:11px;line-height:1.5;padding:9px 11px;border-radius:10px;background:#f2f5ef;color:#5d675a;margin-top:11px;word-break:break-word}
.ai-status.err{background:#f9edeb;color:#a45b54}
.ai-list{max-height:260px;overflow:auto;border:1px solid #e8ece4;border-radius:12px;background:#fff;padding:10px 12px;margin-top:11px}
.ai-day{display:flex;justify-content:space-between;gap:10px;padding:6px 0;border-bottom:1px solid #f0f2ee;font-size:11px}
.ai-day:last-child{border-bottom:0}
.ai-lesson{font-size:11px;color:#4f5b49;padding:4px 0;border-bottom:1px dashed #eef0ea}
.ai-lesson:last-child{border-bottom:0}
.ai-lesson b{color:#343a35}
@media(max-width:600px){.we-fields{grid-template-columns:1fr}.we-grid{grid-template-columns:1fr}.ai-grid{grid-template-columns:1fr}}
/* нижнее меню навигации видно на любой ширине — из него открываются «Виджеты» и редактор */
.mobile-nav{position:fixed;z-index:20;display:grid!important;grid-template-columns:repeat(5,1fr);left:0;right:0;bottom:0;padding:7px 8px max(8px,env(safe-area-inset-bottom));background:rgba(250,251,248,.95);border-top:1px solid var(--line);backdrop-filter:blur(18px)}
.mobile-nav .nav-btn{display:flex!important;flex-direction:column;gap:4px;align-items:center;justify-content:center;padding:7px 2px;border-radius:11px;font-size:8px}
.mobile-nav .nav-btn svg{width:18px;height:18px}
.app-shell{padding-bottom:88px!important}
.toast{bottom:88px}
/* иконки в строках расписания и в логотипе: без этих правил SVG рисуются сплошной чёрной заливкой */
.schedule-meta svg{width:12px;height:12px;stroke:#9aa596;fill:none;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;flex:none}
.brand-mark svg{stroke:#f5f7f2;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
"""

EDITOR_JS = r"""
/* ===== Universal widget editor + Mistral AI ===== */
const WE_FONTS = __WE_FONTS_JSON__;
const WE_ORDER = __WE_ORDER_JSON__;
const WE_TYPES = __WE_TYPES_JSON__;
const WE_DEFAULTS = __WE_DEFAULTS_JSON__;
const WE_ROLE_STYLE = __WE_ROLE_STYLE_JSON__;
const WE_STYLE_OPTS = [
  {id:'inherit',label:'Как в макете'},{id:'n',label:'Обычный'},{id:'b',label:'Жирный'},
  {id:'i',label:'Курсив'},{id:'bi',label:'Жирный курсив'}
];
let __we = {type:'next_lesson', id:0, saved:{}, init:null, photo:''};

function weCssFont(id){
  const map = {default:'sans-serif',sans:'sans-serif',condensed:'sans-serif-condensed',light:'sans-serif-light',
    medium:'sans-serif-medium',black:'sans-serif-black',mono:'monospace',serif:'serif',
    montserrat:'Montserrat',jetbrains:'JetBrains Mono'};
  return map[id]||'sans-serif';
}
function weCssStyle(s){
  if(s==='b')return 'font-weight:700;';
  if(s==='i')return 'font-style:italic;';
  if(s==='bi')return 'font-weight:700;font-style:italic;';
  return '';
}
function weResolveStyle(cur, init, type, role){
  if(cur && cur.style && cur.style!=='inherit')return cur.style;
  const widgetStyle = (init && init.style) ? init.style : 'inherit';
  if(widgetStyle && widgetStyle!=='inherit')return widgetStyle;
  return WE_ROLE_STYLE[type+'.'+role]||'n';
}
function weMergeInto(target, src){
  if(!src)return target;
  Object.keys(src).forEach(k=>{
    if(k==='elements')return;
    target[k]=src[k];
  });
  if(src.elements){
    target.elements=target.elements||{};
    Object.keys(src.elements).forEach(r=>{
      target.elements[r]=Object.assign({},target.elements[r]||{},src.elements[r]);
    });
  }
  return target;
}
function weLoad(){
  const t=__we.type;
  const base=JSON.parse(JSON.stringify(WE_DEFAULTS[t]||{elements:{}}));
  let def={},inst={};
  if(window.AndroidBridge){
    try{def=JSON.parse(AndroidBridge.loadWidgetStyle(t,0)||'{}');}catch(e){def={};}
    if(__we.id>0){try{inst=JSON.parse(AndroidBridge.loadWidgetStyle(t,__we.id)||'{}');}catch(e){inst={};}}
  }
  __we.saved=__we.id>0?inst:def;
  __we.init=weMergeInto(weMergeInto(base,def),__we.id>0?inst:null);
  __we.init.elements=__we.init.elements||{};
  __we.photo='';
  if(window.AndroidBridge){
    try{__we.photo=AndroidBridge.getWidgetImage(t,__we.id)||'';}catch(e){__we.photo='';}
  }
}
function weCurrentConfig(){
  if(!__we.init)weLoad();
  const init=__we.init;
  const cfg={font:init.font,style:init.style,bg:init.bg,padding:init.padding,photoOpacity:init.photoOpacity,
    elements:JSON.parse(JSON.stringify(init.elements)),__photo:__we.photo? 'data:image/jpeg;base64,'+__we.photo : ''};
  document.querySelectorAll('[data-we-widget]').forEach(el=>{
    const k=el.dataset.weWidget;
    cfg[k]=el.type==='checkbox'?el.checked:(el.type==='range'?Number(el.value):el.value);
  });
  if(cfg.photoOpacity>1)cfg.photoOpacity=cfg.photoOpacity/100;
  document.querySelectorAll('[data-we-role]').forEach(el=>{
    const r=el.dataset.weRole,f=el.dataset.weField;
    if(!cfg.elements[r])cfg.elements[r]={};
    cfg.elements[r][f]=el.type==='checkbox'?el.checked:(el.type==='range'?Number(el.value):el.value);
  });
  return cfg;
}
function weElCss(cfg, type, role, posSize){
  const init=__we.init, e=(cfg.elements&&cfg.elements[role])||{}, di=(init.elements&&init.elements[role])||{};
  const fontId=(e.font&&e.font!=='inherit')?e.font:cfg.font;
  const styleId=weResolveStyle(e,cfg,type,role);
  let css='font-family:'+weCssFont(fontId)+';'+weCssStyle(styleId);
  if(e.color)css+='color:'+e.color+';';
  let size=e.size;
  if(size!=null && posSize!=null && Number(size)===Number(di.size))size=posSize;
  if(size!=null)css+='font-size:'+size+'px;';
  if(e.ls)css+='letter-spacing:'+e.ls+';';
  if(e.gh==='center')css+='text-align:center;';
  else if(e.gh==='right')css+='text-align:right;';
  if(e.gv==='center')css+='display:flex;align-items:center;';
  if(e.show===false)css+='display:none;';
  return css;
}
function wePreviewHTML(){
  try{
    if(!__we.init)weLoad();
    const cfg=weCurrentConfig(), t=__we.type;
    const el=(role,html,posSize)=>'<div style="'+weElCss(cfg,t,role,posSize)+'">'+html+'</div>';
    let body='';
    if(t==='next_lesson'||t==='compact'){
      body=el('caption','СЛЕДУЮЩИЙ УРОК')+
        '<div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;margin-top:5px">'+
        '<div style="min-width:0;flex:1">'+el('subject','Математика')+el('room','кабинет 38')+'</div>'+
        '<div style="text-align:right">'+el('time','10:25')+el('timer','через 12 мин')+'</div></div>'+
        el('state','НАЧАЛО В 10:25');
    }else if(t==='now_next'){
      body='<div style="display:flex;justify-content:space-between;gap:6px">'+el('brand','DAYLINE')+el('status','СЕЙЧАС')+'</div>'+
        '<div style="display:flex;gap:12px;margin-top:9px">'+
        '<div style="flex:1;min-width:0">'+el('label_current','ТЕКУЩИЙ УРОК')+el('current','Математика')+el('current_meta','08:30–09:15 · каб. 12')+'</div>'+
        '<div style="flex:1;min-width:0">'+el('label_next','СЛЕДУЮЩИЙ')+el('next','Физика')+el('next_meta','09:25 · каб. 31')+'</div></div>';
    }else if(t==='timer'){
      body=el('brand','DAYLINE · LIVE')+el('caption','ДО КОНЦА ПЕРЕМЕНЫ')+el('timer','04:32',36)+
        el('details','Следующий урок · Русский')+el('time','Кабинет 38 · 10:25');
    }else if(t==='today'){
      body=el('title','СЕГОДНЯ · 4 УРОКА');
      [['08:30','Математика','каб. 12'],['09:25','Физика','каб. 31'],['10:20','Русский','каб. 38'],['11:15','История','каб. 18']].forEach(r=>{
        body+='<div style="display:flex;gap:9px;align-items:center;padding:3px 0">'+el('time',r[0])+
          '<div style="flex:1;min-width:0">'+el('name',r[1])+'</div>'+el('room',r[2])+'</div>';
      });
      body+=el('empty','+ ещё 2 урока');
    }else if(t==='week'){
      body=el('title','РАСПИСАНИЕ НА НЕДЕЛЮ');
      [['ПН','5 уроков'],['ВТ','6 уроков'],['СР','4 урока'],['ЧТ','5 уроков'],['ПТ','4 урока'],['СБ','нет уроков'],['ВС','нет уроков']].forEach(d=>{
        body+='<div style="padding:2px 0;border-bottom:1px solid rgba(0,0,0,.06)">'+el('day',d[0]+'     '+d[1])+'</div>';
      });
    }else if(t==='notes'){
      body=el('title','ЗАМЕТКИ · СЕГОДНЯ');
      ['Сделать домашнее задание № 12–15','Подготовиться к контрольной'].forEach(n=>{
        body+='<div style="padding:3px 0">'+el('note','• '+n)+'</div>';
      });
      body+=el('empty','Удалятся после окончания дня');
    }else if(t==='summary'){
      body=el('title','МОЙ УЧЕБНЫЙ ДЕНЬ');
      body+='<div style="display:flex;gap:9px;margin-top:7px">'+
        '<div style="flex:1;background:rgba(141,153,133,.14);border-radius:11px;padding:9px">'+el('value','6',24)+el('label','уроков')+'</div>'+
        '<div style="flex:1;background:rgba(141,153,133,.14);border-radius:11px;padding:9px">'+el('value','4 ч 30 мин',17)+el('label','учёба')+'</div></div>';
      body+='<div style="display:flex;justify-content:space-between;gap:8px;margin-top:9px">'+el('label','Перемены')+el('value','45 мин',9)+'</div>';
      body+='<div style="display:flex;justify-content:space-between;gap:8px;margin-top:4px">'+el('label','Учебный день')+el('value','08:30–14:00',9)+'</div>';
    }
    const photo=cfg.__photo?'<div class="we-photo" style="opacity:'+(cfg.photoOpacity||0.85)+';background-image:url('+cfg.__photo+')"></div>':'';
    return '<div class="we-card" style="background:'+(cfg.bg||'#FDFEFC')+';padding:'+(cfg.padding||6)+'px">'+photo+
      '<div class="we-card-body">'+body+'</div></div>';
  }catch(e){return '';}
}
function wePreviewUpdate(){const p=$('wePreview');if(p)p.innerHTML=wePreviewHTML();}
function weAfterRender(){wePreviewUpdate();}
function weWidgetControls(init){
  const fontOpts=WE_FONTS.map(f=>'<option value="'+f.id+'" '+(init.font===f.id?'selected':'')+'>'+f.label+'</option>').join('');
  const styleOpts=WE_STYLE_OPTS.map(s=>'<option value="'+s.id+'" '+(init.style===s.id?'selected':'')+'>'+s.label+'</option>').join('');
  return '<div class="we-grid">'+
    '<div class="we-ctrl"><label class="t">ШРИФТ ВСЕГО ВИДЖЕТА</label><select data-we-widget="font">'+fontOpts+'</select></div>'+
    '<div class="we-ctrl"><label class="t">НАЧЕРТАНИЕ</label><select data-we-widget="style">'+styleOpts+'</select></div>'+
    '<div class="we-ctrl"><label class="t">ЦВЕТ ФОНА</label><input type="color" data-we-widget="bg" value="'+(init.bg||'#FDFEFC')+'"></div>'+
    '<div class="we-ctrl"><label class="t">ОТСТУП, PX · <span id="weOutPadding">'+init.padding+'</span></label>'+
      '<input type="range" min="0" max="32" step="1" data-we-widget="padding" data-we-out="weOutPadding" value="'+init.padding+'"></div>'+
    '<div class="we-ctrl"><label class="t">ПРОЗРАЧНОСТЬ ФОТО · <span id="weOutOpacity">'+Math.round((init.photoOpacity||0.85)*100)+'</span>%</label>'+
      '<input type="range" min="10" max="100" step="1" data-we-widget="photoOpacity" data-we-out="weOutOpacity" data-we-suffix="%" value="'+Math.round((init.photoOpacity||0.85)*100)+'"></div>'+
    '<div class="we-ctrl"><label class="t">ФОТО НА ФОНЕ</label><input type="file" accept="image/*" data-we-photo class="field" style="padding:7px 9px;font-size:10px">'+
      '<div style="margin-top:7px"><button type="button" class="btn small" data-action="we-photo-clear">Убрать фото</button></div></div>'+
    '</div>';
}
function weElementControls(type){
  const T=WE_TYPES[type], init=__we.init;
  return T.roles.map(pair=>{
    const rid=pair[0], label=pair[1];
    const e=(init.elements&&init.elements[rid])||{};
    const fontOpts='<option value="inherit" '+((e.font||'inherit')==='inherit'?'selected':'')+'>Как у виджета</option>'+
      WE_FONTS.map(f=>'<option value="'+f.id+'" '+(e.font===f.id?'selected':'')+'>'+f.label+'</option>').join('');
    const styleOpts=WE_STYLE_OPTS.map(s=>'<option value="'+s.id+'" '+((e.style||'inherit')===s.id?'selected':'')+'>'+s.label+'</option>').join('');
    const gh=[['left','Слева'],['center','По центру'],['right','Справа']].map(o=>'<option value="'+o[0]+'" '+(e.gh===o[0]?'selected':'')+'>'+o[1]+'</option>').join('');
    const gv=[['top','Сверху'],['center','По середине'],['bottom','Снизу']].map(o=>'<option value="'+o[0]+'" '+(e.gv===o[0]?'selected':'')+'>'+o[1]+'</option>').join('');
    return '<details class="we-details"><summary><span>'+label+'</span><span style="color:#a6ada4;font-size:9px;font-weight:700">'+rid+'</span></summary>'+
      '<div class="we-fields">'+
      '<div class="we-field"><label>ЦВЕТ ТЕКСТА</label><input type="color" data-we-role="'+rid+'" data-we-field="color" value="'+(e.color||'#354035')+'"></div>'+
      '<div class="we-field"><label>РАЗМЕР · <span id="weOutSize_'+rid+'">'+e.size+'</span> sp</label>'+
        '<input type="range" min="5" max="48" step="1" data-we-role="'+rid+'" data-we-field="size" data-we-out="weOutSize_'+rid+'" value="'+e.size+'"></div>'+
      '<div class="we-field"><label>МЕЖБУКВЕННЫЙ · <span id="weOutLs_'+rid+'">'+(e.ls||0)+'</span></label>'+
        '<input type="range" min="-0.05" max="0.5" step="0.01" data-we-role="'+rid+'" data-we-field="ls" data-we-out="weOutLs_'+rid+'" value="'+(e.ls||0)+'"></div>'+
      '<div class="we-field"><label>ПОЗИЦИЯ ПО ГОРИЗОНТАЛИ</label><select data-we-role="'+rid+'" data-we-field="gh">'+gh+'</select></div>'+
      '<div class="we-field"><label>ПОЗИЦИЯ ПО ВЕРТИКАЛИ</label><select data-we-role="'+rid+'" data-we-field="gv">'+gv+'</select></div>'+
      '<div class="we-field"><label>ШРИФТ</label><select data-we-role="'+rid+'" data-we-field="font">'+fontOpts+'</select></div>'+
      '<div class="we-field"><label>НАЧЕРТАНИЕ</label><select data-we-role="'+rid+'" data-we-field="style">'+styleOpts+'</select></div>'+
      '<div class="we-field" style="grid-column:1/-1"><div class="we-switch"><span>Показывать этот текст</span>'+
        '<input type="checkbox" data-we-role="'+rid+'" data-we-field="show" '+(e.show===false?'':'checked')+'></div></div>'+
      '</div></details>';
  }).join('');
}
function weSave(){
  const t=__we.type, init=__we.init;
  const target=JSON.parse(JSON.stringify(__we.saved||{}));
  const cur=weCurrentConfig();
  ['font','style','bg','padding','photoOpacity'].forEach(k=>{
    const a=String(cur[k]), b=String(init[k]);
    if(a!==b)target[k]=cur[k];
  });
  const savedEls=(target.elements)||{};
  Object.keys(init.elements).forEach(r=>{
    const initE=init.elements[r], curE=cur.elements[r]||{};
    let out=savedEls[r]?JSON.parse(JSON.stringify(savedEls[r])):{};
    let changed=false;
    ['color','size','ls','font','style','show'].forEach(f=>{
      if(String(curE[f])!==String(initE[f])){out[f]=curE[f];changed=true;}
    });
    if(String(curE.gh)!==String(initE.gh)||String(curE.gv)!==String(initE.gv)){out.gh=curE.gh;out.gv=curE.gv;changed=true;}
    if(changed||savedEls[r]){
      if(Object.keys(out).length)savedEls[r]=out; else delete savedEls[r];
    }
  });
  if(Object.keys(savedEls).length)target.elements=savedEls; else delete target.elements;
  if(window.AndroidBridge)AndroidBridge.saveWidgetStyle(t,__we.id,JSON.stringify(target));
  __we.saved=target;
  showToast('Настройки виджета сохранены');
}
function weSwitchType(type){
  __we.type=type;__we.id=0;render();
}
function wePhotoUpload(file){
  if(!file||!file.type.startsWith('image/')){showToast('Выбери изображение');return;}
  const reader=new FileReader();
  reader.onload=()=>{
    const img=new Image();
    img.onload=()=>{
      const max=900,s=Math.min(1,max/Math.max(img.width,img.height));
      const w=Math.max(1,Math.round(img.width*s)),h=Math.max(1,Math.round(img.height*s));
      const cv=document.createElement('canvas');cv.width=w;cv.height=h;
      cv.getContext('2d').drawImage(img,0,0,w,h);
      const dataUrl=cv.toDataURL('image/jpeg',0.86),b64=dataUrl.split(',')[1];
      if(window.AndroidBridge)AndroidBridge.saveWidgetImage(__we.type,__we.id,b64);
      __we.photo=b64;wePreviewUpdate();
      showToast('Фото установлено на фон виджета');
    };
    img.src=reader.result;
  };
  reader.readAsDataURL(file);
}

/* ----- Mistral AI: photo of the schedule -> lessons ----- */
let __aiBusy=false;
const AI_STATIC_MODELS=[
  {id:'mistral-medium-latest',label:'Mistral Medium 3.5 — рекомендую',vision:true},
  {id:'mistral-large-4-0',label:'Mistral Large 4 — флагман',vision:true},
  {id:'mistral-large-2512',label:'Mistral Large 3',vision:true},
  {id:'mistral-small-2603',label:'Mistral Small 4 — быстрый',vision:true},
  {id:'mistral-small-latest',label:'Mistral Small · latest',vision:true},
  {id:'mistral-small-2506',label:'Mistral Small 3.2',vision:true},
  {id:'ministral-14b-2512',label:'Ministral 3 14B',vision:true},
  {id:'ministral-14b-latest',label:'Ministral 3 14B · latest',vision:true},
  {id:'ministral-8b-2512',label:'Ministral 3 8B',vision:true},
  {id:'ministral-8b-latest',label:'Ministral 3 8B · latest',vision:true},
  {id:'ministral-3b-2512',label:'Ministral 3 3B',vision:true},
  {id:'ministral-3b-latest',label:'Ministral 3 3B · latest',vision:true},
  {id:'codestral-latest',label:'Codestral — только код',vision:false},
  {id:'codestral-2508',label:'Codestral 25.08 — только код',vision:false}
];
function aiIsVision(id){return /^(mistral-(large|medium|small)|pixtral|ministral-(3b|8b|14b)|magistral|glm-5[.-]4|glm-5[.-]3-flash|deepseek-v4|voxtral)/i.test(String(id||''));}
function aiFirstVision(){
  const dyn=(window.__aiModels||[]).filter(m=>m&&m.id&&m.vision);
  if(dyn.length)return dyn[0].id;
  const st=AI_STATIC_MODELS.filter(m=>m.vision);
  return st.length?st[0].id:'mistral-medium-latest';
}
function aiGetKey(){
  try{if(window.AndroidBridge){const k=AndroidBridge.getMistralKey();if(k)return k;}}catch(e){}
  try{return localStorage.getItem('dayline.mistral.key')||'';}catch(e){return '';}
}
function aiGetModel(){
  try{if(window.AndroidBridge){const m=AndroidBridge.getMistralModel();if(m)return m;}}catch(e){}
  try{return localStorage.getItem('dayline.mistral.model')||'';}catch(e){return '';}
}
function aiSaveKey(key){
  try{localStorage.setItem('dayline.mistral.key',key);}catch(e){}
  try{if(window.AndroidBridge)AndroidBridge.saveMistralKey(key);}catch(e){}
}
function aiSaveModel(model){
  try{localStorage.setItem('dayline.mistral.model',model);}catch(e){}
  try{if(window.AndroidBridge)AndroidBridge.saveMistralModel(model);}catch(e){}
}
function aiModelOptionHTML(m,selected){
  return '<option value="'+esc(m.id)+'" '+(m.id===selected?'selected':'')+'>'+esc(m.label||m.id)+(m.vision?'':' · не видит фото')+'</option>';
}
function aiModelSelectHTML(selected){
  const groups=[
    {name:'Смотрят фото · рекомендуемые',list:AI_STATIC_MODELS.filter(m=>m.vision&&/medium|large|small-2603/.test(m.id))},
    {name:'Смотрят фото · Ministral',list:AI_STATIC_MODELS.filter(m=>m.vision&&/ministral/.test(m.id))},
    {name:'Смотрят фото · остальные',list:AI_STATIC_MODELS.filter(m=>m.vision&&!/medium|large|small-2603|ministral/.test(m.id))},
    {name:'Только текст (не для фото)',list:AI_STATIC_MODELS.filter(m=>!m.vision)}
  ];
  return groups.filter(g=>g.list.length).map(g=>'<optgroup label="'+g.name+'">'+g.list.map(m=>aiModelOptionHTML(m,selected)).join('')+'</optgroup>').join('');
}
function aiRefreshModels(){
  const key=($('aiKey')?$('aiKey').value:aiGetKey()).trim();
  if(!key){aiStatus('Введи API-ключ — и приложение подтянет все модели твоего ключа с api.mistral.ai/v1/models.',true);return;}
  try{localStorage.setItem('dayline.mistral.key',key);}catch(e){}
  try{if(window.AndroidBridge)AndroidBridge.saveMistralKey(key);}catch(e){}
  if(!window.AndroidBridge){aiStatus('Список моделей обновится в приложении DAYLINE.',true);return;}
  aiStatus('Загружаю список моделей твоего ключа…');
  try{AndroidBridge.listMistralModels(key);}catch(e){aiStatus('Не удалось запросить список: '+e,true);}
}
window.__daylineModelsCb=function(res){
  const sel=$('aiModel');if(!sel)return;
  if(!res||!res.ok){aiStatus('Не получил список моделей: '+String(res&&res.error||'ошибка')+'. Работает базовый список.',true);return;}
  const models=(res.models||[]).filter(m=>m&&m.id);
  if(!models.length){aiStatus('Mistral вернул пустой список моделей. Работает базовый список.',true);return;}
  window.__aiModels=models;
  const cur=sel.value;
  const vision=models.filter(m=>m.vision),text=models.filter(m=>!m.vision);
  let opts='<optgroup label="Смотрят фото">'+vision.map(m=>aiModelOptionHTML(m,cur)).join('')+'</optgroup>';
  if(text.length)opts+='<optgroup label="Только текст">'+text.map(m=>aiModelOptionHTML(m,cur)).join('')+'</optgroup>';
  sel.innerHTML=opts;
  if(cur&&!models.some(m=>m.id===cur))sel.insertAdjacentHTML('afterbegin','<option value="'+esc(cur)+'" selected>'+esc(cur)+' (сохранённая)</option>');
  if(!aiIsVision(sel.value)){const v=models.find(m=>m.vision);if(v)sel.value=v.id;}
  aiStatus('Готово: у твоего ключа '+models.length+' '+plural(models.length,'модель','модели','моделей')+'. Модели без пометки «не видит фото» читают расписание.');
};
function aiStatus(msg,isErr){
  const el=$('aiStatus');if(!el)return;
  el.textContent=msg;el.className='ai-status'+(isErr?' err':'');
}
function aiOpen(){
  if(!window.AndroidBridge){showToast('ИИ-импорт доступен в приложении DAYLINE');return;}
  const key=aiGetKey();
  const model=aiGetModel()||'mistral-medium-latest';
  __aiBusy=false;
  $('modalRoot').innerHTML=
    '<div class="modal-backdrop" data-action="backdrop-close"><section class="modal" role="dialog" aria-modal="true">'+
    '<div class="modal-head"><div><div class="modal-title">ИИ-импорт расписания</div>'+
    '<div class="modal-subtitle">Mistral AI прочитает фото расписания и заполнит уроки сама</div></div>'+
    '<button class="icon-btn" type="button" data-action="close-modal" aria-label="Закрыть">✕</button></div>'+
    '<div class="ai-grid">'+
    '<div class="field-group ai-full"><label class="field-label" for="aiKey">API-КЛЮЧ MISTRAL</label>'+
      '<input class="field" id="aiKey" type="password" autocomplete="off" placeholder="Ключ с platform.mistral.ai → API Keys" value="'+esc(key)+'">'+
      '<p class="note-rule">Ключ сохраняется в приложении (на этом устройстве) и уходит только в официальный API Mistral.</p></div>'+
    '<div class="field-group ai-full"><label class="field-label" for="aiModel">МОДЕЛЬ · подключены все модели Mistral</label>'+
      '<select class="field" id="aiModel">'+aiModelSelectHTML(model)+'</select>'+
      '<p class="note-rule">У каждой модели есть пометка: читает ли она фото. Расписание распознают модели с фото, остальные — нет.</p>'+
      '<div class="we-actions" style="margin-top:9px"><button class="btn small" type="button" data-action="ai-models">Обновить список моделей</button></div></div>'+
    '<div class="field-group"><label class="field-label" for="aiTarget">КУДА ЗАПИСАТЬ</label>'+
      '<select class="field" id="aiTarget">'+
      '<option value="day">'+DAYS[dayIndex(selectedDate)].name+' · '+dateHuman(selectedDate,{day:'numeric',month:'long'})+'</option>'+
      '<option value="week">Вся неделя (ПН–ВС)</option></select></div>'+
    '<div class="field-group ai-full"><label class="field-label" for="aiFile">ФОТО РАСПИСАНИЯ</label>'+
      '<input class="field" id="aiFile" type="file" accept="image/*"></div>'+
    '</div>'+
    '<div class="ai-status" id="aiStatus">'+(key?'Ключ на месте. Пришли фото — модель, которая видит фото, распознает уроки, время и кабинеты.':'Введи ключ один раз — приложение его сохранит.')+'</div>'+
    '<div class="modal-actions"><span></span><div class="modal-actions-right">'+
      '<button class="btn small" type="button" data-action="close-modal">Отмена</button>'+
      '<button class="btn primary small" type="button" data-action="ai-analyze">Проанализировать фото</button>'+
    '</div></div></section></div>';
  if(key&&window.AndroidBridge)aiRefreshModels();
}
function aiAnalyze(){
  if(__aiBusy)return;
  const key=($('aiKey')?$('aiKey').value:'').trim();
  if(!key){aiStatus('Нужен API-ключ Mistral. Создай его на platform.mistral.ai → API Keys.',true);return;}
  const file=$('aiFile')&&$('aiFile').files[0];
  if(!file){aiStatus('Сначала выбери фото расписания.',true);return;}
  aiSaveKey(key);
  let model=$('aiModel')?$('aiModel').value:'mistral-medium-latest';
  if(!aiIsVision(model)){
    const chosen=model;
    model=aiFirstVision();
    const sel=$('aiModel');if(sel)sel.value=model;
    aiStatus('Модель «'+chosen+'» не видит фото — использую «'+model+'».',false);
  }
  aiSaveModel(model);
  window.__aiTarget=$('aiTarget')?$('aiTarget').value:'day';
  __aiBusy=true;
  aiStatus('Готовлю фото…');
  const reader=new FileReader();
  reader.onload=()=>{
    const img=new Image();
    img.onload=()=>{
      const max=1540,s=Math.min(1,max/Math.max(img.width,img.height));
      const w=Math.max(1,Math.round(img.width*s)),h=Math.max(1,Math.round(img.height*s));
      const cv=document.createElement('canvas');cv.width=w;cv.height=h;
      cv.getContext('2d').drawImage(img,0,0,w,h);
      let b64=cv.toDataURL('image/jpeg',0.85).split(',')[1];
      if(b64.length>4500000)b64=cv.toDataURL('image/jpeg',0.7).split(',')[1];
      aiStatus('Mistral анализирует фото… обычно 10–40 секунд.');
      try{AndroidBridge.analyzeSchedulePhoto(key,model,b64);}
      catch(e){__aiBusy=false;aiStatus('Не удалось запустить анализ: '+e,true);}
    };
    img.onerror=()=>{__aiBusy=false;aiStatus('Не удалось открыть фото.',true);};
    img.src=reader.result;
  };
  reader.onerror=()=>{__aiBusy=false;aiStatus('Не удалось прочитать файл.',true);};
  reader.readAsDataURL(file);
}
function aiNormTime(v){
  const m=String(v||'').trim().match(/^(\d{1,2})[:.](\d{2})$/);
  if(!m)return null;
  const h=Number(m[1]),mi=Number(m[2]);
  if(h>23||mi>59)return null;
  return pad(h)+':'+pad(mi);
}
function aiCleanLesson(l){
  if(!l||typeof l!=='object')return null;
  const name=String(l.name||l.subject||'').trim().slice(0,80);
  const start=aiNormTime(l.start||l.from);
  const end=aiNormTime(l.end||l.to);
  if(!name||!start||!end||mins(end)<=mins(start))return null;
  return {id:uid(),name,start,end,room:String(l.room||'').trim().slice(0,40),
    teacher:String(l.teacher||'').trim().slice(0,80),color:COLORS[0]};
}
function aiParseContent(txt){
  if(!txt)throw new Error('пустой ответ модели');
  let clean=String(txt).replace(/```json/gi,'').replace(/```/g,'').trim();
  let obj=null;
  try{obj=JSON.parse(clean);}catch(e){
    const a=clean.indexOf('{'),b=clean.lastIndexOf('}');
    if(a>=0&&b>a)obj=JSON.parse(clean.slice(a,b+1));
  }
  if(!obj)throw new Error('модель вернула не JSON');
  if(obj.scope==='none')throw new Error('на фото не нашлось расписания уроков — сфотографируй чётче и ближе');
  if(obj.scope==='week'&&Array.isArray(obj.days)){
    const days=[];
    for(let i=0;i<7;i++){
      const arr=Array.isArray(obj.days[i])?obj.days[i]:[];
      days.push(arr.map(aiCleanLesson).filter(Boolean).sort((x,y)=>mins(x.start)-mins(y.start)));
    }
    return {scope:'week',days};
  }
  if(Array.isArray(obj.lessons)){
    const lessons=obj.lessons.map(aiCleanLesson).filter(Boolean).sort((x,y)=>mins(x.start)-mins(y.start));
    if(!lessons.length)throw new Error('не найдено ни одного урока на фото');
    return {scope:'day',lessons};
  }
  throw new Error('неожиданный формат ответа');
}
function aiShowPreview(parsed){
  __aiBusy=false;
  const target=window.__aiTarget||'day';
  let list='';
  if(parsed.scope==='week'){
    for(let i=0;i<7;i++){
      const arr=parsed.days[i]||[];
      list+='<div class="ai-day"><span><strong>'+DAYS[i].short+'</strong> · '+arr.length+' '+plural(arr.length,'урок','урока','уроков')+'</span>'+
        '<span style="color:#9aa397">'+(arr.length?esc(arr.map(l=>l.start+' '+l.name).join(', ')):'—')+'</span></div>';
    }
  }else{
    list=parsed.lessons.map(l=>'<div class="ai-lesson"><b>'+esc(l.name)+'</b> · '+l.start+'–'+l.end+
      (l.room?' · каб. '+esc(l.room):'')+(l.teacher?' · '+esc(l.teacher):'')+'</div>').join('');
  }
  const note=parsed.scope==='week'
    ? 'Модель прочитала неделю: будут заменены расписания всех 7 дней.'
    : 'Будет заменено расписание: '+DAYS[dayIndex(selectedDate)].name+', '+dateHuman(selectedDate,{day:'numeric',month:'long'})+'.';
  $('modalRoot').innerHTML=
    '<div class="modal-backdrop" data-action="backdrop-close"><section class="modal" role="dialog" aria-modal="true">'+
    '<div class="modal-head"><div><div class="modal-title">Что прочитала Мистраль</div>'+
    '<div class="modal-subtitle">'+note+'</div></div>'+
    '<button class="icon-btn" type="button" data-action="close-modal" aria-label="Закрыть">✕</button></div>'+
    '<div class="ai-list">'+list+'</div>'+
    '<div class="modal-actions"><span></span><div class="modal-actions-right">'+
      '<button class="btn small" type="button" data-action="ai-back">Назад</button>'+
      '<button class="btn primary small" type="button" data-action="ai-apply">Записать в расписание</button>'+
    '</div></div></section></div>';
}
function aiApply(){
  const p=window.__aiParsed;
  if(!p){closeModal();return;}
  const target=window.__aiTarget||'day';
  if(p.scope==='week'&&target==='day'){
    const idx=dayIndex(selectedDate);
    data.schedules[idx]=(p.days[idx]||[]).slice();
    showToast('Расписание на день записано по фото');
  }else if(p.scope==='week'){
    for(let i=0;i<7;i++)data.schedules[i]=(p.days[i]||[]).slice();
    showToast('Расписание на неделю записано по фото');
  }else{
    data.schedules[dayIndex(selectedDate)]=p.lessons.slice();
    showToast('Расписание записано по фото');
  }
  saveData();closeModal();setView('schedule');render();
}
window.__daylineMistralCb=function(res){
  if(!res){__aiBusy=false;aiStatus('Пустой ответ от приложения.',true);return;}
  if(!res.ok){
    __aiBusy=false;
    let msg=String(res.error||'Неизвестная ошибка');
    if(msg.indexOf('404')>=0)msg+=' · Модель недоступна — открой список моделей и выбери другую.';
    else if(msg.indexOf('429')>=0)msg+=' · Слишком много запросов — подожди минуту и попробуй снова.';
    else if(msg.indexOf('401')>=0||msg.indexOf('403')>=0)msg+=' · Похоже, ключ неверный — проверь его на platform.mistral.ai.';
    aiStatus(msg,true);return;
  }
  try{
    const parsed=aiParse(res.content);
    window.__aiParsed=parsed;
    aiShowPreview(parsed);
  }catch(e){
    __aiBusy=false;
    aiStatus('Не удалось разобрать ответ модели: '+e.message+'. Попробуй другое фото или модель.',true);
  }
};
function aiParse(content){return aiParseContent(content);}

document.addEventListener('click',function(e){
  const chip=e.target.closest('[data-we-type]');
  if(chip){weSwitchType(chip.dataset.weType);return;}
  const act=e.target.closest('[data-action]');
  if(!act)return;
  const action=act.dataset.action;
  if(action==='we-save')weSave();
  else if(action==='we-reset'){
    if(window.AndroidBridge)AndroidBridge.resetWidgetStyle(__we.type,__we.id);
    render();showToast('Настройки сброшены к макету');
  }
  else if(action==='ai-import')aiOpen();
  else if(action==='ai-models')aiRefreshModels();
  else if(action==='ai-analyze')aiAnalyze();
  else if(action==='ai-apply')aiApply();
  else if(action==='ai-back')aiOpen();
  else if(action==='quote-next'){const kind=act.dataset.kind||'before';__quoteShift[kind]=(__quoteShift[kind]||0)+1;render();}
  else if(action==='we-photo-clear'){
    if(window.AndroidBridge)AndroidBridge.clearWidgetImage(__we.type,__we.id);
    __we.photo='';wePreviewUpdate();showToast('Фото убрано');
  }
});
document.addEventListener('input',function(e){
  if(e.target.matches('[data-we-widget],[data-we-role]')){
    const outId=e.target.dataset.weOut;
    if(outId){const o=$(outId);if(o)o.textContent=e.target.value+(e.target.dataset.weSuffix||'');}
    wePreviewUpdate();
  }
});
document.addEventListener('change',function(e){
  if(e.target.id==='weInstance'){__we.id=Number(e.target.value)||0;render();return;}
  if(e.target.hasAttribute&&e.target.hasAttribute('data-we-photo')){
    if(e.target.files&&e.target.files[0])wePhotoUpload(e.target.files[0]);
    return;
  }
  if(e.target.matches('[data-we-widget],[data-we-role]'))wePreviewUpdate();
});
"""


def widget_editor_view_fn() -> str:
    return r"""
function widgetEditorView(){
  weLoad();
  const t=__we.type, T=WE_TYPES[t], init=__we.init;
  const ids=window.AndroidBridge?JSON.parse(AndroidBridge.getWidgetIds(t)||'[]'):[];
  const instOpts=ids.map((id,i)=>'<option value="'+id+'" '+(id===__we.id?'selected':'')+'>Экземпляр '+(i+1)+' · id '+id+'</option>').join('');
  const instSelect='<select class="field" id="weInstance"><option value="0" '+(__we.id===0?'selected':'')+'>По умолчанию (новые виджеты)</option>'+instOpts+'</select>';
  const chips=WE_ORDER.map(k=>'<button type="button" class="we-chip '+(k===t?'active':'')+'" data-we-type="'+k+'">'+WE_TYPES[k].label+'</button>').join('');
  const fontNote='<p class="we-note">Шрифт применяется ко всему виджету, начертание — тоже. Для каждого текста ниже можно переопределить шрифт, начертание, цвет, размер, расположение и видимость. Настройки действуют для выбранного экземпляра виджета.</p>';
  return pageHeading('ПЕРСОНАЛИЗАЦИЯ','Редактор виджетов','Шрифты, размеры, цвета и расположение каждого текста — на максимум.',
      '<button class="btn small" data-view="widgets">Назад</button>')+
    '<div class="we-types">'+chips+'</div>'+
    '<div class="we-preview-wrap"><div class="setting-title" style="margin-bottom:10px">Предпросмотр · '+T.label+'</div>'+
      '<div id="wePreview">'+wePreviewHTML()+'</div>'+
      '<p class="we-note">Фото-фон и точные пропорции видно на самом виджете домашнего экрана.</p></div>'+
    '<section class="panel setting-card" style="margin-bottom:12px"><div class="setting-title">Экземпляр виджета</div>'+
      '<p class="setting-copy">Настройки применяются к выбранному виджету на домашнем экране. «По умолчанию» — база для новых виджетов.</p>'+
      instSelect+
      '<div class="we-actions"><button class="btn primary" data-action="we-save">Сохранить</button>'+
      '<button class="btn" data-action="we-reset">Сбросить</button>'+
      '<button class="btn" data-view="widgets">К списку виджетов</button></div></section>'+
    '<section class="panel setting-card" style="margin-bottom:12px"><div class="setting-title">Шрифт и фон виджета</div>'+
      '<div style="height:11px"></div>'+weWidgetControls(init)+fontNote+'</section>'+
    '<section class="panel setting-card"><div class="setting-title">Каждый текст отдельно</div>'+
      '<p class="setting-copy">Раскрой любой элемент: цвет, размер, межбуквенный интервал, положение букв, шрифт, начертание и видимость.</p>'+
      weElementControls(t)+'</section>';
}
"""


AI_CARD = (
    '<section class="panel setting-card"><div class="setting-title">🤖 ИИ-импорт расписания · Mistral AI</div>'
    '<p class="setting-copy">Сфотографируй расписание — Мистраль прочитает фото и сама заполнит уроки: предметы, время, кабинеты. '
    'Подключены все модели Mistral: у каждой видно, читает ли она фото, а кнопка «Обновить список» подтягивает модели твоего ключа. '
    'API-ключ сохраняется в приложении.</p>'
    '<div class="setting-actions"><button class="btn primary" data-action="ai-import">Загрузить фото расписания</button></div></section>'
)

QUOTES_JS = r"""
/* ----- Мотивационные цитаты: до и после уроков ----- */
const QUOTES_BEFORE=[
  {t:'Успех — это сумма маленьких усилий, которые повторяются день за днём.',a:'Роберт Кольер'},
  {t:'Гений — это один процент вдохновения и девяносто девять процентов пота.',a:'Томас Эдисон'},
  {t:'Талант без работы — просто талантливое оправдание.',a:''},
  {t:'Каждый разобранный сегодня пример — минус одна паника на контрольной.',a:''},
  {t:'Дисциплина — делать работу даже тогда, когда настроение ушло.',a:''},
  {t:'Мечта без действий — будильник, который ты всё время выключаешь.',a:''},
  {t:'Через час ты пожалеешь, что не начал именно этот час. Начни сейчас.',a:''},
  {t:'Мозг качается как мышцы: трудно сегодня — сильно завтра.',a:''},
  {t:'Никто не сделает за тебя. И это отличная новость: всё решаешь ты.',a:''},
  {t:'Сложный урок сегодня — лёгкий экзамен завтра.',a:''},
  {t:'Начни некрасиво. Начни страшно. Просто начни — остальное приложится.',a:''},
  {t:'Пахать — не значит выживать. Это значит строить себя.',a:''},
  {t:'Один шаг сейчас стоит десяти обещаний «с понедельника».',a:''},
  {t:'Работа побеждает всё, когда всё остальное уже устало.',a:''},
  {t:'Твои результаты — это календарь твоих привычек.',a:''},
  {t:'Быстрых путей нет. Есть путь, и на нём надо идти.',a:''},
  {t:'Успех любит тех, кто в это время ещё работает.',a:''},
  {t:'Маленький прогресс каждый день — огромный прогресс через год.',a:''},
  {t:'Лень — привычка отдыхать до работы. Поменяй порядок.',a:''},
  {t:'Сделай то, что должен, — и получишь то, что хочешь.',a:''}
];
const QUOTES_AFTER=[
  {t:'Уроки сделаны — это не финиш, это трамплин.',a:''},
  {t:'Чемпионы тренируются после того, как все ушли домой.',a:''},
  {t:'Один час вечером делает завтрашнее утро заметно легче.',a:''},
  {t:'Сегодня ты сделал больше, чем вчера? Ты уже обогнал вчерашнего себя.',a:''},
  {t:'Мало хотеть успеха — пахай так, чтобы успех тебя заметил.',a:''},
  {t:'Свободный вечер — не награда, а ещё одно окно возможностей.',a:''},
  {t:'Даже самый длинный день заканчивается. Доделай главное — и будь горд собой.',a:''},
  {t:'Повторение — мать учения, а регулярность — отец мастерства.',a:''},
  {t:'Пока другие отдыхают, ты приобретаешь. Потом они будут спрашивать, как ты это сделал.',a:''},
  {t:'Не откладывай на завтра то, что сделает тебя сильнее сегодня.',a:''},
  {t:'Работа, сделанная вовремя, — это свобода вечером.',a:''},
  {t:'Успех — это привычка. Тренируй её каждый день.',a:''},
  {t:'Пахарь не ждёт настроения — он создаёт его работой.',a:''},
  {t:'Победи себя один раз вечером — и утром победишь весь день.',a:''},
  {t:'Каждая решённая задача — кирпич в твоём будущем.',a:''},
  {t:'Ты не устал. Ты только разогрелся.',a:''},
  {t:'Дисциплина сегодня — это свобода завтра.',a:''},
  {t:'Сделанное сегодня — уже завтрашний успех.',a:''},
  {t:'Отдохни пятнадцать минут — и сделай ещё один шаг вперёд.',a:''},
  {t:'Трудно? Значит, ты растёшь. Легко было бы у всех.',a:''}
];
let __quoteShift={before:0,after:0};
function quoteBannerHTML(date,kind){
  const arr=kind==='after'?QUOTES_AFTER:QUOTES_BEFORE;
  let seed=0;const s=String(date)+'-'+kind;
  for(let i=0;i<s.length;i++)seed=(seed*31+s.charCodeAt(i))>>>0;
  const q=arr[(seed+(__quoteShift[kind]||0))%arr.length];
  const title=kind==='after'?'ПОСЛЕ УРОКОВ · ПАХАТЬ ДАЛЬШЕ':'ЗАРЯД ПЕРЕД УРОКАМИ';
  const hint=q.a?esc(q.a):'нажми — покажу ещё';
  return '<div class="quote-banner '+(kind==='after'?'after':'')+'" data-action="quote-next" data-kind="'+kind+'" role="button" tabindex="0"><div class="quote-label">'+title+'</div><div class="quote-text">«'+esc(q.t)+'»</div><div class="quote-author">'+hint+'</div></div>';
}
"""

EXTRA_CSS = """
/* Нижняя навигация: восстановлена для телефона */
.sidebar{display:none!important}
.mobile-nav{position:fixed!important;z-index:20!important;display:grid!important;grid-template-columns:repeat(5,1fr)!important;left:0;right:0;top:auto!important;bottom:0;padding:7px 8px max(8px,env(safe-area-inset-bottom));background:rgba(250,251,248,.94);border-top:1px solid var(--line);backdrop-filter:blur(18px)}
.mobile-nav .nav-btn{display:flex!important;flex-direction:column;align-items:center;gap:3px;padding:6px 2px;border-radius:12px;color:#7b8578;font-size:9px;font-weight:700;letter-spacing:.04em;background:transparent}
.mobile-nav .nav-btn.active{background:#eef2e7;color:#5d6b52}
.app-shell{padding-bottom:88px!important}
.toast{bottom:88px!important}
/* Мотивационные цитаты до и после уроков */
.quote-banner{margin:10px 0;padding:13px 16px;border-radius:14px;background:linear-gradient(135deg,#f4f7ef,#eef3e6);border:1px solid #e3eada;cursor:pointer;user-select:none}
.quote-banner:active{filter:brightness(.97)}
.quote-banner.after{background:linear-gradient(135deg,#f7f4ea,#f1ecdd);border-color:#e9e2cd}
.quote-label{font-size:8.5px;font-weight:800;letter-spacing:.14em;color:#8b9877}
.quote-banner.after .quote-label{color:#a08d5f}
.quote-text{margin-top:6px;font-size:13px;line-height:1.45;color:#3d463b;font-weight:600;font-style:italic}
.quote-author{margin-top:5px;font-size:9px;color:#98a48e}
"""

EDITOR_PROMO = (
    '<div class="panel setting-card" style="margin-bottom:13px;background:linear-gradient(145deg,#f8faf6,#f1f4ee)">'
    '<div class="setting-title">🎨 Редактор виджетов</div>'
    '<p class="setting-copy" style="margin-bottom:10px">Шрифт, размер, цвет, расположение и видимость каждого текста — '
    'для всех восьми виджетов и каждого экземпляра отдельно. Плюс фото на фоне.</p>'
    '<button class="btn primary" data-view="widget-editor">Открыть редактор</button></div>'
)


def main():
    print("patch_editor_mistral: start")

    # -- fonts ------------------------------------------------------------
    available_fonts = [("sans", "Roboto", "sans-serif", False),
                       ("condensed", "Roboto Condensed", "sans-serif-condensed", False),
                       ("light", "Roboto Light", "sans-serif-light", False),
                       ("medium", "Roboto Medium", "sans-serif-medium", False),
                       ("black", "Roboto Black", "sans-serif-black", False),
                       ("mono", "Моноширинный", "monospace", False),
                       ("serif", "Serif", "serif", False)]
    # Шрифты Montserrat и JetBrains Mono скачиваются с реальными начертаниями
    # (bundled fonts: res/font для виджетов + assets/fonts для предпросмотра)
    available_fonts += download_fonts()

    # -- styles.xml: WF_<font>_<style> text appearances --------------------
    styles_path = RES / "values/styles.xml"
    styles = styles_path.read_text(encoding="utf-8")
    if "WF_sans_n" not in styles:
        entries = []
        for font_id, _label, family, _bundled in available_fonts:
            for style_key, style_attr in (("n", "normal"), ("b", "bold"), ("i", "italic"), ("bi", "bold|italic")):
                entries.append(
                    f'    <style name="WF_{font_id}_{style_key}">'
                    f'<item name="android:fontFamily">{family}</item>'
                    f'<item name="android:textStyle">{style_attr}</item></style>'
                )
        block = "\n".join(entries) + "\n"
        styles = replace_once(styles, "</resources>", block + "</resources>", "styles.xml")
        styles_path.write_text(styles, encoding="utf-8")
    print("  styles: WF_* text appearances added")

    # -- layouts ----------------------------------------------------------
    for name, content in LAYOUTS.items():
        (RES / "layout" / name).write_text(content, encoding="utf-8")
    print(f"  layouts: {len(LAYOUTS)} widget layouts wrapped with photo layer")

    # -- WidgetViews: apply styles right before publishing -----------------
    views_path = WIDGETS / "WidgetViews.java"
    views = views_path.read_text(encoding="utf-8")
    views = replace_once(
        views,
        "        applyCompactStyle(c, v, id);\n        return v;",
        "        return v;",
        "WidgetViews: compact style call",
    )
    views = replace_once(
        views,
        "            else views = summary(context, s, id);\n            manager.updateAppWidget(id, views);",
        "            else views = summary(context, s, id);\n"
        "            WidgetStyler.applyFor(context, views, provider, id);\n"
        "            manager.updateAppWidget(id, views);",
        "WidgetViews: styler dispatch",
    )
    views_path.write_text(views, encoding="utf-8")

    # -- WidgetStyler.java -------------------------------------------------
    styler = WIDGET_STYLER
    styler = styler.replace("__JAVA_ROLES__", JAVA_ROLES.rstrip())
    styler = styler.replace("__JAVA_ROLE_STYLE__", java_role_style())
    styler = styler.replace("__JAVA_STYLE_RES__", java_style_res(available_fonts))
    styler = styler.replace("__JAVA_IS_BUNDLED__", java_is_bundled(available_fonts))
    (WIDGETS / "WidgetStyler.java").write_text(styler, encoding="utf-8")
    print("  java: WidgetStyler.java written")

    # -- MistralClient.java ------------------------------------------------
    (JAVA / "MistralClient.java").write_text(MISTRAL_CLIENT, encoding="utf-8")
    print("  java: MistralClient.java written")

    # -- MainActivity: bridge ---------------------------------------------
    main_path = JAVA / "MainActivity.java"
    main = main_path.read_text(encoding="utf-8")
    for needed in ("import android.appwidget.AppWidgetManager;\n", "import android.content.ComponentName;\n",
                   "import android.graphics.Bitmap;\n", "import android.graphics.BitmapFactory;\n"):
        if needed not in main:
            main = replace_once(main, "import android.app.Activity;\n", "import android.app.Activity;\n" + needed,
                                "MainActivity import " + needed.strip())
    bridge = '''        @JavascriptInterface
        public String getWidgetIds(String type) {
            Class<?> provider = ru.charon.dayline.widgets.WidgetStyler.providerFor(type);
            if (provider == null) return "[]";
            int[] ids = AppWidgetManager.getInstance(MainActivity.this)
                    .getAppWidgetIds(new ComponentName(MainActivity.this, provider));
            StringBuilder out = new StringBuilder("[");
            for (int i = 0; i < ids.length; i++) {
                if (i > 0) out.append(",");
                out.append(ids[i]);
            }
            return out.append("]").toString();
        }

        @JavascriptInterface
        public String loadWidgetStyle(String type, int id) {
            Class<?> provider = ru.charon.dayline.widgets.WidgetStyler.providerFor(type);
            if (provider == null) return "";
            return getSharedPreferences("dayline_widget_styles", MODE_PRIVATE)
                    .getString("tstyle_" + type + "_" + Math.max(0, id), "");
        }

        @JavascriptInterface
        public void saveWidgetStyle(String type, int id, String json) {
            Class<?> provider = ru.charon.dayline.widgets.WidgetStyler.providerFor(type);
            if (provider == null) return;
            int wid = Math.max(0, id);
            getSharedPreferences("dayline_widget_styles", MODE_PRIVATE)
                    .edit().putString("tstyle_" + type + "_" + wid, json == null ? "" : json).apply();
            updateWidgetNow(provider, wid);
        }

        @JavascriptInterface
        public void resetWidgetStyle(String type, int id) {
            Class<?> provider = ru.charon.dayline.widgets.WidgetStyler.providerFor(type);
            if (provider == null) return;
            int wid = Math.max(0, id);
            getSharedPreferences("dayline_widget_styles", MODE_PRIVATE)
                    .edit().remove("tstyle_" + type + "_" + wid).apply();
            updateWidgetNow(provider, wid);
        }

        @JavascriptInterface
        public String getWidgetImage(String type, int id) {
            Class<?> provider = ru.charon.dayline.widgets.WidgetStyler.providerFor(type);
            if (provider == null) return "";
            String path = ru.charon.dayline.widgets.WidgetStyler.readImagePath(MainActivity.this, type, Math.max(0, id));
            return path == null ? "" : ru.charon.dayline.widgets.WidgetStyler.imageToBase64(path);
        }

        @JavascriptInterface
        public void saveWidgetImage(String type, int id, String base64) {
            Class<?> provider = ru.charon.dayline.widgets.WidgetStyler.providerFor(type);
            if (provider == null) return;
            try {
                int wid = Math.max(0, id);
                byte[] bytes = android.util.Base64.decode(base64, android.util.Base64.DEFAULT);
                Bitmap decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
                if (decoded == null) return;
                float scale = Math.min(1f, Math.min(900f / decoded.getWidth(), 900f / decoded.getHeight()));
                Bitmap scaled = scale < 1f ? Bitmap.createScaledBitmap(decoded,
                        Math.max(1, Math.round(decoded.getWidth() * scale)),
                        Math.max(1, Math.round(decoded.getHeight() * scale)), true) : decoded;
                File dir = new File(getFilesDir(), "widget-backgrounds");
                if (!dir.exists()) dir.mkdirs();
                File target = new File(dir, type + "-" + wid + ".jpg");
                FileOutputStream stream = new FileOutputStream(target);
                scaled.compress(Bitmap.CompressFormat.JPEG, 86, stream);
                stream.flush();
                stream.close();
                if (scaled != decoded) scaled.recycle();
                decoded.recycle();
                getSharedPreferences("dayline_widget_styles", MODE_PRIVATE)
                        .edit().putString("image_" + type + "_" + wid, target.getAbsolutePath()).apply();
                updateWidgetNow(provider, wid);
            } catch (Exception ignored) { }
        }

        @JavascriptInterface
        public void clearWidgetImage(String type, int id) {
            Class<?> provider = ru.charon.dayline.widgets.WidgetStyler.providerFor(type);
            if (provider == null) return;
            int wid = Math.max(0, id);
            getSharedPreferences("dayline_widget_styles", MODE_PRIVATE)
                    .edit().remove("image_" + type + "_" + wid).apply();
            File target = new File(new File(getFilesDir(), "widget-backgrounds"), type + "-" + wid + ".jpg");
            if (target.exists()) target.delete();
            File legacy = new File(new File(getFilesDir(), "widget-backgrounds"), "compact-" + wid + ".jpg");
            if (legacy.exists() && "compact".equals(type)) legacy.delete();
            updateWidgetNow(provider, wid);
        }

        @JavascriptInterface
        public void analyzeSchedulePhoto(String apiKey, String model, String imageBase64) {
            ru.charon.dayline.MistralClient.analyze(MainActivity.this, webView, apiKey, model, imageBase64);
        }

        @JavascriptInterface
        public void listMistralModels(String apiKey) {
            ru.charon.dayline.MistralClient.listModels(MainActivity.this, webView, apiKey);
        }

        @JavascriptInterface
        public void saveMistralKey(String key) {
            getSharedPreferences("dayline_ai", MODE_PRIVATE).edit()
                    .putString("mistral_key", key == null ? "" : key).apply();
        }

        @JavascriptInterface
        public String getMistralKey() {
            return getSharedPreferences("dayline_ai", MODE_PRIVATE).getString("mistral_key", "");
        }

        @JavascriptInterface
        public void saveMistralModel(String model) {
            getSharedPreferences("dayline_ai", MODE_PRIVATE).edit()
                    .putString("mistral_model", model == null ? "" : model).apply();
        }

        @JavascriptInterface
        public String getMistralModel() {
            return getSharedPreferences("dayline_ai", MODE_PRIVATE).getString("mistral_model", "");
        }

        private void updateWidgetNow(Class<?> provider, int wid) {
            if (wid > 0) ru.charon.dayline.widgets.WidgetViews.update(MainActivity.this, provider, new int[]{wid});
            else ru.charon.dayline.widgets.WidgetViews.updateAll(MainActivity.this);
        }

'''
    anchor = "        @JavascriptInterface\n        public void saveBackup(String filename, String base64Content) {"
    main = replace_once(main, anchor, bridge + anchor, "MainActivity bridge")
    main_path.write_text(main, encoding="utf-8")
    print("  java: MainActivity bridge extended")

    # -- Manifest: INTERNET ------------------------------------------------
    manifest_path = PROJECT / "app/src/main/AndroidManifest.xml"
    manifest = manifest_path.read_text(encoding="utf-8")
    if "android.permission.INTERNET" not in manifest:
        manifest = replace_once(
            manifest,
            '    <uses-permission android:name="android.permission.RECEIVE_BOOT_COMPLETED" />\n',
            '    <uses-permission android:name="android.permission.RECEIVE_BOOT_COMPLETED" />\n'
            '    <uses-permission android:name="android.permission.INTERNET" />\n',
            "AndroidManifest INTERNET",
        )
        manifest_path.write_text(manifest, encoding="utf-8")
        print("  manifest: INTERNET permission added")

    # -- version bump ------------------------------------------------------
    gradle_path = PROJECT / "app/build.gradle.kts"
    gradle = gradle_path.read_text(encoding="utf-8")
    gradle = replace_once(gradle, "versionCode = 2", "versionCode = 6", "versionCode")
    gradle = replace_once(gradle, 'versionName = "1.1.0"', 'versionName = "1.4.0"', "versionName")
    gradle_path.write_text(gradle, encoding="utf-8")

    # -- WidgetViews.java: «+ ещё 5 урока» -> правильное склонение ----------------
    wviews = WIDGETS / "WidgetViews.java"
    wv = wviews.read_text(encoding="utf-8")
    wv = replace_once(
        wv,
        '(s.count - 4) + " урока"',
        '(s.count - 4) + " " + pluralLessons(s.count - 4)',
        "WidgetViews plural",
    )
    wviews.write_text(wv, encoding="utf-8")
    print("  java: WidgetViews plural fixed")

    # -- Web UI ------------------------------------------------------------
    html_path = ASSETS / "index.html"
    html = html_path.read_text(encoding="utf-8")

    # грамматика сводки: «5 промежутка» -> «5 промежутков» и т.п.
    html = replace_once(
        html,
        "`${Math.max(0,s.count-1)} промежутка между уроками`",
        "`${Math.max(0,s.count-1)} ${plural(Math.max(0,s.count-1),'промежуток','промежутка','промежутков')} между уроками`",
        "gaps plural",
    )

    # v1.3 добавил в приложение редактор виджетов и ИИ-импорт, им нужна навигация:
    # старый режим «только редактор уроков» прятал и сайдбар, и мобильное меню.
    html = replace_once(
        html,
        ".sidebar,.mobile-nav{display:none!important}",
        ".sidebar{display:none!important}",
        "nav re-enable",
    )
    # и он же прятал блоки-виджеты на главной и переключатель «Доступные виджеты»
    html = replace_once(
        html,
        ".widget-grid,.widget-picker-grid{display:none!important}\n",
        "",
        "home widgets re-enable",
    )

    html = replace_once(html, "</head>", "<style>" + EDITOR_CSS + EXTRA_CSS + "\n</style>\n</head>", "index.html css")

    js_block = (
        EDITOR_JS
        .replace("__WE_FONTS_JSON__", json.dumps(
            [{"id": f[0], "label": f[1]} for f in available_fonts], ensure_ascii=False))
        .replace("__WE_ORDER_JSON__", json.dumps(WE_ORDER, ensure_ascii=False))
        .replace("__WE_TYPES_JSON__", json.dumps(WE_TYPES, ensure_ascii=False))
        .replace("__WE_DEFAULTS_JSON__", json.dumps(WE_DEFAULTS, ensure_ascii=False))
        .replace("__WE_ROLE_STYLE_JSON__", json.dumps(
            {f"{t}.{r}": s for t, roles in ROLE_STYLE.items() for r, s in roles.items()}, ensure_ascii=False))
    )
    html = replace_once(html, "function render(){", widget_editor_view_fn() + js_block + QUOTES_JS + "\nfunction render(){",
                        "index.html js injection")

    old_render = ("root.innerHTML=activeView==='notes'?notesView():activeView==='widgets'?widgetsView():"
                  "activeView==='compact-editor'?compactWidgetEditorView():activeView==='settings'?settingsView():"
                  "activeView==='home'?homeView():scheduleView();if(activeView==='compact-editor')compactPreviewUpdate();}")
    new_render = ("root.innerHTML=activeView==='notes'?notesView():activeView==='widgets'?widgetsView():"
                  "activeView==='widget-editor'?widgetEditorView():"
                  "activeView==='compact-editor'?compactWidgetEditorView():activeView==='settings'?settingsView():"
                  "activeView==='home'?homeView():scheduleView();"
                  "if(activeView==='compact-editor')compactPreviewUpdate();"
                  "if(activeView==='widget-editor')weAfterRender();}")
    html = replace_once(html, old_render, new_render, "index.html render chain")

    # Мотивационные цитаты до и после списка уроков
    old_list = 'return `<section class="panel schedule-list">${html}</section>`;'
    new_list = ("return quoteBannerHTML(date,'before')+`<section class=\"panel schedule-list\">${html}</section>`"
                "+quoteBannerHTML(date,'after');")
    html = replace_once(html, old_list, new_list, "index.html schedule quotes")

    # Entry point: widgets view
    old_widgets_head = '<div class="section-head" style="margin-top:3px"><h2 class="section-title">Доступные виджеты</h2>'
    html = replace_once(html, old_widgets_head, EDITOR_PROMO + old_widgets_head, "index.html widgets entry")

    # Retire the old compact-only editor section (superseded by the universal one)
    old_compact_section = (
        '<div class="section-head"><h2 class="section-title">Виджет 2×1</h2>'
        '<button class="btn primary small" data-view="compact-editor">Настроить внешний вид</button></div>'
        '<p class="section-note" style="margin:-6px 0 14px">Фон, фото, цвета, текст, размеры и отображение элементов компактного виджета.</p>'
    )
    html = replace_once(html, old_compact_section, "", "index.html old compact section")

    # Entry point: schedule view (AI import)
    old_copy_btn = '<button class="btn" data-action="copy-day">${icon(\'copy\')} Копировать</button>'
    html = replace_once(
        html, old_copy_btn,
        old_copy_btn + '<button class="btn soft" data-action="ai-import">🤖 По фото · Mistral</button>',
        "index.html ai button (schedule)",
    )

    # Entry point: settings view (AI card)
    old_install_card = '<section class="panel setting-card"><div class="setting-title">Установка приложения</div>'
    html = replace_once(html, old_install_card, AI_CARD + old_install_card, "index.html ai card (settings)")

    html_path.write_text(html, encoding="utf-8")
    print("  web: widget editor + Mistral AI UI injected")
    print("patch_editor_mistral: done")


if __name__ == "__main__":
    main()
