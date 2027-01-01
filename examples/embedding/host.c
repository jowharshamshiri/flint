// A small application that embeds flint: a window of GTK 4's with a page in a part of it, which its user reads and fills in. All that it does
// with the page goes through the library flint_view (crates/flint/view); README.md says how it is built and run.
//
//   host [--times] FLINT CONFIG URL
//
// --times writes for each key how long it took until the window was painted with what it did.
#include <gtk/gtk.h>

#include <glib-unix.h>
#include <math.h>
#include <sys/wait.h>
#include <unistd.h>

#include "flint_view.h"

typedef struct {
  GtkWidget parent;
} Place;
typedef GtkWidgetClass PlaceClass;

// The application has one page, and so one of each.
static struct {
  const char *flint, *config, *url;
  gboolean times;
  GtkWidget *window, *address, *place, *popover, *list;
  flint_view *view;
  struct flint_view_process process;
  guint reads, writes, answers;
  // The pictures as GTK draws them.
  GdkTexture *textures[2];
  GtkIMContext *method;
  // While a key goes through the input method: the text that it gave.
  gboolean is_typing;
  GString *typed;
  // The place of the key that pasted, until it is up.
  guint pasted;
  // Where Tab came into the page from, and the inputs that were keys of the application's own.
  enum flint_view_from from;
  uint64_t quit;
  GtkWidget *dialog, *entry;
  uint64_t asked;
  // For --times: a key's input, when it came, and whether what it did is to be painted.
  uint64_t key;
  gint64 since;
  gboolean is_due;
} app;

G_DEFINE_TYPE(Place, place, GTK_TYPE_WIDGET)

// ---- The view's streams in GLib's loop

static void take(void);

static gboolean on_readable(int fd, GIOCondition condition, gpointer data) {
  (void)fd, (void)condition, (void)data;
  take();
  return app.reads != 0 ? G_SOURCE_CONTINUE : G_SOURCE_REMOVE;
}

static gboolean on_writable(int fd, GIOCondition condition, gpointer data) {
  (void)fd, (void)condition, (void)data;
  flint_view_send(app.view);
  if (flint_view_wants_write(app.view)) return G_SOURCE_CONTINUE;
  app.writes = 0;
  return G_SOURCE_REMOVE;
}

// Hands on what was said: called once at the end of whatever says something.
static void hand_on(void) {
  flint_view_send(app.view);
  if (flint_view_wants_write(app.view) && app.writes == 0) app.writes = g_unix_fd_add(flint_view_write_fd(app.view), G_IO_OUT, on_writable, NULL);
}

// ---- The page's place

// Asks for the page in the size that its place has, in the pixels of the screen that it is on.
static void show(void) {
  GtkNative *native = gtk_widget_get_native(app.place);
  int width = gtk_widget_get_width(app.place), height = gtk_widget_get_height(app.place);
  if (native == NULL || width < 1 || height < 1 || gtk_window_is_suspended(GTK_WINDOW(app.window))) return;
  flint_view_show(app.view, width, height, gdk_surface_get_scale(gtk_native_get_surface(native)), TRUE);
  hand_on();
}

static void on_scale(void) { show(); }

// A window that nobody can see needs no pictures.
static void on_suspended(void) {
  if (gtk_window_is_suspended(GTK_WINDOW(app.window))) {
    flint_view_hide(app.view);
    hand_on();
  } else {
    show();
  }
}

// Draws a layer's picture in a widget's corner, each of its pixels on one of the screen's, which a widget's corner need not be.
static void draw(GtkWidget *widget, GtkSnapshot *snapshot, GdkTexture *texture) {
  if (texture == NULL) return;
  GtkNative *native = gtk_widget_get_native(widget);
  double x = 0, y = 0, scale = flint_view_scale(app.view);
  graphene_point_t corner = GRAPHENE_POINT_INIT(0, 0);
  gtk_native_get_surface_transform(native, &x, &y);
  if (!gtk_widget_compute_point(widget, GTK_WIDGET(native), &corner, &corner)) return;
  x += corner.x;
  y += corner.y;
  graphene_rect_t bounds = GRAPHENE_RECT_INIT((float)(round(x * scale) / scale - x), (float)(round(y * scale) / scale - y),
                                              (float)(gdk_texture_get_width(texture) / scale), (float)(gdk_texture_get_height(texture) / scale));
  // Nothing is left to filter then. GSK_SCALING_FILTER_NEAREST, which seems to say so, goes by way of another picture and blurs.
  gtk_snapshot_append_texture(snapshot, texture, &bounds);
}

static void place_snapshot(GtkWidget *widget, GtkSnapshot *snapshot) { draw(widget, snapshot, app.textures[FLINT_VIEW_LAYER_PAGE]); }

static void place_allocate(GtkWidget *widget, int width, int height, int baseline) {
  (void)widget, (void)width, (void)height, (void)baseline;
  show();
  gtk_popover_present(GTK_POPOVER(app.popover));
}

// Tab comes into the page from one of its sides. Within it Tab is the page's, which says when it leaves.
static gboolean place_focus(GtkWidget *widget, GtkDirectionType direction) {
  if (gtk_widget_has_focus(widget)) return FALSE;
  app.from = direction == GTK_DIR_TAB_FORWARD ? FLINT_VIEW_FROM_START : direction == GTK_DIR_TAB_BACKWARD ? FLINT_VIEW_FROM_END : FLINT_VIEW_FROM_NOWHERE;
  return gtk_widget_grab_focus(widget);
}

static void place_dispose(GObject *object) {
  g_clear_pointer(&app.popover, gtk_widget_unparent);
  G_OBJECT_CLASS(place_parent_class)->dispose(object);
}

static void place_class_init(PlaceClass *class) {
  GTK_WIDGET_CLASS(class)->snapshot = place_snapshot;
  GTK_WIDGET_CLASS(class)->size_allocate = place_allocate;
  GTK_WIDGET_CLASS(class)->focus = place_focus;
  G_OBJECT_CLASS(class)->dispose = place_dispose;
}

static void place_init(Place *place) { gtk_widget_set_focusable(GTK_WIDGET(place), TRUE); }

// What floats over the page has a window of its own, since it may reach out of this one.
typedef struct {
  GtkWidget parent;
} List;
typedef GtkWidgetClass ListClass;
G_DEFINE_TYPE(List, list, GTK_TYPE_WIDGET)
static void list_snapshot(GtkWidget *widget, GtkSnapshot *snapshot) { draw(widget, snapshot, app.textures[FLINT_VIEW_LAYER_FLOAT]); }
static void list_class_init(ListClass *class) { GTK_WIDGET_CLASS(class)->snapshot = list_snapshot; }
static void list_init(List *list) { (void)list; }

static void float_list(void) {
  int x, y;
  double scale = flint_view_scale(app.view);
  GdkTexture *texture = app.textures[FLINT_VIEW_LAYER_FLOAT];
  if (!flint_view_float_at(app.view, &x, &y) || texture == NULL) {
    gtk_popover_popdown(GTK_POPOVER(app.popover));
    return;
  }
  gtk_widget_set_size_request(app.list, (int)ceil(gdk_texture_get_width(texture) / scale), (int)ceil(gdk_texture_get_height(texture) / scale));
  gtk_popover_set_pointing_to(GTK_POPOVER(app.popover), &(GdkRectangle){x, y - 1, 1, 1});
  gtk_popover_popup(GTK_POPOVER(app.popover));
  gtk_widget_queue_draw(app.list);
}

// ---- The pointer

static unsigned modifiers_of(GdkModifierType state) {
  return (state & GDK_SHIFT_MASK ? FLINT_VIEW_SHIFT : 0) | (state & GDK_CONTROL_MASK ? FLINT_VIEW_CONTROL : 0) | (state & GDK_ALT_MASK ? FLINT_VIEW_ALT : 0) |
         (state & (GDK_META_MASK | GDK_SUPER_MASK) ? FLINT_VIEW_META : 0) | (state & GDK_LOCK_MASK ? FLINT_VIEW_CAPS_LOCK : 0);
}

// A notch of a wheel, in CSS pixels.
static const double NOTCH = 60;

static gboolean on_pointer(GtkEventControllerLegacy *controller, GdkEvent *event, gpointer data) {
  (void)data;
  GtkWidget *widget = gtk_event_controller_get_widget(GTK_EVENT_CONTROLLER(controller));
  GdkEventType type = gdk_event_get_event_type(event);
  if (type != GDK_MOTION_NOTIFY && type != GDK_BUTTON_PRESS && type != GDK_BUTTON_RELEASE && type != GDK_SCROLL) return FALSE;
  // From the window's corner to the widget's, and for the list to the page's.
  GtkNative *native = gtk_widget_get_native(widget);
  double x, y, left, top;
  graphene_point_t at;
  if (!gdk_event_get_position(event, &x, &y)) return FALSE;
  gtk_native_get_surface_transform(native, &left, &top);
  if (!gtk_widget_compute_point(GTK_WIDGET(native), widget, &GRAPHENE_POINT_INIT((float)(x - left), (float)(y - top)), &at)) return FALSE;
  int list_x = 0, list_y = 0;
  if (widget == app.list) flint_view_float_at(app.view, &list_x, &list_y);
  x = at.x + list_x;
  y = at.y + list_y;
  unsigned modifiers = modifiers_of(gdk_event_get_modifier_state(event));
  if (type == GDK_MOTION_NOTIFY) {
    flint_view_move(app.view, x, y, modifiers);
  } else if (type == GDK_SCROLL) {
    double across = 0, down = 0;
    gdk_scroll_event_get_deltas(event, &across, &down);
    switch (gdk_scroll_event_get_direction(event)) {
      case GDK_SCROLL_UP: down = -1; break;
      case GDK_SCROLL_DOWN: down = 1; break;
      case GDK_SCROLL_LEFT: across = -1; break;
      case GDK_SCROLL_RIGHT: across = 1; break;
      case GDK_SCROLL_SMOOTH: break;
    }
    double unit = gdk_scroll_event_get_unit(event) == GDK_SCROLL_UNIT_SURFACE ? 1 : NOTCH;
    flint_view_wheel(app.view, x, y, across * unit, down * unit, modifiers);
  } else {
    static const int buttons[] = {[1] = FLINT_VIEW_LEFT, [2] = FLINT_VIEW_MIDDLE, [3] = FLINT_VIEW_RIGHT, [8] = FLINT_VIEW_BACK, [9] = FLINT_VIEW_FORWARD};
    guint button = gdk_button_event_get_button(event);
    if (button < 1 || button > 9 || (button > 3 && button < 8)) return FALSE;
    if (type == GDK_BUTTON_PRESS) gtk_widget_grab_focus(app.place);
    flint_view_press(app.view, (enum flint_view_button)buttons[button], type == GDK_BUTTON_PRESS, x, y, modifiers);
  }
  hand_on();
  return TRUE;
}

static void on_pointer_out(GtkEventControllerMotion *controller) {
  flint_view_out(app.view, modifiers_of(gtk_event_controller_get_current_event_state(GTK_EVENT_CONTROLLER(controller))));
  hand_on();
}

static void hear_pointer(GtkWidget *widget) {
  GtkEventController *all = gtk_event_controller_legacy_new(), *motion = gtk_event_controller_motion_new();
  g_signal_connect(all, "event", G_CALLBACK(on_pointer), NULL);
  g_signal_connect(motion, "leave", G_CALLBACK(on_pointer_out), NULL);
  gtk_widget_add_controller(widget, all);
  gtk_widget_add_controller(widget, motion);
}

// ---- The keyboard

// Text of the input method's: of the key that it was just given, or of its own accord.
static void on_commit(GtkIMContext *method, const char *text) {
  (void)method;
  if (app.is_typing) {
    g_string_append(app.typed, text);
    return;
  }
  flint_view_text(app.view, text);
  hand_on();
}

typedef struct {
  guint keyval, place;
  unsigned modifiers;
} Key;

// Says a key, with its name for the page: its text, where it has no other.
static uint64_t say_key(const Key *key, const char *text, enum flint_view_command command, gboolean down) {
  char letter[8] = "";
  gunichar c = gdk_keyval_to_unicode(key->keyval);
  if (c >= 0x20 && c != 0x7f) letter[g_unichar_to_utf8(c, letter)] = '\0';
  const char *name = flint_view_key_of(key->keyval);
  if (name == NULL) name = text != NULL && command == FLINT_VIEW_NO_COMMAND ? text : letter[0] != '\0' ? letter : "Unidentified";
  struct flint_view_key said = {.key = name, .code = flint_view_code_of(key->place), .text = text, .command = command};
  return flint_view_press_key(app.view, &said, down, key->modifiers);
}

// The clipboard's text is the page's only now that its user pastes it.
static void on_clipboard(GObject *clipboard, GAsyncResult *result, gpointer data) {
  g_autofree Key *key = data;
  g_autofree char *text = gdk_clipboard_read_text_finish(GDK_CLIPBOARD(clipboard), result, NULL);
  if (text == NULL || say_key(key, text, FLINT_VIEW_PASTE, TRUE) == 0) return;
  say_key(key, NULL, FLINT_VIEW_NO_COMMAND, FALSE);
  hand_on();
}

static gboolean on_key(GtkEventControllerKey *controller, guint keyval, guint keycode, GdkModifierType state) {
  // X11's keycodes, which GTK has on Wayland too, are 8 more than Linux's.
  Key key = {keyval, keycode - 8, modifiers_of(state)};
  enum flint_view_command command = flint_view_command_of(keyval, key.place, key.modifiers);
  if (command == FLINT_VIEW_PASTE) {
    app.pasted = key.place;
    gdk_clipboard_read_text_async(gtk_widget_get_clipboard(app.place), NULL, on_clipboard, g_memdup2(&key, sizeof key));
    return TRUE;
  }
  struct flint_view_rect caret;
  g_string_truncate(app.typed, 0);
  gboolean is_taken = FALSE;
  if (command == FLINT_VIEW_NO_COMMAND && flint_view_caret(app.view, &caret)) {
    app.is_typing = TRUE;
    is_taken = gtk_im_context_filter_keypress(app.method, gtk_event_controller_get_current_event(GTK_EVENT_CONTROLLER(controller)));
    app.is_typing = FALSE;
  }
  gunichar c = gdk_keyval_to_unicode(keyval);
  if (!is_taken && app.typed->len == 0 && c >= 0x20 && c != 0x7f && !(key.modifiers & (FLINT_VIEW_CONTROL | FLINT_VIEW_ALT | FLINT_VIEW_META))) g_string_append_unichar(app.typed, c);
  // A key that the input method kept, as the first of two that make a letter, is the page's without a text.
  uint64_t number = say_key(&key, app.typed->len > 0 ? app.typed->str : NULL, command, TRUE);
  if (key.modifiers == FLINT_VIEW_CONTROL && (keyval == GDK_KEY_q || keyval == GDK_KEY_Q)) app.quit = number;
  if (app.times && app.key == 0) {
    app.key = number;
    app.since = g_get_monotonic_time();
  }
  hand_on();
  return TRUE;
}

static void on_key_up(GtkEventControllerKey *controller, guint keyval, guint keycode, GdkModifierType state) {
  Key key = {keyval, keycode - 8, modifiers_of(state)};
  gtk_im_context_filter_keypress(app.method, gtk_event_controller_get_current_event(GTK_EVENT_CONTROLLER(controller)));
  // What pasted went down and up as its text came, whatever else is held by now.
  if (key.place == app.pasted) {
    app.pasted = 0;
    return;
  }
  say_key(&key, NULL, FLINT_VIEW_NO_COMMAND, FALSE);
  hand_on();
}

static void on_focus_in(void) {
  gtk_im_context_focus_in(app.method);
  flint_view_focus(app.view, TRUE, app.from);
  app.from = FLINT_VIEW_FROM_NOWHERE;
  hand_on();
}

static void on_focus_out(void) {
  gtk_im_context_focus_out(app.method);
  flint_view_focus(app.view, FALSE, FLINT_VIEW_FROM_NOWHERE);
  hand_on();
}

// ---- The page's dialogs

static void answer(gboolean accept) {
  const char *text = app.entry != NULL ? gtk_editable_get_text(GTK_EDITABLE(app.entry)) : NULL;
  flint_view_answer(app.view, app.asked, accept, text);
  GtkWidget *dialog = g_steal_pointer(&app.dialog);
  gtk_window_destroy(GTK_WINDOW(dialog));
  hand_on();
}

static void on_accept(void) { answer(TRUE); }
static void on_dismiss(void) { answer(FALSE); }

static gboolean on_dialog_closed(void) {
  answer(FALSE);
  return TRUE;
}

static gboolean on_dialog_key(GtkEventControllerKey *controller, guint keyval) {
  (void)controller;
  if (keyval != GDK_KEY_Escape) return FALSE;
  answer(FALSE);
  return TRUE;
}

static void ask(const struct flint_view_dialog *asked) {
  // The last one may be over without an answer.
  if (app.dialog != NULL) gtk_window_destroy(GTK_WINDOW(g_steal_pointer(&app.dialog)));
  app.entry = NULL;
  if (asked == NULL) return;
  app.asked = asked->number;
  gboolean leaves = asked->kind == FLINT_VIEW_LEAVE_PAGE;
  app.dialog = gtk_window_new();
  gtk_window_set_transient_for(GTK_WINDOW(app.dialog), GTK_WINDOW(app.window));
  gtk_window_set_modal(GTK_WINDOW(app.dialog), TRUE);
  gtk_window_set_resizable(GTK_WINDOW(app.dialog), FALSE);
  gtk_window_set_title(GTK_WINDOW(app.dialog), leaves ? "Leave this page?" : "The page says");
  GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 12), *buttons = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
  gtk_widget_set_margin_top(box, 18);
  gtk_widget_set_margin_bottom(box, 18);
  gtk_widget_set_margin_start(box, 18);
  gtk_widget_set_margin_end(box, 18);
  // Whose words these are stands over them, so that they are not taken for the application's: in the dialog, since a title may not be shown, and
  // never cut at its end, where an origin says whose it is.
  GtkWidget *origin = gtk_label_new(asked->origin);
  gtk_label_set_ellipsize(GTK_LABEL(origin), PANGO_ELLIPSIZE_START);
  gtk_label_set_max_width_chars(GTK_LABEL(origin), 60);
  gtk_widget_add_css_class(origin, "heading");
  gtk_box_append(GTK_BOX(box), origin);
  GtkWidget *text = gtk_label_new(leaves ? "What was typed into it may be lost." : asked->text);
  gtk_label_set_wrap(GTK_LABEL(text), TRUE);
  gtk_label_set_max_width_chars(GTK_LABEL(text), 60);
  // A page's text may be longer than any screen.
  gtk_label_set_lines(GTK_LABEL(text), 12);
  gtk_label_set_ellipsize(GTK_LABEL(text), PANGO_ELLIPSIZE_END);
  gtk_box_append(GTK_BOX(box), text);
  if (asked->kind == FLINT_VIEW_PROMPT) {
    app.entry = gtk_entry_new();
    gtk_editable_set_text(GTK_EDITABLE(app.entry), asked->offered);
    gtk_entry_set_activates_default(GTK_ENTRY(app.entry), TRUE);
    gtk_box_append(GTK_BOX(box), app.entry);
  }
  gtk_widget_set_halign(buttons, GTK_ALIGN_END);
  if (asked->kind != FLINT_VIEW_ALERT) {
    GtkWidget *dismiss = gtk_button_new_with_label(leaves ? "Stay" : "Cancel");
    g_signal_connect(dismiss, "clicked", G_CALLBACK(on_dismiss), NULL);
    gtk_box_append(GTK_BOX(buttons), dismiss);
  }
  GtkWidget *accept = gtk_button_new_with_label(leaves ? "Leave" : "OK");
  g_signal_connect(accept, "clicked", G_CALLBACK(on_accept), NULL);
  gtk_box_append(GTK_BOX(buttons), accept);
  gtk_box_append(GTK_BOX(box), buttons);
  gtk_window_set_child(GTK_WINDOW(app.dialog), box);
  gtk_window_set_default_widget(GTK_WINDOW(app.dialog), accept);
  GtkEventController *keys = gtk_event_controller_key_new();
  g_signal_connect(keys, "key-pressed", G_CALLBACK(on_dialog_key), NULL);
  gtk_widget_add_controller(app.dialog, keys);
  g_signal_connect(app.dialog, "close-request", G_CALLBACK(on_dialog_closed), NULL);
  gtk_window_present(GTK_WINDOW(app.dialog));
  if (app.entry == NULL) gtk_widget_grab_focus(accept);
}

// ---- What flint says

// Whose page the picture is of: its origin, which the page cannot choose, and not its title, which it can.
static void tell_address(void) {
  const struct flint_view_page *page = flint_view_shown_page(app.view), *told = flint_view_told_page(app.view);
  g_autofree char *text = NULL;
  if (flint_view_why(app.view) != NULL) {
    text = g_strdup_printf("The page is over: %s", flint_view_why(app.view));
  } else if (page != NULL) {
    text = g_strdup_printf("%s%s", page->secure ? "" : "Not secure: ", page->origin);
  } else if (told != NULL && told->failed != NULL) {
    text = g_strdup_printf("%s could not be shown: %s", told->origin, told->failed);
  }
  gtk_label_set_text(GTK_LABEL(app.address), text != NULL ? text : "");
}

static void draw_again(enum flint_view_layer layer) {
  g_clear_object(&app.textures[layer]);
  const struct flint_view_picture *picture = flint_view_picture_of(app.view, layer);
  if (picture != NULL) {
    gsize stride = (gsize)picture->width * 4;
    g_autoptr(GBytes) pixels = g_bytes_new(picture->pixels, stride * (gsize)picture->height);
    app.textures[layer] = gdk_memory_texture_new(picture->width, picture->height, GDK_MEMORY_R8G8B8A8, pixels, stride);
  }
  if (layer == FLINT_VIEW_LAYER_PAGE) {
    gtk_widget_queue_draw(app.place);
  } else {
    float_list();
  }
}

static void take(void) {
  enum flint_view_status status = flint_view_take(app.view);
  gboolean changed[2] = {FALSE, FALSE};
  struct flint_view_event event;
  struct flint_view_rect caret;
  while (flint_view_next(app.view, &event)) {
    switch (event.type) {
      case FLINT_VIEW_EVENT_PICTURE: changed[event.layer] = TRUE; break;
      case FLINT_VIEW_EVENT_FLOAT: changed[FLINT_VIEW_LAYER_FLOAT] = TRUE; break;
      case FLINT_VIEW_EVENT_PAGE:
        changed[FLINT_VIEW_LAYER_PAGE] = TRUE;
        tell_address();
        break;
      case FLINT_VIEW_EVENT_CARET:
        // The input method shows its own words there.
        if (flint_view_caret(app.view, &caret)) gtk_im_context_set_cursor_location(app.method, &(GdkRectangle){caret.x, caret.y, caret.width, caret.height});
        break;
      case FLINT_VIEW_EVENT_CURSOR: gtk_widget_set_cursor_from_name(app.place, flint_view_cursor(app.view)); break;
      case FLINT_VIEW_EVENT_COPIED: gdk_clipboard_set_text(gtk_widget_get_clipboard(app.place), event.text); break;
      case FLINT_VIEW_EVENT_DIALOG: ask(event.dialog); break;
      case FLINT_VIEW_EVENT_UNUSED:
        if (event.number == app.quit) gtk_window_close(GTK_WINDOW(app.window));
        break;
      case FLINT_VIEW_EVENT_LEAVE: gtk_widget_child_focus(app.window, event.back ? GTK_DIR_TAB_BACKWARD : GTK_DIR_TAB_FORWARD); break;
      case FLINT_VIEW_EVENT_HOLDER: break;
    }
  }
  for (int layer = 0; layer < 2; layer++) {
    if (changed[layer]) draw_again((enum flint_view_layer)layer);
  }
  const struct flint_view_picture *picture = flint_view_picture_of(app.view, FLINT_VIEW_LAYER_PAGE);
  app.is_due = app.key != 0 && picture != NULL && picture->input >= app.key;
  if (status != FLINT_VIEW_OK) {
    app.reads = 0;
    ask(NULL);
    tell_address();
  }
}

static void on_painted(void) {
  if (!app.is_due) return;
  g_print("%.1f ms\n", (double)(g_get_monotonic_time() - app.since) / 1000);
  app.key = 0;
  app.is_due = FALSE;
}

// ---- The program's side: this one only opens the page

static void request(const char *method, const char *params) {
  static int count = 0;
  g_autofree char *line = g_strdup_printf("{\"id\":\"%d\",\"method\":\"%s\",\"params\":%s}\n", ++count, method, params);
  if (write(app.process.input, line, strlen(line)) < 0) g_printerr("flint is gone\n");
}

static gboolean on_answer(int fd, GIOCondition condition, gpointer data) {
  (void)condition, (void)data;
  char answers[4096];
  ssize_t count = read(fd, answers, sizeof answers);
  if (count <= 0) {
    app.answers = 0;
    return G_SOURCE_REMOVE;
  }
  if (g_strstr_len(answers, count, "\"ok\":false") != NULL) g_printerr("%.*s", (int)count, answers);
  return G_SOURCE_CONTINUE;
}

static void on_reload(void) { request("reload", "{}"); }

// ---- The window

static void on_realized(GtkWidget *window) {
  g_signal_connect(gtk_native_get_surface(GTK_NATIVE(window)), "notify::scale", G_CALLBACK(on_scale), NULL);
  if (app.times) g_signal_connect(gtk_widget_get_frame_clock(window), "after-paint", G_CALLBACK(on_painted), NULL);
}

static void on_activate(GtkApplication *application) {
  app.view = flint_view_start(app.flint, app.config, &app.process);
  if (app.view == NULL) {
    g_printerr("%s does not start: %s\n", app.flint, g_strerror(errno));
    return;
  }
  app.typed = g_string_new(NULL);
  app.window = gtk_application_window_new(application);
  gtk_window_set_title(GTK_WINDOW(app.window), "A page of flint's");
  gtk_window_set_default_size(GTK_WINDOW(app.window), 800, 600);
  GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0), *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
  GtkWidget *reload = gtk_button_new_from_icon_name("view-refresh-symbolic");
  gtk_widget_set_tooltip_text(reload, "Load the page again");
  g_signal_connect(reload, "clicked", G_CALLBACK(on_reload), NULL);
  app.address = gtk_label_new("");
  gtk_label_set_ellipsize(GTK_LABEL(app.address), PANGO_ELLIPSIZE_START);
  gtk_widget_add_css_class(bar, "toolbar");
  gtk_box_append(GTK_BOX(bar), reload);
  gtk_box_append(GTK_BOX(bar), app.address);

  app.place = g_object_new(place_get_type(), "hexpand", TRUE, "vexpand", TRUE, NULL);
  app.list = g_object_new(list_get_type(), NULL);
  app.popover = gtk_popover_new();
  gtk_popover_set_child(GTK_POPOVER(app.popover), app.list);
  gtk_popover_set_has_arrow(GTK_POPOVER(app.popover), FALSE);
  // The page closes its list itself, and keeps the keys.
  gtk_popover_set_autohide(GTK_POPOVER(app.popover), FALSE);
  gtk_popover_set_position(GTK_POPOVER(app.popover), GTK_POS_BOTTOM);
  gtk_widget_set_halign(app.popover, GTK_ALIGN_START);
  gtk_widget_add_css_class(app.popover, "page");
  gtk_widget_set_parent(app.popover, app.place);
  g_autoptr(GtkCssProvider) style = gtk_css_provider_new();
  // Nor has it a shadow, which a desktop without transparent windows would draw as a black frame.
  gtk_css_provider_load_from_string(style, "popover.page > contents { padding: 0; border: 0; border-radius: 0; box-shadow: none; min-width: 0; min-height: 0; }");
  gtk_style_context_add_provider_for_display(gdk_display_get_default(), GTK_STYLE_PROVIDER(style), GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);

  hear_pointer(app.place);
  hear_pointer(app.list);
  app.method = gtk_im_multicontext_new();
  gtk_im_context_set_client_widget(app.method, app.place);
  // What is being made is shown by the input method, and not in the page.
  gtk_im_context_set_use_preedit(app.method, FALSE);
  g_signal_connect(app.method, "commit", G_CALLBACK(on_commit), NULL);
  GtkEventController *keys = gtk_event_controller_key_new(), *focus = gtk_event_controller_focus_new();
  g_signal_connect(keys, "key-pressed", G_CALLBACK(on_key), NULL);
  g_signal_connect(keys, "key-released", G_CALLBACK(on_key_up), NULL);
  g_signal_connect(focus, "enter", G_CALLBACK(on_focus_in), NULL);
  g_signal_connect(focus, "leave", G_CALLBACK(on_focus_out), NULL);
  gtk_widget_add_controller(app.place, keys);
  gtk_widget_add_controller(app.place, focus);

  gtk_box_append(GTK_BOX(box), bar);
  gtk_box_append(GTK_BOX(box), app.place);
  gtk_window_set_child(GTK_WINDOW(app.window), box);
  g_signal_connect(app.window, "realize", G_CALLBACK(on_realized), NULL);
  g_signal_connect(app.window, "notify::suspended", G_CALLBACK(on_suspended), NULL);
  app.reads = g_unix_fd_add(flint_view_read_fd(app.view), G_IO_IN | G_IO_HUP, on_readable, NULL);
  app.answers = g_unix_fd_add(app.process.output, G_IO_IN | G_IO_HUP, on_answer, NULL);
  g_autofree char *params = g_strdup_printf("{\"url\":\"%s\"}", app.url);
  request("navigate", params);
  gtk_widget_grab_focus(app.place);
  gtk_window_present(GTK_WINDOW(app.window));
}

int main(int argc, char **argv) {
  app.times = argc == 5 && g_str_equal(argv[1], "--times");
  if (argc != 4 && !app.times) {
    g_printerr("usage: host [--times] FLINT CONFIG URL\n");
    return 2;
  }
  app.flint = argv[argc - 3];
  app.config = argv[argc - 2];
  app.url = argv[argc - 1];
  // A URL has no character that JSON would have otherwise.
  if (!g_uri_is_valid(app.url, G_URI_FLAGS_NONE, NULL) || strpbrk(app.url, "\"\\") != NULL) {
    g_printerr("%s is no URL\n", app.url);
    return 2;
  }
  g_autoptr(GtkApplication) application = gtk_application_new(NULL, G_APPLICATION_NON_UNIQUE);
  g_signal_connect(application, "activate", G_CALLBACK(on_activate), NULL);
  int result = g_application_run(G_APPLICATION(application), 1, argv);
  if (app.view == NULL) return 1;
  // The end of its input is the end of flint's session.
  close(app.process.input);
  flint_view_free(app.view);
  waitpid(app.process.pid, NULL, 0);
  return result;
}
