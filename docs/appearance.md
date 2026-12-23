# Themes, CSS and navbar layout

## Themes

Open **Settings → Themes**. **Main** keeps the standard appearance. The other built-in themes are CSS files in [themes](../themes). Each uses the common [control rules](../themes/controls.css). Switching themes preserves your layout, image choices, dictionary order and other preferences.

| Theme | Appearance |
| --- | --- |
| Main | Standard controls and colors |
| Tavern | Dark wood tones, brass edges and cream text |
| Manga | Black ink, white controls and screen tones. Uses Wild Words where available, with local font fallbacks. |
| Parchment | Warm paper and dark brown ink |
| Evergreen | Deep green surfaces and light accents |
| Midnight | Cool dark surfaces and pale highlights |

Choosing a theme applies it and loads its CSS into the editor. The **Main** editor shows the default palette. The other built-in themes include their control rules. You can edit a copy of any theme and save it under a new name. Existing Classic Library selections now appear as **Tavern**.

## CSS editor

The dictionary and its lookup popup are separate web documents. Use **Theme CSS** for shared rules. Use **Dictionary** or **Lookup popup** for changes specific to that view. The external Yomitan overlay has its own appearance settings.

1. Edit the CSS or open **CSS examples and shortcuts** and choose a snippet to append it to the active tab.
2. Choose **Apply CSS** or press **Ctrl+Enter**. **Revert edits** discards changes made since you last applied the CSS.
3. Choose **Save as theme**, type a name beside the button and press **✓** or **Enter**. **×** cancels naming and keeps your draft. The new theme appears in the **Theme** list under **Saved themes**. Save your work before switching themes.
4. To update a saved theme, save it under the same name and confirm. To delete it, select it and choose **Delete theme**, then **Confirm delete**.

Editing **Dictionary** or **Lookup popup** enables **Use extra CSS**. Ukijiten applies those rules after the shared theme. Check **Replace theme** to skip the shared theme and use just the per-view rules over the standard interface. Choose **Apply CSS** to apply either switch. Saving a theme stores all three tabs and both switches.

If a rule hides the controls, focus the main window and press **Ctrl+Alt+0**. This restores Main and disables extra CSS. Saved themes remain available.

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

**Background image…** and **Avatar image…** insert a local file reference into the editor. Apply the CSS to preview it. Remove the CSS rule and apply again to return to the configured images. A hidden side pane stays hidden until you enable it.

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

## Entry color presets

In **Settings → Font and Color**, select **Save color preset** beside **縦書き**. Each swatch shows a gradient of the six entry colors. Ukijiten also remembers which color switches were on. Loading a swatch leaves fonts, sizes, writing direction, images and layout alone.

Click a swatch and choose **Load** or **Delete**. Drag a swatch left or right to change its position, or focus it and press **Alt+Left** or **Alt+Right**. The order is saved automatically.

## Navbar

Open Settings from the navbar. If Settings is in a split pane, choose **Modify navbar** to enter full-page Settings. Click the pencil to begin editing.

- Drop a button beside another to keep them together. Drop it in a gap to save its center as a fraction of the navbar width. On narrow windows the controls move together to avoid overlap.
- Drag **|**, **…** or **Aa** from the settings row to add a divider, a tools menu or a text label. Each can be added more than once. Drop a button onto **…** to put it in that menu. Right-click **…** to choose which side it hides. Dividers separate menu groups.
- Right-click a button on the navbar to change its design or mirroring. Built-in buttons keep their actions. Choose an alternate symbol or an uploaded image. Moving a button to **Disabled buttons** restores its last built-in design. Right-click a divider to choose a different line, ornament or blank space.
- Use **+** to import a custom icon. Click it in the settings row to choose an action, set mirroring or remove it. Right-click it there to replace the image. On the navbar, right-click a custom icon or text label and choose **Function** to change its action. The terminal action runs a local shell command when clicked. Only assign commands you understand.
- Finish with the checkmark. **×** discards the layout edit. Uploaded icons remain in the library.

### Navbar colors

Click the palette beside **×** in edit mode. The picker stays open below the strip. Select a cell or drag across a range. The hex field shows the saved color or a base shade from the button’s theme gradient. The first swatches come from the active theme, including custom button colors.

Choose a swatch, adjust the sliders or enter a hexadecimal color. Use the small checkmark to accept a color or **Use theme** to clear the selected range. **Apply** saves the current colors, including the preview, and leaves the editor open. Applied colors survive canceling a layout edit. **Undo** still works after Apply and leaves button order intact.

**Grid** divides a standard button width into one, two, three or four cells. Wide labels span multiple units. You can paint empty cells before dragging a button onto them. **Blend** smooths transitions only within the selected range. Select a smaller range and turn Blend off to separate it from its neighbors. **Reset colors** restores the theme across the strip.

To preview alternate Settings and Stats layouts without changing any preferences, run `python tools/design_preview.py`.
