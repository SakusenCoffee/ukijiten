# Themes, CSS and navbar layout

## Themes

Open **Settings → Themes**. **Main** keeps the standard appearance. The other built-in themes are CSS files in [themes](../themes). Each uses the common [control rules](../themes/controls.css). Switching themes preserves your layout, image choices, dictionary order and other preferences.

| Theme | Appearance |
| --- | --- |
| Main | Standard controls and colors |
| Classic Library | Dark wood tones, brass edges and cream text |
| Manga | Black ink, white controls and screen tones. Uses Wild Words where available, with local font fallbacks. |
| Parchment | Warm paper and dark brown ink |
| Evergreen | Deep green surfaces and light accents |
| Midnight | Cool dark surfaces and pale highlights |

**Custom CSS** adds your rules after the selected theme. **Replace theme** skips the built-in theme layer while custom CSS is active. Core styles remain in place so layout and controls still work. To modify a built-in theme, pick it and choose **Edit theme CSS**. This copies its source into the editor and leaves the original theme available.

## CSS editor

The dictionary and its lookup popup are separate web documents. Each has an editor. Saved presets include both stylesheets, the selected theme and the CSS switches. These editors affect Ukijiten's own interface. The external Yomitan overlay has its own appearance settings.

1. Choose **Dictionary** or **Lookup popup**. Enter CSS or load a sample such as **Focus rings**.
2. Choose **Apply CSS** or press **Ctrl+Enter**. **Revert edits** discards the draft and restores the last applied values.
3. Enter a name and click **Save preset**. Choose the preset and click **Load** to return to it. Overwriting and deleting a saved preset require a second click.
4. If a rule makes the interface unusable, focus the main window and press **Ctrl+Alt+0**. This restores Main and disables custom CSS. The CSS and saved presets are retained.

The editor accepts CSS, including variables, media queries, container queries, pseudo-elements and keyframes supported by Qt WebEngine. Each editor accepts up to 1 MiB. Use trusted stylesheets, particularly when they include external URLs. Scripts and native commands are separate from the CSS editor.

### Dictionary example

```css
.panel {
  background: radial-gradient(80% 100% at 8% 10%, #26394b, transparent),
              linear-gradient(112deg, #121822, #231b2b);
}

#toolbar button:focus-visible {
  outline: 2px solid #f4c2e0;
  outline-offset: 1px;
}

.entry .definition {
  line-height: 1.9;
}

@media (max-width: 640px) {
  .entry .definition {
    line-height: 1.6;
  }
}
```

### Lookup popup example

```css
#content article {
  border-inline-start: 2px solid #96cdb2;
  padding-inline-start: 0.8em;
}

#content .word-buttons .word-button {
  color: #96cdb2;
}
```

### Image overrides

**Background image…** and **Avatar image…** insert a local file reference into the editor. Apply the CSS to preview it. Disable custom CSS to return to the configured images. A hidden side pane stays hidden until you enable it.

The avatar is painted by Qt. Use the following variables on the dictionary's `:root` to control it from CSS.

```css
:root {
  --dictionary-image: url("file:///path/to/background.jpg");
  --avatar-image: url("file:///path/to/avatar.png");
  --avatar-fit: contain;
  --avatar-opacity: 90%;
  --avatar-x: 0%;
  --avatar-y: 0%;
  --avatar-radius: 22px;
  --avatar-blur: 0px;
  --avatar-mirror-x: false;
  --avatar-mirror-y: false;
  --avatar-background-color: #243955;
  --avatar-background-opacity: 15%;
}
```

Use `contain` or `cover` for the fit, percentages between −100 and 100 for offsets, and a six-digit hex color for the native pane. The avatar accepts local PNG, JPEG, GIF, WebP and BMP images. Presets store file references. If you move the referenced image, update its path in the preset.

## Navbar

Open Settings from the navbar. If Settings is in a split pane, choose **Modify navbar** to enter full-page Settings. Click the pencil to begin editing.

- Drag an item horizontally. Its center is saved as a fraction of the navbar width. On a narrow window the controls move together to avoid overlap. They return to their saved locations when space allows.
- Drop an action onto **…** to put it in the menu. Move a button into **Disabled buttons** to take it off the navbar.
- Drag a divider or **Aa** onto the navbar to add a spacer or label. You can add more than one.
- Use **+** to import a custom icon. Select the icon in the settings row to choose an action, set mirroring or remove it. Right-click an icon on the navbar to change its action or mirroring. The terminal action runs a local shell command when clicked. Only assign commands you understand.
- Finish with the checkmark. **×** discards the layout edit. Uploaded icons remain in the library.

To preview alternate Settings and Stats layouts without changing any preferences, run `python tools/design_preview.py`.
