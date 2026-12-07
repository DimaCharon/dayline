from pathlib import Path

p = Path("dayline-android-project/app/src/main/java/ru/charon/dayline/widgets/WidgetViews.java")
s = p.read_text(encoding="utf-8")
start = s.index("    private static RemoteViews nextLesson(")
end = s.index("    private static RemoteViews timer(", start)
method = """    private static RemoteViews nextLesson(Context c, WidgetDataStore.Snapshot s, int id) {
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
p.write_text(s[:start] + method + s[end:], encoding="utf-8")


# Register the compact widget size in Android's AppWidgetProvider metadata.
# Samsung's widget picker uses targetCellWidth/targetCellHeight when present.
import re

xml_root = Path("dayline-android-project/app/src/main/res/xml")
provider_count = 0
for xml in xml_root.rglob("*.xml"):
    raw = xml.read_text(encoding="utf-8")
    if "<appwidget-provider" not in raw or "widget_next_lesson" not in raw:
        continue
    def set_attr(source, name, value):
        pattern = rf'\\b{name}="[^"]*"'
        replacement = f'{name}="{value}"'
        return re.sub(pattern, replacement, source) if re.search(pattern, source) else re.sub(r'(<appwidget-provider\\b)', rf'\\1 {replacement}', source, count=1)
    raw = set_attr(raw, "minWidth", "110dp")
    raw = set_attr(raw, "minHeight", "40dp")
    raw = set_attr(raw, "minResizeWidth", "110dp")
    raw = set_attr(raw, "minResizeHeight", "40dp")
    raw = set_attr(raw, "targetCellWidth", "2")
    raw = set_attr(raw, "targetCellHeight", "1")
    raw = set_attr(raw, "resizeMode", "horizontal|vertical")
    xml.write_text(raw, encoding="utf-8")
    provider_count += 1

if provider_count == 0:
    raise SystemExit("Could not find AppWidgetProvider XML for widget_next_lesson")
print(f"Registered compact 2x1 size in {provider_count} widget provider XML file(s)")
