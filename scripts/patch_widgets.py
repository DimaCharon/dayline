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
receivers = list(re.finditer(r"<receiver[^>]*>.*?</receiver>", manifest, re.S))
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


# --- Compact 2x1 widget customization (per Android widget instance) ---
main_activity = project / "app/src/main/java/ru/charon/dayline/MainActivity.java"
ma = main_activity.read_text(encoding="utf-8")
for imp, anchor in [
    ("import android.appwidget.AppWidgetManager;\n", "import android.app.Activity;\n"),
    ("import android.content.ComponentName;\n", "import android.content.ContentValues;\n"),
    ("import android.graphics.Bitmap;\n", "import android.graphics.Color;\n"),
    ("import android.graphics.BitmapFactory;\n", "import android.graphics.Bitmap;\n"),
]:
    if imp.strip() not in ma:
        ma = ma.replace(anchor, anchor + imp, 1)
bridge_anchor = """        @JavascriptInterface
        public void saveBackup(String filename, String base64Content) {"""
bridge_methods = """        @JavascriptInterface
        public String getCompactWidgetIds() {
            int[] ids = AppWidgetManager.getInstance(MainActivity.this)
                    .getAppWidgetIds(new ComponentName(MainActivity.this,
                            ru.charon.dayline.widgets.CompactNextLessonWidgetProvider.class));
            StringBuilder out = new StringBuilder("[");
            for (int i = 0; i < ids.length; i++) {
                if (i > 0) out.append(",");
                out.append(ids[i]);
            }
            return out.append("]").toString();
        }

        @JavascriptInterface
        public String loadCompactWidgetSettings(int widgetId) {
            return getSharedPreferences("dayline_widget_styles", MODE_PRIVATE)
                    .getString("style_" + Math.max(0, widgetId), "{}");
        }

        @JavascriptInterface
        public void saveCompactWidgetSettings(int widgetId, String json) {
            int id = Math.max(0, widgetId);
            getSharedPreferences("dayline_widget_styles", MODE_PRIVATE)
                    .edit().putString("style_" + id, json == null ? "{}" : json).apply();
            if (id > 0) {
                ru.charon.dayline.widgets.WidgetViews.update(MainActivity.this,
                        ru.charon.dayline.widgets.CompactNextLessonWidgetProvider.class, new int[]{id});
            } else {
                ru.charon.dayline.widgets.WidgetViews.updateAll(MainActivity.this);
            }
        }

        @JavascriptInterface
        public void saveCompactWidgetImage(int widgetId, String base64) {
            try {
                int id = Math.max(0, widgetId);
                byte[] bytes = android.util.Base64.decode(base64, android.util.Base64.DEFAULT);
                Bitmap decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
                if (decoded == null) return;
                float scale = Math.min(1f, Math.min(900f / decoded.getWidth(), 420f / decoded.getHeight()));
                Bitmap scaled = scale < 1f ? Bitmap.createScaledBitmap(decoded,
                        Math.max(1, Math.round(decoded.getWidth() * scale)),
                        Math.max(1, Math.round(decoded.getHeight() * scale)), true) : decoded;
                File dir = new File(getFilesDir(), "widget-backgrounds");
                if (!dir.exists()) dir.mkdirs();
                File target = new File(dir, "compact-" + id + ".jpg");
                FileOutputStream stream = new FileOutputStream(target);
                scaled.compress(Bitmap.CompressFormat.JPEG, 86, stream);
                stream.flush(); stream.close();
                if (scaled != decoded) scaled.recycle();
                decoded.recycle();
                getSharedPreferences("dayline_widget_styles", MODE_PRIVATE)
                        .edit().putString("image_" + id, target.getAbsolutePath()).apply();
                if (id > 0) ru.charon.dayline.widgets.WidgetViews.update(MainActivity.this,
                        ru.charon.dayline.widgets.CompactNextLessonWidgetProvider.class, new int[]{id});
                else ru.charon.dayline.widgets.WidgetViews.updateAll(MainActivity.this);
            } catch (Exception ignored) { }
        }

        @JavascriptInterface
        public void clearCompactWidgetImage(int widgetId) {
            int id = Math.max(0, widgetId);
            getSharedPreferences("dayline_widget_styles", MODE_PRIVATE).edit().remove("image_" + id).apply();
            File target = new File(new File(getFilesDir(), "widget-backgrounds"), "compact-" + id + ".jpg");
            if (target.exists()) target.delete();
            if (id > 0) ru.charon.dayline.widgets.WidgetViews.update(MainActivity.this,
                    ru.charon.dayline.widgets.CompactNextLessonWidgetProvider.class, new int[]{id});
            else ru.charon.dayline.widgets.WidgetViews.updateAll(MainActivity.this);
        }

"""
if "getCompactWidgetIds()" not in ma:
    if bridge_anchor not in ma: raise SystemExit("MainActivity bridge insertion point missing")
    ma = ma.replace(bridge_anchor, bridge_methods + bridge_anchor, 1)
main_activity.write_text(ma, encoding="utf-8")

# Native RemoteViews style application.
views = widget_views.read_text(encoding="utf-8")
if "import android.graphics.Bitmap;\\n" not in views:
    views = views.replace("import android.graphics.Color;\\n", "import android.graphics.Color;\\nimport android.graphics.Bitmap;\\n", 1)
style_anchor = """        return v;
    }

    private static RemoteViews timer("""
style_code = """        applyCompactStyle(c, v, id);
        return v;
    }

    private static void applyCompactStyle(Context c, RemoteViews v, int id) {
        android.content.SharedPreferences prefs = c.getSharedPreferences("dayline_widget_styles", Context.MODE_PRIVATE);
        String raw = prefs.getString("style_" + id, prefs.getString("style_0", "{}"));
        try {
            org.json.JSONObject o = new org.json.JSONObject(raw);
            int bg = Color.parseColor(o.optString("bgColor", "#F5F7F1"));
            int fg = Color.parseColor(o.optString("textColor", "#354035"));
            int muted = Color.parseColor(o.optString("mutedColor", "#849080"));
            int accent = Color.parseColor(o.optString("accentColor", "#718568"));
            v.setInt(R.id.widget_root, "setBackgroundColor", bg);
            v.setTextColor(R.id.widget_subject, fg);
            v.setTextColor(R.id.widget_start, accent);
            v.setTextColor(R.id.widget_caption, muted);
            v.setTextColor(R.id.widget_chronometer, muted);
            v.setTextColor(R.id.widget_timer_fallback, muted);
            v.setTextViewTextSize(R.id.widget_subject, 0, Math.max(9, Math.min(24, o.optInt("subjectSize", 12))));
            v.setTextViewTextSize(R.id.widget_start, 0, Math.max(8, Math.min(20, o.optInt("metaSize", 10))));
            v.setTextViewTextSize(R.id.widget_caption, 0, Math.max(6, Math.min(14, o.optInt("captionSize", 7))));
            v.setTextViewTextSize(R.id.widget_chronometer, 0, Math.max(7, Math.min(16, o.optInt("metaSize", 10) - 1)));
            v.setTextViewTextSize(R.id.widget_timer_fallback, 0, Math.max(7, Math.min(16, o.optInt("metaSize", 10) - 1)));
            v.setViewVisibility(R.id.widget_caption, o.optBoolean("showCaption", true) ? android.view.View.VISIBLE : android.view.View.GONE);
            if (o.optBoolean("showRoom", false)) v.setViewVisibility(R.id.widget_room, android.view.View.VISIBLE);
            if (o.optBoolean("showState", false)) v.setViewVisibility(R.id.widget_state, android.view.View.VISIBLE);
            if (!o.optBoolean("showTimer", true)) {
                v.setViewVisibility(R.id.widget_chronometer, android.view.View.GONE);
                v.setViewVisibility(R.id.widget_timer_fallback, android.view.View.GONE);
            }
            String align = o.optString("align", "left");
            int gravity = "center".equals(align) ? android.view.Gravity.CENTER
                    : "right".equals(align) ? android.view.Gravity.RIGHT : android.view.Gravity.LEFT;
            v.setInt(R.id.widget_subject, "setGravity", gravity);
            v.setInt(R.id.widget_caption, "setGravity", gravity);
            v.setInt(R.id.widget_room, "setGravity", gravity);
            v.setInt(R.id.widget_state, "setGravity", gravity);
            int padding = Math.max(2, Math.min(18, o.optInt("padding", 6)));
            v.setViewPadding(R.id.widget_content, padding, padding, padding, padding);
            String image = prefs.getString("image_" + id, prefs.getString("image_0", null));
            if (image != null) {
                Bitmap bitmap = android.graphics.BitmapFactory.decodeFile(image);
                if (bitmap != null) {
                    v.setImageViewBitmap(R.id.widget_background, bitmap);
                    v.setViewVisibility(R.id.widget_background, android.view.View.VISIBLE);
                    v.setFloat(R.id.widget_background, "setAlpha", Math.max(0.15f, Math.min(1f, (float)o.optDouble("photoOpacity", 0.82))));
                }
            } else v.setViewVisibility(R.id.widget_background, android.view.View.GONE);
        } catch (Exception ignored) { }
    }

    private static RemoteViews timer("""
if "private static void applyCompactStyle" not in views:
    if style_anchor not in views: raise SystemExit("WidgetViews style insertion point missing")
    views = views.replace(style_anchor, style_code, 1)
widget_views.write_text(views, encoding="utf-8")

# Layered compact widget layout, with photo behind text.
compact_layout = """<?xml version="1.0" encoding="utf-8"?>
<FrameLayout xmlns:android="http://schemas.android.com/apk/res/android"
    android:id="@+id/widget_root" android:layout_width="match_parent"
    android:layout_height="match_parent" android:background="#F5F7F1">
    <ImageView android:id="@+id/widget_background" android:layout_width="match_parent"
        android:layout_height="match_parent" android:scaleType="centerCrop" android:visibility="gone" />
    <LinearLayout android:id="@+id/widget_content" android:layout_width="match_parent"
        android:layout_height="match_parent" android:orientation="horizontal"
        android:gravity="center_vertical" android:padding="6dp">
        <LinearLayout android:layout_width="0dp" android:layout_height="match_parent"
            android:layout_weight="1" android:gravity="center_vertical" android:orientation="vertical">
            <TextView android:id="@+id/widget_caption" android:layout_width="match_parent"
                android:layout_height="wrap_content" android:text="СЛЕДУЮЩИЙ"
                android:textColor="#849080" android:textSize="7sp" android:textStyle="bold"
                android:letterSpacing="0.05" android:maxLines="1" android:ellipsize="end" />
            <TextView android:id="@+id/widget_subject" android:layout_width="match_parent"
                android:layout_height="wrap_content" android:text="Русский" android:textColor="#354035"
                android:textSize="12sp" android:textStyle="bold" android:maxLines="1" android:ellipsize="end" />
            <TextView android:id="@+id/widget_room" android:layout_width="match_parent"
                android:layout_height="wrap_content" android:textColor="#849080"
                android:textSize="8sp" android:visibility="gone" android:maxLines="1" />
            <TextView android:id="@+id/widget_state" android:layout_width="match_parent"
                android:layout_height="wrap_content" android:textColor="#849080"
                android:textSize="7sp" android:visibility="gone" android:maxLines="1" />
        </LinearLayout>
        <LinearLayout android:layout_width="wrap_content" android:layout_height="wrap_content"
            android:gravity="center_vertical|end" android:orientation="vertical" android:paddingStart="4dp">
            <TextView android:id="@+id/widget_start" android:layout_width="wrap_content"
                android:layout_height="wrap_content" android:text="10:25" android:textColor="#718568"
                android:textSize="10sp" android:textStyle="bold" android:maxLines="1" />
            <Chronometer android:id="@+id/widget_chronometer" android:layout_width="wrap_content"
                android:layout_height="wrap_content" android:format="%s" android:textColor="#849080"
                android:textSize="9sp" android:visibility="gone" />
            <TextView android:id="@+id/widget_timer_fallback" android:layout_width="wrap_content"
                android:layout_height="wrap_content" android:text="12 мин" android:textColor="#849080"
                android:textSize="9sp" android:maxLines="1" />
        </LinearLayout>
    </LinearLayout>
</FrameLayout>
"""
(res_root / "layout/widget_next_lesson_compact.xml").write_text(compact_layout, encoding="utf-8")

# Web editor UI and preview for the exact 2x1 ratio.
html_path = project / "app/src/main/assets/index.html"
html = html_path.read_text(encoding="utf-8")
css = """<style>
.compact-editor{display:grid;grid-template-columns:1fr;gap:14px}
.compact-preview-wrap{background:#e9ede5;border:1px solid #dfe5da;border-radius:18px;padding:18px}
.compact-preview{height:74px;border-radius:13px;display:flex;align-items:center;justify-content:space-between;gap:8px;padding:9px 12px;box-sizing:border-box;overflow:hidden;background:#f5f7f1;color:#354035;box-shadow:0 5px 16px #34402b18;background-size:cover;background-position:center}
.compact-preview-main{min-width:0;display:flex;flex-direction:column;gap:3px;flex:1}
.compact-preview-caption{font-size:7px;letter-spacing:.07em;font-weight:800;opacity:.72;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.compact-preview-subject{font-size:12px;font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.compact-preview-meta{font-size:8px;opacity:.76}
.compact-preview-time{font-size:10px;font-weight:800;white-space:nowrap;text-align:right}
.compact-editor-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px}
.compact-control{background:#fff;border:1px solid #e8ece4;border-radius:13px;padding:12px;min-width:0}
.compact-control.full{grid-column:1/-1}
.compact-control label{display:block;font-size:10px;font-weight:800;color:#78836f;margin-bottom:8px;letter-spacing:.04em}
.compact-control input[type=color]{width:100%;height:38px;border:0;background:transparent;padding:0}
.compact-control input[type=range]{width:100%;accent-color:#829174}
.compact-control select{width:100%;min-height:37px;border:1px solid #e2e8dd;border-radius:9px;padding:7px;background:#fafbf8;color:#354035}
.compact-switch{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:9px 0;font-size:12px;color:#4f5b49;border-bottom:1px solid #edf0ea}
.compact-switch input{accent-color:#81916f;width:18px;height:18px}
.compact-photo{font-size:11px;color:#7a8574;line-height:1.5}
@media(min-width:760px){.compact-editor{grid-template-columns:minmax(260px,.8fr) minmax(0,1.2fr)}}
</style>"""
if "compact-editor{" not in html:
    if "</head>" not in html: raise SystemExit("index.html head closing tag missing")
    html = html.replace("</head>", css + "\n</head>", 1)

cta_anchor = '<div class="section-head"><h2 class="section-title">Предпросмотр</h2>'
cta = '<div class="section-head"><h2 class="section-title">Виджет 2×1</h2><button class="btn primary small" data-view="compact-editor">Настроить внешний вид</button></div><p class="section-note" style="margin:-6px 0 14px">Фон, фото, цвета, текст, размеры и отображение элементов компактного виджета.</p>' + cta_anchor
if 'data-view="compact-editor"' not in html:
    if cta_anchor not in html: raise SystemExit("widgets preview heading missing")
    html = html.replace(cta_anchor, cta, 1)

editor_js = r"""
function compactWidgetEditorView(){
 const ids=window.AndroidBridge?JSON.parse(AndroidBridge.getCompactWidgetIds()||'[]'):[];
 const chosen=window.__compactWidgetId!==undefined?window.__compactWidgetId:(ids.length?ids[0]:0);
 window.__compactWidgetId=chosen;
 let c={bgColor:'#F5F7F1',textColor:'#354035',mutedColor:'#849080',accentColor:'#718568',subjectSize:12,metaSize:10,captionSize:7,showCaption:true,showRoom:false,showState:false,showTimer:true,align:'left',padding:6,photoOpacity:.82};
 if(window.AndroidBridge){try{Object.assign(c,JSON.parse(AndroidBridge.loadCompactWidgetSettings(chosen)||'{}'));}catch(e){}}
 window.__compactWidgetConfig=c;
 const opts=ids.length?ids.map((id,i)=>'<option value="'+id+'" '+(id===chosen?'selected':'')+'>Экземпляр 2×1 · '+(i+1)+'</option>').join(''):'<option value="0">Настройки по умолчанию для новых виджетов</option>';
 return pageHeading('ПЕРСОНАЛИЗАЦИЯ','Виджет 2×1','Настрой именно компактный виджет «Следующий урок».', '<button class="btn small" data-view="widgets">Назад</button>')+
 '<div class="compact-editor"><section class="panel setting-card"><div class="setting-title">Предпросмотр · 2×1</div><div class="compact-preview-wrap"><div id="compactPreview" class="compact-preview" style="background-color:'+c.bgColor+';color:'+c.textColor+';padding:'+c.padding+'px;text-align:'+c.align+'"><div class="compact-preview-main"><div id="previewCaption" class="compact-preview-caption">СЛЕДУЮЩИЙ УРОК</div><div id="previewSubject" class="compact-preview-subject">Математика</div><div id="previewRoom" class="compact-preview-meta">Кабинет 24</div><div id="previewState" class="compact-preview-meta">ДО НАЧАЛА УРОКА</div></div><div class="compact-preview-time"><div>08:30</div><div id="previewTimer" class="compact-preview-meta">через 12 мин</div></div></div></div><p class="compact-photo">Предпросмотр сохраняет пропорции настоящего виджета 2×1.</p><div class="field-group"><label class="field-label" for="compactTarget">ВЫБРАТЬ ЭКЗЕМПЛЯР</label><select class="field" id="compactTarget">'+opts+'</select></div><div class="compact-editor-actions"><button class="btn primary" data-action="compact-save">Сохранить</button><button class="btn" data-action="compact-reset">Сбросить</button></div></section>'+
 '<section class="panel setting-card"><div class="setting-title">Настройки оформления</div><div class="compact-editor-grid">'+
 '<div class="compact-control"><label>ФОН</label><input type="color" data-compact-setting="bgColor" value="'+c.bgColor+'"></div>'+
 '<div class="compact-control"><label>ЦВЕТ ПРЕДМЕТА</label><input type="color" data-compact-setting="textColor" value="'+c.textColor+'"></div>'+
 '<div class="compact-control"><label>ЦВЕТ ПОДПИСЕЙ</label><input type="color" data-compact-setting="mutedColor" value="'+c.mutedColor+'"></div>'+
 '<div class="compact-control"><label>ЦВЕТ ВРЕМЕНИ</label><input type="color" data-compact-setting="accentColor" value="'+c.accentColor+'"></div>'+
 '<div class="compact-control"><label>РАЗМЕР ПРЕДМЕТА · <span id="subjectSizeValue">'+c.subjectSize+'</span></label><input type="range" min="9" max="24" data-compact-setting="subjectSize" value="'+c.subjectSize+'"></div>'+
 '<div class="compact-control"><label>РАЗМЕР ВРЕМЕНИ · <span id="metaSizeValue">'+c.metaSize+'</span></label><input type="range" min="8" max="20" data-compact-setting="metaSize" value="'+c.metaSize+'"></div>'+
 '<div class="compact-control"><label>РАЗМЕР ЗАГОЛОВКА · <span id="captionSizeValue">'+c.captionSize+'</span></label><input type="range" min="6" max="14" data-compact-setting="captionSize" value="'+c.captionSize+'"></div>'+
 '<div class="compact-control"><label>ОТСТУПЫ · <span id="paddingValue">'+c.padding+'</span> px</label><input type="range" min="2" max="18" data-compact-setting="padding" value="'+c.padding+'"></div>'+
 '<div class="compact-control"><label>ВЫРАВНИВАНИЕ</label><select data-compact-setting="align"><option value="left" '+(c.align==='left'?'selected':'')+'>Слева</option><option value="center" '+(c.align==='center'?'selected':'')+'>По центру</option><option value="right" '+(c.align==='right'?'selected':'')+'>Справа</option></select></div>'+
 '<div class="compact-control"><label>ПРОЗРАЧНОСТЬ ФОТО · <span id="opacityValue">'+Math.round(c.photoOpacity*100)+'</span>%</label><input type="range" min="15" max="100" data-compact-setting="photoOpacity" value="'+Math.round(c.photoOpacity*100)+'"></div>'+
 '<div class="compact-control full"><label>ФОТО НА ФОНЕ</label><input id="compactPhoto" type="file" accept="image/*" class="field"><p class="compact-photo">Изображение хранится только на телефоне и автоматически уменьшается для экономии памяти.</p><button class="btn small" type="button" data-action="compact-clear-photo">Убрать фото</button></div>'+
 '<div class="compact-control full"><label>ПОКАЗЫВАТЬ ЭЛЕМЕНТЫ</label>'+
 '<div class="compact-switch"><span>Заголовок</span><input type="checkbox" data-compact-setting="showCaption" '+(c.showCaption?'checked':'')+'></div>'+
 '<div class="compact-switch"><span>Кабинет</span><input type="checkbox" data-compact-setting="showRoom" '+(c.showRoom?'checked':'')+'></div>'+
 '<div class="compact-switch"><span>Статус урока</span><input type="checkbox" data-compact-setting="showState" '+(c.showState?'checked':'')+'></div>'+
 '<div class="compact-switch"><span>Таймер</span><input type="checkbox" data-compact-setting="showTimer" '+(c.showTimer?'checked':'')+'></div></div></div></section></div>';
}
function compactReadControls(){
 const c={...window.__compactWidgetConfig};
 document.querySelectorAll('[data-compact-setting]').forEach(el=>{const k=el.dataset.compactSetting;c[k]=el.type==='checkbox'?el.checked:(el.type==='range'?Number(el.value):el.value);});
 if(c.photoOpacity>1)c.photoOpacity=c.photoOpacity/100;return c;
}
function compactPreviewUpdate(){
 const c=compactReadControls(),p=$('compactPreview');if(!p)return;
 p.style.backgroundColor=c.bgColor;p.style.color=c.textColor;p.style.padding=c.padding+'px';p.style.textAlign=c.align;
 $('previewSubject').style.color=c.textColor;$('previewSubject').style.fontSize=c.subjectSize+'px';
 $('previewCaption').style.color=c.mutedColor;$('previewCaption').style.fontSize=c.captionSize+'px';
 $('previewRoom').style.display=c.showRoom?'block':'none';$('previewState').style.display=c.showState?'block':'none';$('previewTimer').style.display=c.showTimer?'block':'none';
 $('previewRoom').style.color=c.mutedColor;$('previewState').style.color=c.mutedColor;$('previewTimer').style.color=c.mutedColor;
 $('previewTimer').style.fontSize=Math.max(7,c.metaSize-1)+'px';
 if($('subjectSizeValue'))$('subjectSizeValue').textContent=c.subjectSize;
 if($('metaSizeValue'))$('metaSizeValue').textContent=c.metaSize;
 if($('captionSizeValue'))$('captionSizeValue').textContent=c.captionSize;
 if($('paddingValue'))$('paddingValue').textContent=c.padding;
 if($('opacityValue'))$('opacityValue').textContent=Math.round(c.photoOpacity*100);
}
function compactSave(){
 const id=Number($('compactTarget')?$('compactTarget').value:0),c=compactReadControls();
 window.__compactWidgetId=id;window.__compactWidgetConfig=c;
 if(window.AndroidBridge)AndroidBridge.saveCompactWidgetSettings(id,JSON.stringify(c));
 showToast('Настройки виджета сохранены');
}
function compactLoadTarget(id){window.__compactWidgetId=Number(id);setView('compact-editor');}
"""
if "function compactWidgetEditorView()" not in html:
    anchor="function render(){"
    if anchor not in html: raise SystemExit("index render() anchor missing")
    html=html.replace(anchor,editor_js+"\n"+anchor,1)

old_render="root.innerHTML=activeView==='notes'?notesView():scheduleView();"
new_render="root.innerHTML=activeView==='notes'?notesView():activeView==='widgets'?widgetsView():activeView==='compact-editor'?compactWidgetEditorView():activeView==='settings'?settingsView():activeView==='home'?homeView():scheduleView();"
if new_render not in html:
    if old_render not in html: raise SystemExit("render view selector not found")
    html=html.replace(old_render,new_render,1)
if "activeView==='compact-editor')compactPreviewUpdate()" not in html:
    marker="activeView==='home'?homeView():scheduleView();}"
    if marker not in html: raise SystemExit("render completion marker not found")
    html=html.replace(marker,"activeView==='home'?homeView():scheduleView();if(activeView==='compact-editor')compactPreviewUpdate();}",1)

click_anchor="  else if(action==='install')installApp();"
click_replacement="""  else if(action==='install')installApp();
  else if(action==='compact-save')compactSave();
  else if(action==='compact-reset'){const id=Number($('compactTarget')?$('compactTarget').value:0);if(window.AndroidBridge)AndroidBridge.saveCompactWidgetSettings(id,'{}');setView('compact-editor');showToast('Настройки сброшены');}
  else if(action==='compact-clear-photo'){if(window.AndroidBridge)AndroidBridge.clearCompactWidgetImage(Number($('compactTarget')?$('compactTarget').value:0));const p=$('compactPreview');if(p)p.style.backgroundImage='none';showToast('Фото удалено');}"""
if "action==='compact-save'" not in html:
    if click_anchor not in html: raise SystemExit("click action insertion point missing")
    html=html.replace(click_anchor,click_replacement,1)

# Add live editor input handling and photo picker processing.
input_pattern=r"document\.addEventListener\('input',e=>\{.*?\}\);"
input_handler="""document.addEventListener('input',e=>{
 if(e.target.matches('[data-compact-setting]'))compactPreviewUpdate();
 if(e.target.id==='compactPhoto'&&e.target.files&&e.target.files[0]){
  const file=e.target.files[0];if(!file.type.startsWith('image/')){showToast('Выбери изображение');return;}
  const reader=new FileReader();reader.onload=()=>{const img=new Image();img.onload=()=>{
   const scale=Math.min(1,900/img.width,420/img.height),canvas=document.createElement('canvas');
   canvas.width=Math.max(1,Math.round(img.width*scale));canvas.height=Math.max(1,Math.round(img.height*scale));
   canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height);
   const url=canvas.toDataURL('image/jpeg',.86),base64=url.split(',')[1];
   const p=$('compactPreview');if(p)p.style.backgroundImage='linear-gradient(#0002,#0002),url('+url+')';
   if(window.AndroidBridge)AndroidBridge.saveCompactWidgetImage(Number($('compactTarget')?$('compactTarget').value:0),base64);
   showToast('Фото установлено на фон');
  };img.src=reader.result;};reader.readAsDataURL(file);
 }
 if(e.target.id==='lessonStart'||e.target.id==='lessonEnd'){const a=$('lessonStart')?.value,b=$('lessonEnd')?.value;if(a&&b&&mins(b)<=mins(a))$('lessonWarning').textContent='Время окончания должно быть позже начала.';else if($('lessonWarning'))$('lessonWarning').textContent='';}
});"""
html2,n=re.subn(input_pattern,input_handler,html,count=1,flags=re.S)
if n!=1: raise SystemExit("could not patch delegated input handler")
html=html2
change_anchor="document.addEventListener('change',e=>{"
if "compactLoadTarget(Number(e.target.value))" not in html:
    if change_anchor not in html: raise SystemExit("change handler anchor missing")
    html=html.replace(change_anchor,change_anchor+"\n if(e.target.id==='compactTarget'){compactLoadTarget(Number(e.target.value));return;}\n if(e.target.matches('[data-compact-setting]'))compactPreviewUpdate();",1)

html_path.write_text(html,encoding="utf-8")
print("Added per-instance 2x1 editor with live preview, colors, photo background, typography, spacing and visibility.")
