from pathlib import Path
import re

project = Path("dayline-android-project")
java_root = project / "app/src/main/java/ru/charon/dayline/widgets"
res_root = project / "app/src/main/res"

def replace_once(source: str, old: str, new: str, where: str) -> str:
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{where}: expected one occurrence, found {count}: {old[:90]!r}")
    return source.replace(old, new, 1)

# One shared data model; separate Android widget provider and layout for true 2x1.
widget_views = java_root / "WidgetViews.java"
s = widget_views.read_text(encoding="utf-8")
start = s.index("    private static RemoteViews nextLesson(")
end = s.index("    private static RemoteViews timer(", start)

next_method = """    private static RemoteViews nextLesson(Context c, WidgetDataStore.Snapshot s, int id) {
        RemoteViews v = base(c, R.layout.widget_next_lesson, id);
        boolean inLesson = s.state == WidgetDataStore.State.LESSON && s.current != null;
        boolean onBreak = s.state == WidgetDataStore.State.BREAK && s.next != null;
        boolean beforeSchool = s.state == WidgetDataStore.State.BEFORE && s.next != null;
        WidgetDataStore.Lesson featured = inLesson ? s.current : s.next;
        String caption = inLesson ? "СЕЙЧАС ИДЁТ УРОК" : onBreak ? "ПЕРЕМЕНА · ДО КОНЦА" : beforeSchool ? "СЛЕДУЮЩИЙ УРОК" : s.state == WidgetDataStore.State.DONE ? "НА СЕГОДНЯ ВСЁ" : "РАСПИСАНИЕ";
        v.setTextViewText(R.id.widget_caption, caption);
        v.setTextViewText(R.id.widget_subject, featured != null ? featured.name : (s.state == WidgetDataStore.State.DONE ? "Уроки закончились" : "Добавь расписание"));
        v.setTextViewText(R.id.widget_room, featured != null ? (room(featured).trim().isEmpty() ? " " : room(featured).trim()) : "Открой DAYLINE");
        v.setTextViewText(R.id.widget_start, inLesson ? "до " + s.current.end : featured != null ? featured.start : "—");
        String stateLine = inLesson ? "ДО КОНЦА УРОКА" : onBreak ? "СЛЕДУЮЩИЙ УРОК · " + s.next.start : beforeSchool ? "НАЧАЛО В " + s.next.start : s.state == WidgetDataStore.State.DONE ? "МОЖНО ОТДЫХАТЬ" : "DAYLINE";
        v.setTextViewText(R.id.widget_state, stateLine);
        if (inLesson || onBreak || beforeSchool) setChronometer(v, R.id.widget_chronometer, R.id.widget_timer_fallback, s.remainingMillis);
        else {
            v.setViewVisibility(R.id.widget_chronometer, android.view.View.GONE);
            v.setViewVisibility(R.id.widget_timer_fallback, android.view.View.GONE);
        }
        return v;
    }

"""
compact_method = next_method.replace("nextLesson(", "compactNextLesson(", 1).replace(
    "R.layout.widget_next_lesson", "R.layout.widget_next_lesson_compact", 1
).replace(
    '"СЕЙЧАС ИДЁТ УРОК"', '"СЕЙЧАС УРОК"'
).replace(
    '"ПЕРЕМЕНА · ДО КОНЦА"', '"ПЕРЕМЕНА · ДО КОНЦА"'
).replace(
    '"СЛЕДУЮЩИЙ УРОК"', '"СЛЕДУЮЩИЙ"'
)
s = s[:start] + next_method + compact_method + s[end:]

provider_array = "NowNextWidgetProvider.class, NextLessonWidgetProvider.class, BreakWidgetProvider.class,"
s = replace_once(
    s, provider_array,
    "NowNextWidgetProvider.class, NextLessonWidgetProvider.class, CompactNextLessonWidgetProvider.class, BreakWidgetProvider.class,",
    "WidgetViews provider registry"
)
dispatch = "            else if (provider == NextLessonWidgetProvider.class) views = nextLesson(context, s, id);\n            else if (provider == BreakWidgetProvider.class) views = timer(context, s, id);"
s = replace_once(
    s, dispatch,
    "            else if (provider == NextLessonWidgetProvider.class) views = nextLesson(context, s, id);\n            else if (provider == CompactNextLessonWidgetProvider.class) views = compactNextLesson(context, s, id);\n            else if (provider == BreakWidgetProvider.class) views = timer(context, s, id);",
    "WidgetViews renderer dispatch"
)
widget_views.write_text(s, encoding="utf-8")

# The alarm/update registry must know about the extra provider too.
updater = java_root / "WidgetUpdater.java"
u = updater.read_text(encoding="utf-8")
u = replace_once(
    u, provider_array,
    "NowNextWidgetProvider.class, NextLessonWidgetProvider.class, CompactNextLessonWidgetProvider.class, BreakWidgetProvider.class,",
    "WidgetUpdater provider registry"
)
updater.write_text(u, encoding="utf-8")

# A new concrete provider gives Android a separate item in the widget picker.
(java_root / "CompactNextLessonWidgetProvider.java").write_text(
    """package ru.charon.dayline.widgets;

public final class CompactNextLessonWidgetProvider extends DaylineWidgetProvider {}
""",
    encoding="utf-8"
)

# Register the new receiver by cloning the existing 'Next lesson' receiver.
manifest_path = project / "app/src/main/AndroidManifest.xml"
manifest = manifest_path.read_text(encoding="utf-8")
receivers = list(re.finditer(r"<receiver\\b[^>]*>[\\s\\S]*?</receiver>", manifest))
source_receiver = next((m for m in receivers if "NextLessonWidgetProvider" in m.group(0)), None)
if source_receiver is None:
    raise SystemExit("Could not locate NextLessonWidgetProvider receiver in AndroidManifest.xml")
new_receiver = source_receiver.group(0)
new_receiver = new_receiver.replace("NextLessonWidgetProvider", "CompactNextLessonWidgetProvider")
new_receiver = new_receiver.replace("DAYLINE · Следующий урок", "DAYLINE · Следующий урок 2×1")
new_receiver = new_receiver.replace("@xml/widget_next_lesson_info", "@xml/widget_next_lesson_compact_info")
manifest = manifest[:source_receiver.end()] + "\n        " + new_receiver + manifest[source_receiver.end():]
manifest_path.write_text(manifest, encoding="utf-8")

# Compact layout sized for a real two-cell-wide, one-cell-high widget.
layout = """<?xml version="1.0" encoding="utf-8"?>
<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"
    android:id="@+id/widget_root"
    android:layout_width="match_parent"
    android:layout_height="match_parent"
    android:orientation="horizontal"
    android:gravity="center_vertical"
    android:padding="6dp"
    android:background="@drawable/widget_card_bg">

    <LinearLayout
        android:layout_width="0dp"
        android:layout_height="match_parent"
        android:layout_weight="1"
        android:gravity="center_vertical"
        android:orientation="vertical">

        <TextView
            android:id="@+id/widget_caption"
            android:layout_width="match_parent"
            android:layout_height="wrap_content"
            android:text="СЛЕДУЮЩИЙ"
            android:textColor="#98A28F"
            android:textSize="7sp"
            android:textStyle="bold"
            android:letterSpacing="0.05"
            android:maxLines="1"
            android:ellipsize="end" />

        <TextView
            android:id="@+id/widget_subject"
            android:layout_width="match_parent"
            android:layout_height="wrap_content"
            android:text="Русский"
            android:textColor="#354035"
            android:textSize="12sp"
            android:textStyle="bold"
            android:maxLines="1"
            android:ellipsize="end" />

        <TextView
            android:id="@+id/widget_room"
            android:layout_width="match_parent"
            android:layout_height="wrap_content"
            android:visibility="gone" />

        <TextView
            android:id="@+id/widget_state"
            android:layout_width="match_parent"
            android:layout_height="wrap_content"
            android:visibility="gone" />
    </LinearLayout>

    <LinearLayout
        android:layout_width="wrap_content"
        android:layout_height="wrap_content"
        android:gravity="center_vertical|end"
        android:orientation="vertical"
        android:paddingStart="4dp">

        <TextView
            android:id="@+id/widget_start"
            android:layout_width="wrap_content"
            android:layout_height="wrap_content"
            android:text="10:25"
            android:textColor="#52624A"
            android:textSize="10sp"
            android:textStyle="bold"
            android:maxLines="1" />

        <Chronometer
            android:id="@+id/widget_chronometer"
            android:layout_width="wrap_content"
            android:layout_height="wrap_content"
            android:format="%s"
            android:textColor="#89957F"
            android:textSize="9sp"
            android:visibility="gone" />

        <TextView
            android:id="@+id/widget_timer_fallback"
            android:layout_width="wrap_content"
            android:layout_height="wrap_content"
            android:text="12 мин"
            android:textColor="#89957F"
            android:textSize="9sp"
            android:maxLines="1" />
    </LinearLayout>
</LinearLayout>
"""
(res_root / "layout/widget_next_lesson_compact.xml").write_text(layout, encoding="utf-8")

provider_info = """<?xml version="1.0" encoding="utf-8"?>
<appwidget-provider xmlns:android="http://schemas.android.com/apk/res/android"
    android:minWidth="110dp"
    android:minHeight="40dp"
    android:minResizeWidth="110dp"
    android:minResizeHeight="40dp"
    android:targetCellWidth="2"
    android:targetCellHeight="1"
    android:initialLayout="@layout/widget_next_lesson_compact"
    android:resizeMode="horizontal|vertical"
    android:widgetCategory="home_screen"
    android:updatePeriodMillis="0"
    android:description="@string/widget_description" />
"""
(res_root / "xml/widget_next_lesson_compact_info.xml").write_text(provider_info, encoding="utf-8")

print("Added separate DAYLINE 2x1 Next Lesson widget provider, compact layout, manifest receiver and update scheduling.")
