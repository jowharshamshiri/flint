// A small application that embeds flint: a window of GTK 4's with a page in a part of it, which its user reads and fills in. All that it does
// with the page goes through the library flint_view (crates/flint/view); README.md says how it is built and run.
//
//   host [--times] FLINT CONFIG URL
//
// A page that the page opens, as a sign-in by another service does, has a window of its own beside it.
// --times writes for each key how long it took until the window was painted with what it did.
#include <gtk/gtk.h>

#include <glib-unix.h>
#include <math.h>
#include <sys/wait.h>
#include <unistd.h>

#include "flint_view.h"

// A page, each in a window of its own: the session's, and those that pages open.
typedef struct {
  // Its own, and never another's: an address may be given again, once a page is closed.
  guint64 number;
  flint_view *view;
  GtkWidget *window, *address, *place, *popover, *list;
  // The pictures as GTK draws them, and which of them is another than was drawn.
  GdkTexture *textures[2];
  gboolean changed[2];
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
} Page;

// The widget in which a page is, and the one in which what floats over it is.
typedef struct {
  GtkWidget parent;
  Page *page;
} Place;
typedef GtkWidgetClass PlaceClass;

static struct {
  const char *flint, *config, *url;
  gboolean times;
  GtkApplication *application;
  struct flint_view_process process;
  guint reads, writes, answers;
  // The session's page first, as long as the application runs. Its view stands for the streams, which all have in common.
  GPtrArray *pages;
} app;

static Page *own(void) { return app.pages->pdata[0]; }

// The page of this number; NULL for one that is closed.
static Page *page_by(guint64 number) {
  for (guint i = 0; i < app.pages->len; i++) {
    Page *page = app.pages->pdata[i];
    if (page->number == number) return page;
  }
  return NULL;
}

// The page of a view that is there.
static Page *page_of(const flint_view *view) {
  for (guint i = 0; i < app.pages->len; i++) {
    Page *page = app.pages->pdata[i];
    if (page->view == view) return page;
  }
  return NULL;
}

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
  flint_view_send(own()->view);
  if (flint_view_wants_write(own()->view)) return G_SOURCE_CONTINUE;
  app.writes = 0;
  return G_SOURCE_REMOVE;
}

// Hands on what was said: called once at the end of whatever says something.
static void hand_on(void) {
  flint_view_send(own()->view);
  if (flint_view_wants_write(own()->view) && app.writes == 0) app.writes = g_unix_fd_add(flint_view_write_fd(own()->view), G_IO_OUT, on_writable, NULL);
}

// ---- The page's place

// Asks for the page in the size that its place has, in the pixels of the screen that it is on.
static void show(Page *page) {
  GtkNative *native = gtk_widget_get_native(page->place);
  int width = gtk_widget_get_width(page->place), height = gtk_widget_get_height(page->place);
  if (native == NULL || width < 1 || height < 1 || gtk_window_is_suspended(GTK_WINDOW(page->window))) return;
  flint_view_show(page->view, width, height, gdk_surface_get_scale(gtk_native_get_surface(native)), TRUE, TRUE);
  hand_on();
}

static void on_scale(GObject *surface, GParamSpec *scale, gpointer page) {
  (void)surface, (void)scale;
  show(page);
}

// A window that nobody can see needs no pictures.
static void on_suspended(GObject *window, GParamSpec *suspended, gpointer data) {
  (void)window, (void)suspended;
  Page *page = data;
  if (gtk_window_is_suspended(GTK_WINDOW(page->window))) {
    flint_view_hide(page->view);
    hand_on();
  } else {
    show(page);
  }
}

// Draws a layer's picture in a widget's corner, each of its pixels on one of the screen's, which a widget's corner need not be.
static void draw(GtkWidget *widget, GtkSnapshot *snapshot, const Page *page, enum flint_view_layer layer) {
  GdkTexture *texture = page->textures[layer];
  if (texture == NULL) return;
  GtkNative *native = gtk_widget_get_native(widget);
  double x = 0, y = 0, scale = flint_view_scale(page->view);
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

static void place_snapshot(GtkWidget *widget, GtkSnapshot *snapshot) { draw(widget, snapshot, ((Place *)widget)->page, FLINT_VIEW_LAYER_PAGE); }

static void place_allocate(GtkWidget *widget, int width, int height, int baseline) {
  (void)width, (void)height, (void)baseline;
  Page *page = ((Place *)widget)->page;
  show(page);
  gtk_popover_present(GTK_POPOVER(page->popover));
}

// Tab comes into the page from one of its sides. Within it Tab is the page's, which says when it leaves.
static gboolean place_focus(GtkWidget *widget, GtkDirectionType direction) {
  Page *page = ((Place *)widget)->page;
  if (gtk_widget_has_focus(widget)) return FALSE;
  page->from = direction == GTK_DIR_TAB_FORWARD ? FLINT_VIEW_FROM_START : direction == GTK_DIR_TAB_BACKWARD ? FLINT_VIEW_FROM_END : FLINT_VIEW_FROM_NOWHERE;
  return gtk_widget_grab_focus(widget);
}

static void place_dispose(GObject *object) {
  Page *page = ((Place *)object)->page;
  if (page != NULL) g_clear_pointer(&page->popover, gtk_widget_unparent);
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
typedef Place List;
typedef GtkWidgetClass ListClass;
G_DEFINE_TYPE(List, list, GTK_TYPE_WIDGET)
static void list_snapshot(GtkWidget *widget, GtkSnapshot *snapshot) { draw(widget, snapshot, ((List *)widget)->page, FLINT_VIEW_LAYER_FLOAT); }
static void list_class_init(ListClass *class) { GTK_WIDGET_CLASS(class)->snapshot = list_snapshot; }
static void list_init(List *list) { (void)list; }

static void float_list(Page *page) {
  int x, y;
  double scale = flint_view_scale(page->view);
  GdkTexture *texture = page->textures[FLINT_VIEW_LAYER_FLOAT];
  if (!flint_view_float_at(page->view, &x, &y) || texture == NULL) {
    gtk_popover_popdown(GTK_POPOVER(page->popover));
    return;
  }
  gtk_widget_set_size_request(page->list, (int)ceil(gdk_texture_get_width(texture) / scale), (int)ceil(gdk_texture_get_height(texture) / scale));
  gtk_popover_set_pointing_to(GTK_POPOVER(page->popover), &(GdkRectangle){x, y - 1, 1, 1});
  gtk_popover_popup(GTK_POPOVER(page->popover));
  gtk_widget_queue_draw(page->list);
}

// ---- The pointer

static unsigned modifiers_of(GdkModifierType state) {
  return (state & GDK_SHIFT_MASK ? FLINT_VIEW_SHIFT : 0) | (state & GDK_CONTROL_MASK ? FLINT_VIEW_CONTROL : 0) | (state & GDK_ALT_MASK ? FLINT_VIEW_ALT : 0) |
         (state & (GDK_META_MASK | GDK_SUPER_MASK) ? FLINT_VIEW_META : 0) | (state & GDK_LOCK_MASK ? FLINT_VIEW_CAPS_LOCK : 0);
}

// A notch of a wheel, in CSS pixels.
static const double NOTCH = 60;

static gboolean on_pointer(GtkEventControllerLegacy *controller, GdkEvent *event, gpointer data) {
  Page *page = data;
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
  if (widget == page->list) flint_view_float_at(page->view, &list_x, &list_y);
  x = at.x + list_x;
  y = at.y + list_y;
  unsigned modifiers = modifiers_of(gdk_event_get_modifier_state(event));
  if (type == GDK_MOTION_NOTIFY) {
    flint_view_move(page->view, x, y, modifiers);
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
    flint_view_wheel(page->view, x, y, across * unit, down * unit, modifiers);
  } else {
    static const int buttons[] = {[1] = FLINT_VIEW_LEFT, [2] = FLINT_VIEW_MIDDLE, [3] = FLINT_VIEW_RIGHT, [8] = FLINT_VIEW_BACK, [9] = FLINT_VIEW_FORWARD};
    guint button = gdk_button_event_get_button(event);
    if (button < 1 || button > 9 || (button > 3 && button < 8)) return FALSE;
    if (type == GDK_BUTTON_PRESS) gtk_widget_grab_focus(page->place);
    flint_view_press(page->view, (enum flint_view_button)buttons[button], type == GDK_BUTTON_PRESS, x, y, modifiers);
  }
  hand_on();
  return TRUE;
}

static void on_pointer_out(GtkEventControllerMotion *controller, gpointer data) {
  Page *page = data;
  flint_view_out(page->view, modifiers_of(gtk_event_controller_get_current_event_state(GTK_EVENT_CONTROLLER(controller))));
  hand_on();
}

static void hear_pointer(Page *page, GtkWidget *widget) {
  GtkEventController *all = gtk_event_controller_legacy_new(), *motion = gtk_event_controller_motion_new();
  g_signal_connect(all, "event", G_CALLBACK(on_pointer), page);
  g_signal_connect(motion, "leave", G_CALLBACK(on_pointer_out), page);
  gtk_widget_add_controller(widget, all);
  gtk_widget_add_controller(widget, motion);
}

// ---- The keyboard

// Text of the input method's: of the key that it was just given, or of its own accord.
static void on_commit(GtkIMContext *method, const char *text, gpointer data) {
  (void)method;
  Page *page = data;
  if (page->is_typing) {
    g_string_append(page->typed, text);
    return;
  }
  flint_view_text(page->view, text);
  hand_on();
}

typedef struct {
  guint keyval, place;
  unsigned modifiers;
} Key;

// A key that pastes, and where, while the clipboard is read.
typedef struct {
  Key key;
  guint64 page;
} Paste;

// Says a key, with its name for the page: its text, where it has no other.
static uint64_t say_key(Page *page, const Key *key, const char *text, enum flint_view_command command, gboolean down) {
  char letter[8] = "";
  gunichar c = gdk_keyval_to_unicode(key->keyval);
  if (c >= 0x20 && c != 0x7f) letter[g_unichar_to_utf8(c, letter)] = '\0';
  const char *name = flint_view_key_of(key->keyval);
  if (name == NULL) name = text != NULL && command == FLINT_VIEW_NO_COMMAND ? text : letter[0] != '\0' ? letter : "Unidentified";
  struct flint_view_key said = {.key = name, .code = flint_view_code_of(key->place), .text = text, .command = command};
  return flint_view_press_key(page->view, &said, down, key->modifiers);
}

// The clipboard's text is the page's only now that its user pastes it.
static void on_clipboard(GObject *clipboard, GAsyncResult *result, gpointer data) {
  g_autofree Paste *paste = data;
  const Key *key = &paste->key;
  g_autofree char *text = gdk_clipboard_read_text_finish(GDK_CLIPBOARD(clipboard), result, NULL);
  // The page may be closed since, and the text is for no other.
  Page *page = page_by(paste->page);
  if (page == NULL || text == NULL || say_key(page, key, text, FLINT_VIEW_PASTE, TRUE) == 0) return;
  say_key(page, key, NULL, FLINT_VIEW_NO_COMMAND, FALSE);
  hand_on();
}

static gboolean on_key(GtkEventControllerKey *controller, guint keyval, guint keycode, GdkModifierType state, gpointer data) {
  Page *page = data;
  // X11's keycodes, which GTK has on Wayland too, are 8 more than Linux's.
  Key key = {keyval, keycode - 8, modifiers_of(state)};
  enum flint_view_command command = flint_view_command_of(keyval, key.place, key.modifiers);
  if (command == FLINT_VIEW_PASTE) {
    page->pasted = key.place;
    gdk_clipboard_read_text_async(gtk_widget_get_clipboard(page->place), NULL, on_clipboard, g_memdup2(&(Paste){key, page->number}, sizeof(Paste)));
    return TRUE;
  }
  struct flint_view_rect caret;
  g_string_truncate(page->typed, 0);
  gboolean is_taken = FALSE;
  if (command == FLINT_VIEW_NO_COMMAND && flint_view_caret(page->view, &caret)) {
    page->is_typing = TRUE;
    is_taken = gtk_im_context_filter_keypress(page->method, gtk_event_controller_get_current_event(GTK_EVENT_CONTROLLER(controller)));
    page->is_typing = FALSE;
  }
  gunichar c = gdk_keyval_to_unicode(keyval);
  if (!is_taken && page->typed->len == 0 && c >= 0x20 && c != 0x7f && !(key.modifiers & (FLINT_VIEW_CONTROL | FLINT_VIEW_ALT | FLINT_VIEW_META))) g_string_append_unichar(page->typed, c);
  // A key that the input method kept, as the first of two that make a letter, is the page's without a text.
  uint64_t number = say_key(page, &key, page->typed->len > 0 ? page->typed->str : NULL, command, TRUE);
  if (key.modifiers == FLINT_VIEW_CONTROL && (keyval == GDK_KEY_q || keyval == GDK_KEY_Q)) page->quit = number;
  if (app.times && page->key == 0) {
    page->key = number;
    page->since = g_get_monotonic_time();
  }
  hand_on();
  return TRUE;
}

static void on_key_up(GtkEventControllerKey *controller, guint keyval, guint keycode, GdkModifierType state, gpointer data) {
  Page *page = data;
  Key key = {keyval, keycode - 8, modifiers_of(state)};
  gtk_im_context_filter_keypress(page->method, gtk_event_controller_get_current_event(GTK_EVENT_CONTROLLER(controller)));
  // What pasted went down and up as its text came, whatever else is held by now.
  if (key.place == page->pasted) {
    page->pasted = 0;
    return;
  }
  say_key(page, &key, NULL, FLINT_VIEW_NO_COMMAND, FALSE);
  hand_on();
}

static void on_focus_in(GtkEventControllerFocus *controller, gpointer data) {
  (void)controller;
  Page *page = data;
  gtk_im_context_focus_in(page->method);
  flint_view_focus(page->view, TRUE, page->from);
  page->from = FLINT_VIEW_FROM_NOWHERE;
  hand_on();
}

static void on_focus_out(GtkEventControllerFocus *controller, gpointer data) {
  (void)controller;
  Page *page = data;
  gtk_im_context_focus_out(page->method);
  flint_view_focus(page->view, FALSE, FLINT_VIEW_FROM_NOWHERE);
  hand_on();
}

// ---- The page's dialogs

static void answer(Page *page, gboolean accept) {
  const char *text = page->entry != NULL ? gtk_editable_get_text(GTK_EDITABLE(page->entry)) : NULL;
  flint_view_answer(page->view, page->asked, accept, text);
  GtkWidget *dialog = g_steal_pointer(&page->dialog);
  gtk_window_destroy(GTK_WINDOW(dialog));
  hand_on();
}

static void on_accept(GtkButton *button, gpointer page) {
  (void)button;
  answer(page, TRUE);
}

static void on_dismiss(GtkButton *button, gpointer page) {
  (void)button;
  answer(page, FALSE);
}

static gboolean on_dialog_closed(GtkWindow *dialog, gpointer page) {
  (void)dialog;
  answer(page, FALSE);
  return TRUE;
}

static gboolean on_dialog_key(GtkEventControllerKey *controller, guint keyval, guint keycode, GdkModifierType state, gpointer page) {
  (void)controller, (void)keycode, (void)state;
  if (keyval != GDK_KEY_Escape) return FALSE;
  answer(page, FALSE);
  return TRUE;
}

static void ask(Page *page, const struct flint_view_dialog *asked) {
  // The last one may be over without an answer.
  if (page->dialog != NULL) gtk_window_destroy(GTK_WINDOW(g_steal_pointer(&page->dialog)));
  page->entry = NULL;
  if (asked == NULL) return;
  page->asked = asked->number;
  gboolean leaves = asked->kind == FLINT_VIEW_LEAVE_PAGE;
  page->dialog = gtk_window_new();
  gtk_window_set_transient_for(GTK_WINDOW(page->dialog), GTK_WINDOW(page->window));
  gtk_window_set_modal(GTK_WINDOW(page->dialog), TRUE);
  gtk_window_set_resizable(GTK_WINDOW(page->dialog), FALSE);
  gtk_window_set_title(GTK_WINDOW(page->dialog), leaves ? "Leave this page?" : "The page says");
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
    page->entry = gtk_entry_new();
    gtk_editable_set_text(GTK_EDITABLE(page->entry), asked->offered);
    gtk_entry_set_activates_default(GTK_ENTRY(page->entry), TRUE);
    gtk_box_append(GTK_BOX(box), page->entry);
  }
  gtk_widget_set_halign(buttons, GTK_ALIGN_END);
  if (asked->kind != FLINT_VIEW_ALERT) {
    GtkWidget *dismiss = gtk_button_new_with_label(leaves ? "Stay" : "Cancel");
    g_signal_connect(dismiss, "clicked", G_CALLBACK(on_dismiss), page);
    gtk_box_append(GTK_BOX(buttons), dismiss);
  }
  GtkWidget *accept = gtk_button_new_with_label(leaves ? "Leave" : "OK");
  g_signal_connect(accept, "clicked", G_CALLBACK(on_accept), page);
  gtk_box_append(GTK_BOX(buttons), accept);
  gtk_box_append(GTK_BOX(box), buttons);
  gtk_window_set_child(GTK_WINDOW(page->dialog), box);
  gtk_window_set_default_widget(GTK_WINDOW(page->dialog), accept);
  GtkEventController *keys = gtk_event_controller_key_new();
  g_signal_connect(keys, "key-pressed", G_CALLBACK(on_dialog_key), page);
  gtk_widget_add_controller(page->dialog, keys);
  g_signal_connect(page->dialog, "close-request", G_CALLBACK(on_dialog_closed), page);
  gtk_window_present(GTK_WINDOW(page->dialog));
  if (page->entry == NULL) gtk_widget_grab_focus(accept);
}

// ---- What flint says

// Whose page the picture is of: its origin, which the page cannot choose, and not its title, which it can.
static void tell_address(Page *page) {
  const struct flint_view_page *shown = flint_view_shown_page(page->view), *told = flint_view_told_page(page->view);
  g_autofree char *text = NULL;
  if (flint_view_why(page->view) != NULL) {
    text = g_strdup_printf("The page is over: %s", flint_view_why(page->view));
  } else if (shown != NULL) {
    text = g_strdup_printf("%s%s", shown->secure ? "" : "Not secure: ", shown->origin);
  } else if (told != NULL && told->failed != NULL) {
    text = g_strdup_printf("%s could not be shown: %s", told->origin, told->failed);
  }
  gtk_label_set_text(GTK_LABEL(page->address), text != NULL ? text : "");
}

static void draw_again(Page *page, enum flint_view_layer layer) {
  g_clear_object(&page->textures[layer]);
  const struct flint_view_picture *picture = flint_view_picture_of(page->view, layer);
  if (picture != NULL) {
    gsize stride = (gsize)picture->width * 4;
    g_autoptr(GBytes) pixels = g_bytes_new(picture->pixels, stride * (gsize)picture->height);
    page->textures[layer] = gdk_memory_texture_new(picture->width, picture->height, GDK_MEMORY_R8G8B8A8, pixels, stride);
  }
  if (layer == FLINT_VIEW_LAYER_PAGE) {
    gtk_widget_queue_draw(page->place);
  } else {
    float_list(page);
  }
}

static void open_window(flint_view *view, int width, int height, const Page *opener);

// The page is no more, and its window with it.
static void forget(Page *page) {
  g_ptr_array_remove(app.pages, page);
  ask(page, NULL);
  gtk_im_context_set_client_widget(page->method, NULL);
  g_clear_pointer(&page->popover, gtk_widget_unparent);
  ((Place *)page->place)->page = NULL;
  GtkWidget *window = page->window;
  g_signal_handlers_disconnect_by_data(window, page);
  g_signal_handlers_disconnect_by_data(gtk_native_get_surface(GTK_NATIVE(window)), page);
  gtk_window_destroy(GTK_WINDOW(window));
  g_object_unref(page->method);
  g_clear_object(&page->textures[0]);
  g_clear_object(&page->textures[1]);
  g_string_free(page->typed, TRUE);
  g_free(page);
}

static void hear(Page *page, const struct flint_view_event *event) {
  struct flint_view_rect caret;
  switch (event->type) {
    case FLINT_VIEW_EVENT_PICTURE: page->changed[event->layer] = TRUE; break;
    case FLINT_VIEW_EVENT_FLOAT: page->changed[FLINT_VIEW_LAYER_FLOAT] = TRUE; break;
    case FLINT_VIEW_EVENT_PAGE:
      page->changed[FLINT_VIEW_LAYER_PAGE] = TRUE;
      tell_address(page);
      break;
    case FLINT_VIEW_EVENT_CARET:
      // The input method shows its own words there.
      if (flint_view_caret(page->view, &caret)) gtk_im_context_set_cursor_location(page->method, &(GdkRectangle){caret.x, caret.y, caret.width, caret.height});
      break;
    case FLINT_VIEW_EVENT_CURSOR: gtk_widget_set_cursor_from_name(page->place, flint_view_cursor(page->view)); break;
    case FLINT_VIEW_EVENT_COPIED: gdk_clipboard_set_text(gtk_widget_get_clipboard(page->place), event->text); break;
    case FLINT_VIEW_EVENT_DIALOG: ask(page, event->dialog); break;
    case FLINT_VIEW_EVENT_UNUSED:
      if (event->number == page->quit) gtk_window_close(GTK_WINDOW(page->window));
      break;
    case FLINT_VIEW_EVENT_LEAVE: gtk_widget_child_focus(page->window, event->back ? GTK_DIR_TAB_BACKWARD : GTK_DIR_TAB_FORWARD); break;
    case FLINT_VIEW_EVENT_HOLDER: break;
    case FLINT_VIEW_EVENT_OPENED: break;
    case FLINT_VIEW_EVENT_CLOSED: forget(page); break;
    case FLINT_VIEW_EVENT_RAISE: gtk_window_present(GTK_WINDOW(page->window)); break;
  }
}

static void take(void) {
  enum flint_view_status status = flint_view_take(own()->view);
  struct flint_view_event event;
  while (flint_view_next(own()->view, &event)) {
    // Each page that is opened has a window here, whether it asked for one or for a tab.
    if (event.type == FLINT_VIEW_EVENT_OPENED) open_window(event.view, event.width, event.height, event.opener != NULL ? page_of(event.opener) : NULL);
    Page *page = page_of(event.view);
    if (page != NULL) hear(page, &event);
  }
  // Without its session no opened page is there either.
  while (status != FLINT_VIEW_OK && app.pages->len > 1) forget(app.pages->pdata[1]);
  for (guint i = 0; i < app.pages->len; i++) {
    Page *page = app.pages->pdata[i];
    for (int layer = 0; layer < 2; layer++) {
      if (page->changed[layer]) draw_again(page, (enum flint_view_layer)layer);
      page->changed[layer] = FALSE;
    }
    const struct flint_view_picture *picture = flint_view_picture_of(page->view, FLINT_VIEW_LAYER_PAGE);
    page->is_due = page->key != 0 && picture != NULL && picture->input >= page->key;
  }
  if (status != FLINT_VIEW_OK) {
    app.reads = 0;
    ask(own(), NULL);
    tell_address(own());
  }
}

static void on_painted(GdkFrameClock *clock, gpointer data) {
  (void)clock;
  Page *page = data;
  if (!page->is_due) return;
  g_print("%.1f ms\n", (double)(g_get_monotonic_time() - page->since) / 1000);
  page->key = 0;
  page->is_due = FALSE;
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

static void on_realized(GtkWidget *window, gpointer page) {
  g_signal_connect(gtk_native_get_surface(GTK_NATIVE(window)), "notify::scale", G_CALLBACK(on_scale), page);
  if (app.times) g_signal_connect(gtk_widget_get_frame_clock(window), "after-paint", G_CALLBACK(on_painted), page);
}

// The window of an opened page goes once flint says that the page is no more. With that of the session's own go all, and the application ends.
static gboolean on_close(GtkWindow *window, gpointer data) {
  (void)window;
  Page *page = data;
  if (page == own()) {
    while (app.pages->len > 1) forget(app.pages->pdata[1]);
    return FALSE;
  }
  flint_view_close(page->view);
  hand_on();
  return TRUE;
}

// Makes a window for a page, with a place of this size for it if it asks for one.
static void open_window(flint_view *view, int width, int height, const Page *opener) {
  static guint64 count = 0;
  Page *page = g_new0(Page, 1);
  page->number = ++count;
  gboolean is_own = app.pages->len == 0;
  page->view = view;
  g_ptr_array_add(app.pages, page);
  page->typed = g_string_new(NULL);
  page->window = gtk_application_window_new(app.application);
  gtk_window_set_title(GTK_WINDOW(page->window), "A page of flint's");
  if (opener != NULL) gtk_window_set_transient_for(GTK_WINDOW(page->window), GTK_WINDOW(opener->window));
  GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0), *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
  if (is_own) {
    // The program's requests are of the session's own page.
    GtkWidget *reload = gtk_button_new_from_icon_name("view-refresh-symbolic");
    gtk_widget_set_tooltip_text(reload, "Load the page again");
    g_signal_connect(reload, "clicked", G_CALLBACK(on_reload), NULL);
    gtk_box_append(GTK_BOX(bar), reload);
  }
  page->address = gtk_label_new("");
  gtk_label_set_ellipsize(GTK_LABEL(page->address), PANGO_ELLIPSIZE_START);
  gtk_widget_add_css_class(bar, "toolbar");
  gtk_box_append(GTK_BOX(bar), page->address);

  page->place = g_object_new(place_get_type(), "hexpand", TRUE, "vexpand", TRUE, NULL);
  page->list = g_object_new(list_get_type(), NULL);
  ((Place *)page->place)->page = ((List *)page->list)->page = page;
  page->popover = gtk_popover_new();
  gtk_popover_set_child(GTK_POPOVER(page->popover), page->list);
  gtk_popover_set_has_arrow(GTK_POPOVER(page->popover), FALSE);
  // The page closes its list itself, and keeps the keys.
  gtk_popover_set_autohide(GTK_POPOVER(page->popover), FALSE);
  gtk_popover_set_position(GTK_POPOVER(page->popover), GTK_POS_BOTTOM);
  gtk_widget_set_halign(page->popover, GTK_ALIGN_START);
  gtk_widget_add_css_class(page->popover, "page");
  gtk_widget_set_parent(page->popover, page->place);
  hear_pointer(page, page->place);
  hear_pointer(page, page->list);
  page->method = gtk_im_multicontext_new();
  gtk_im_context_set_client_widget(page->method, page->place);
  // What is being made is shown by the input method, and not in the page.
  gtk_im_context_set_use_preedit(page->method, FALSE);
  g_signal_connect(page->method, "commit", G_CALLBACK(on_commit), page);
  GtkEventController *keys = gtk_event_controller_key_new(), *focus = gtk_event_controller_focus_new();
  g_signal_connect(keys, "key-pressed", G_CALLBACK(on_key), page);
  g_signal_connect(keys, "key-released", G_CALLBACK(on_key_up), page);
  g_signal_connect(focus, "enter", G_CALLBACK(on_focus_in), page);
  g_signal_connect(focus, "leave", G_CALLBACK(on_focus_out), page);
  gtk_widget_add_controller(page->place, keys);
  gtk_widget_add_controller(page->place, focus);

  gtk_box_append(GTK_BOX(box), bar);
  gtk_box_append(GTK_BOX(box), page->place);
  // A page that asks for a place of a size gets that, and the bar is above it.
  int above = 0;
  gtk_widget_measure(bar, GTK_ORIENTATION_VERTICAL, -1, NULL, &above, NULL, NULL);
  gtk_window_set_default_size(GTK_WINDOW(page->window), width > 0 ? width : 800, height > 0 ? height + above : 600);
  gtk_window_set_child(GTK_WINDOW(page->window), box);
  g_signal_connect(page->window, "realize", G_CALLBACK(on_realized), page);
  g_signal_connect(page->window, "notify::suspended", G_CALLBACK(on_suspended), page);
  g_signal_connect(page->window, "close-request", G_CALLBACK(on_close), page);
  gtk_widget_grab_focus(page->place);
  gtk_window_present(GTK_WINDOW(page->window));
}

static void on_activate(GtkApplication *application) {
  flint_view *view = flint_view_start(app.flint, app.config, &app.process);
  if (view == NULL) {
    g_printerr("%s does not start: %s\n", app.flint, g_strerror(errno));
    return;
  }
  app.application = application;
  g_autoptr(GtkCssProvider) style = gtk_css_provider_new();
  // What floats over a page has no frame of GTK's, nor a shadow, which a desktop without transparent windows would draw as a black frame.
  gtk_css_provider_load_from_string(style, "popover.page > contents { padding: 0; border: 0; border-radius: 0; box-shadow: none; min-width: 0; min-height: 0; }");
  gtk_style_context_add_provider_for_display(gdk_display_get_default(), GTK_STYLE_PROVIDER(style), GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
  open_window(view, 0, 0, NULL);
  app.reads = g_unix_fd_add(flint_view_read_fd(view), G_IO_IN | G_IO_HUP, on_readable, NULL);
  app.answers = g_unix_fd_add(app.process.output, G_IO_IN | G_IO_HUP, on_answer, NULL);
  g_autofree char *params = g_strdup_printf("{\"url\":\"%s\"}", app.url);
  request("navigate", params);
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
  app.pages = g_ptr_array_new();
  g_autoptr(GtkApplication) application = gtk_application_new(NULL, G_APPLICATION_NON_UNIQUE);
  g_signal_connect(application, "activate", G_CALLBACK(on_activate), NULL);
  int result = g_application_run(G_APPLICATION(application), 1, argv);
  if (app.pages->len == 0) return 1;
  // The end of its input is the end of flint's session.
  close(app.process.input);
  flint_view_free(own()->view);
  waitpid(app.process.pid, NULL, 0);
  return result;
}
